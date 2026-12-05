from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Cookie, HTTPException, Response, status
from sqlalchemy import desc, select, update

from app.config import settings
from app.dependencies import CurrentAgent, DatabaseSession
from app.models import Agent, RefreshSession, VerificationCode
from app.schemas import (
    AgentResponse,
    AgentUpdateRequest,
    ChangePasswordRequest,
    LoginRequest,
    MessageResponse,
    RegisterRequest,
    RegistrationApplicationSubmittedResponse,
    ResetPasswordRequest,
    SmsCodeRequest,
    SmsCodeResponse,
    TokenResponse,
)
from app.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    generate_numeric_code,
    hash_password,
    hash_secret,
    verify_password,
)
from app.services.sms import SmsServiceUnavailable, sms_service


router = APIRouter(prefix="/auth", tags=["auth"])
REFRESH_COOKIE_NAME = "refresh_token"


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _set_refresh_cookie(response: Response, refresh_token: str) -> None:
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=refresh_token,
        max_age=settings.jwt_refresh_expire_days * 24 * 60 * 60,
        httponly=True,
        secure=settings.refresh_cookie_secure,
        samesite="lax",
        path=f"{settings.api_v1_prefix}/auth",
    )


def _clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(REFRESH_COOKIE_NAME, path=f"{settings.api_v1_prefix}/auth")


async def _issue_tokens(db: DatabaseSession, response: Response, agent: Agent) -> TokenResponse:
    access_token, expires_in = create_access_token(agent.id, agent.auth_version)
    refresh_token, refresh_expires_at, refresh_jti = create_refresh_token(
        agent.id,
        agent.auth_version,
    )
    db.add(
        RefreshSession(
            agent_id=agent.id,
            jti_hash=hash_secret(refresh_jti),
            expires_at=refresh_expires_at,
        )
    )
    await db.commit()
    _set_refresh_cookie(response, refresh_token)
    return TokenResponse(
        access_token=access_token,
        expires_in=expires_in,
        user=AgentResponse.model_validate(agent),
    )


@router.post("/sms-code", response_model=SmsCodeResponse)
async def send_sms_code(payload: SmsCodeRequest, db: DatabaseSession) -> SmsCodeResponse:
    now = datetime.now(timezone.utc)
    latest = await db.scalar(
        select(VerificationCode)
        .where(
            VerificationCode.phone == payload.phone,
            VerificationCode.purpose == payload.purpose,
        )
        .order_by(desc(VerificationCode.created_at))
        .limit(1)
    )
    if latest and (now - _as_utc(latest.created_at)).total_seconds() < 60:
        remaining = 60 - int((now - _as_utc(latest.created_at)).total_seconds())
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"请在 {remaining} 秒后重新获取验证码",
        )

    if payload.purpose == "register":
        existing = await db.scalar(select(Agent.id).where(Agent.phone == payload.phone))
        if existing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="该手机号已提交申请或已经注册",
            )
    elif payload.purpose == "reset_password":
        account_status = await db.scalar(
            select(Agent.status).where(Agent.phone == payload.phone)
        )
        if account_status != "active":
            return SmsCodeResponse(message="验证码已发送")

    code = generate_numeric_code()
    try:
        await sms_service.send_code(payload.phone, code)
    except SmsServiceUnavailable as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

    await db.execute(
        update(VerificationCode)
        .where(
            VerificationCode.phone == payload.phone,
            VerificationCode.purpose == payload.purpose,
            VerificationCode.consumed_at.is_(None),
        )
        .values(consumed_at=now)
    )
    db.add(
        VerificationCode(
            phone=payload.phone,
            purpose=payload.purpose,
            code_hash=hash_secret(code),
            expires_at=now + timedelta(minutes=5),
        )
    )
    await db.commit()
    return SmsCodeResponse(
        message="验证码已发送",
        dev_code=code if settings.sms_provider == "console" and not settings.is_production else None,
    )


@router.post(
    "/register",
    response_model=TokenResponse | RegistrationApplicationSubmittedResponse,
    status_code=status.HTTP_201_CREATED,
)
async def register(
    payload: RegisterRequest,
    response: Response,
    db: DatabaseSession,
) -> TokenResponse | RegistrationApplicationSubmittedResponse:
    existing = await db.scalar(select(Agent.id).where(Agent.phone == payload.phone))
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="该手机号已提交申请或已经注册",
        )

    now = datetime.now(timezone.utc)
    verification = await db.scalar(
        select(VerificationCode)
        .where(
            VerificationCode.phone == payload.phone,
            VerificationCode.purpose == "register",
            VerificationCode.consumed_at.is_(None),
        )
        .order_by(desc(VerificationCode.created_at))
        .limit(1)
    )
    if (
        verification is None
        or _as_utc(verification.expires_at) < now
        or verification.code_hash != hash_secret(payload.code)
    ):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="验证码无效或已过期")

    is_admin = payload.phone in settings.admin_phone_set
    agent = Agent(
        phone=payload.phone,
        password_hash=hash_password(payload.password),
        nickname=payload.nickname.strip(),
        status="active" if is_admin else "pending",
        runtime_enabled=is_admin,
        is_admin=is_admin,
    )
    verification.consumed_at = now
    db.add(agent)
    await db.flush()
    await db.refresh(agent)
    if is_admin:
        return await _issue_tokens(db, response, agent)
    await db.commit()
    return RegistrationApplicationSubmittedResponse(application_id=agent.id)


@router.post("/login", response_model=TokenResponse)
async def login(
    payload: LoginRequest,
    response: Response,
    db: DatabaseSession,
) -> TokenResponse:
    agent = await db.scalar(select(Agent).where(Agent.phone == payload.phone))
    if agent is None or not verify_password(payload.password, agent.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="手机号或密码错误")
    if agent.status == "pending":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="注册申请正在审核中，请等待管理员审核通过后再登录",
        )
    if agent.status != "active":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="账号当前不可用")
    if not agent.runtime_enabled:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="账号已被管理员禁用")
    expected_admin = agent.phone in settings.admin_phone_set
    if agent.is_admin != expected_admin:
        agent.is_admin = expected_admin
    return await _issue_tokens(db, response, agent)


@router.post("/refresh", response_model=TokenResponse)
async def refresh(
    response: Response,
    db: DatabaseSession,
    refresh_token: str | None = Cookie(default=None, alias=REFRESH_COOKIE_NAME),
) -> TokenResponse:
    if not refresh_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="刷新凭据不存在")

    try:
        payload = decode_token(refresh_token, "refresh")
        agent_id = int(payload["sub"])
        jti_hash = hash_secret(payload["jti"])
    except (ValueError, TypeError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="刷新凭据无效或已过期",
        ) from None

    session = await db.scalar(
        select(RefreshSession).where(RefreshSession.jti_hash == jti_hash)
    )
    now = datetime.now(timezone.utc)
    if (
        session is None
        or session.revoked_at is not None
        or _as_utc(session.expires_at) <= now
        or session.agent_id != agent_id
    ):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="登录会话已失效")

    agent = await db.get(Agent, agent_id)
    if agent is None or agent.status != "active" or not agent.runtime_enabled:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="账号不可用")
    try:
        token_auth_version = int(payload.get("ver", 0))
    except (TypeError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="登录会话已失效",
        ) from None
    if token_auth_version != agent.auth_version:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="登录会话已失效")

    session.revoked_at = now
    return await _issue_tokens(db, response, agent)


@router.post("/logout", response_model=MessageResponse)
async def logout(
    response: Response,
    db: DatabaseSession,
    refresh_token: str | None = Cookie(default=None, alias=REFRESH_COOKIE_NAME),
) -> MessageResponse:
    if refresh_token:
        try:
            payload = decode_token(refresh_token, "refresh")
            session = await db.scalar(
                select(RefreshSession).where(
                    RefreshSession.jti_hash == hash_secret(payload["jti"])
                )
            )
            if session is not None and session.revoked_at is None:
                session.revoked_at = datetime.now(timezone.utc)
                await db.commit()
        except ValueError:
            pass

    _clear_refresh_cookie(response)
    return MessageResponse(message="已退出登录")


@router.get("/me", response_model=AgentResponse)
async def me(current_agent: CurrentAgent) -> Agent:
    return current_agent


@router.put("/password", response_model=MessageResponse)
async def change_password(
    payload: ChangePasswordRequest,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> MessageResponse:
    if not verify_password(payload.current_password, current_agent.password_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="当前密码不正确")
    current_agent.password_hash = hash_password(payload.new_password)
    await db.commit()
    return MessageResponse(message="密码已更新")


@router.post("/password/reset", response_model=MessageResponse)
async def reset_password(
    payload: ResetPasswordRequest,
    response: Response,
    db: DatabaseSession,
) -> MessageResponse:
    now = datetime.now(timezone.utc)
    agent = await db.scalar(
        select(Agent).where(Agent.phone == payload.phone).with_for_update()
    )
    verification = await db.scalar(
        select(VerificationCode)
        .where(
            VerificationCode.phone == payload.phone,
            VerificationCode.purpose == "reset_password",
            VerificationCode.consumed_at.is_(None),
        )
        .order_by(desc(VerificationCode.created_at))
        .limit(1)
        .with_for_update()
    )

    expired = verification is not None and _as_utc(verification.expires_at) < now
    code_matches = bool(
        verification
        and secrets.compare_digest(verification.code_hash, hash_secret(payload.code))
    )
    valid = bool(
        agent
        and agent.status == "active"
        and verification
        and not expired
        and verification.attempt_count < 5
        and code_matches
    )
    if not valid:
        if verification is not None:
            verification.attempt_count += 1
            if expired or verification.attempt_count >= 5 or agent is None:
                verification.consumed_at = now
            await db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="验证码无效或已过期",
        )

    agent.password_hash = hash_password(payload.new_password)
    agent.auth_version += 1
    verification.consumed_at = now
    await db.execute(
        update(RefreshSession)
        .where(
            RefreshSession.agent_id == agent.id,
            RefreshSession.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )
    await db.commit()
    _clear_refresh_cookie(response)
    return MessageResponse(message="密码已重置，请重新登录")


@router.patch("/me", response_model=AgentResponse)
async def update_me(
    payload: AgentUpdateRequest,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> Agent:
    changes = payload.model_dump(exclude_unset=True)
    for key, value in changes.items():
        setattr(current_agent, key, value.strip() if isinstance(value, str) else value)
    await db.commit()
    await db.refresh(current_agent)
    return current_agent
