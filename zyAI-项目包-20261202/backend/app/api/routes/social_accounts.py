from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException, Path, Query, status
from fastapi.responses import RedirectResponse
from sqlalchemy import select

from app.config import settings
from app.database import SessionLocal
from app.dependencies import CurrentAgent, DatabaseSession
from app.models import SocialAccount
from app.schemas import (
    MessageResponse,
    SocialAccountBindRequest,
    SocialAccountBindResponse,
    SocialAccountListResponse,
    SocialAccountManualRequest,
    SocialAccountResponse,
)
from app.services.encryption import encrypt_token
from app.services.errors import ExternalServiceError, IntegrationNotConfigured
from app.services.oauth import (
    authorization_url,
    decode_oauth_state,
    exchange_oauth_code,
)


router = APIRouter(prefix="/social-accounts", tags=["social-accounts"])


@router.get("", response_model=SocialAccountListResponse)
async def list_social_accounts(
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> SocialAccountListResponse:
    items = (
        await db.scalars(
            select(SocialAccount)
            .where(
                SocialAccount.agent_id == current_agent.id,
                SocialAccount.status != "disconnected",
            )
            .order_by(SocialAccount.created_at.desc())
        )
    ).all()
    return SocialAccountListResponse(items=list(items))


@router.post("/bind", response_model=SocialAccountBindResponse)
async def bind_social_account(
    payload: SocialAccountBindRequest,
    current_agent: CurrentAgent,
) -> SocialAccountBindResponse:
    if payload.platform == "wechat" and settings.wechat_publish_mode == "manual":
        return SocialAccountBindResponse(
            platform="wechat",
            mode="manual",
            instructions="视频号 v1 使用手动发布交接；可录入账号名称用于区分发布目标。",
        )
    try:
        url = authorization_url(current_agent.id, payload.platform)
    except IntegrationNotConfigured as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    return SocialAccountBindResponse(
        platform=payload.platform,
        mode="oauth",
        authorization_url=url,
    )


@router.post("/manual", response_model=SocialAccountResponse)
async def create_manual_account(
    payload: SocialAccountManualRequest,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> SocialAccount:
    account = await db.scalar(
        select(SocialAccount).where(
            SocialAccount.agent_id == current_agent.id,
            SocialAccount.platform == payload.platform,
            SocialAccount.platform_uid == payload.platform_uid,
        )
    )
    if account is None:
        account = SocialAccount(
            agent_id=current_agent.id,
            platform=payload.platform,
            platform_uid=payload.platform_uid,
            platform_nickname=payload.platform_nickname,
            access_token_encrypted=encrypt_token("manual"),
            scope="manual_publish",
            metadata_json={"mode": "manual"},
        )
        db.add(account)
    else:
        account.platform_nickname = payload.platform_nickname
        account.status = "active"
    await db.commit()
    await db.refresh(account)
    return account


@router.get("/callback/{platform}", include_in_schema=False)
async def oauth_callback(
    platform: str = Path(pattern="^(douyin|kuaishou)$"),
    code: str = Query(min_length=1),
    state: str = Query(min_length=1),
) -> RedirectResponse:
    try:
        agent_id = decode_oauth_state(state, platform)
        result = await exchange_oauth_code(platform, code)
        async with SessionLocal() as db:
            account = await db.scalar(
                select(SocialAccount).where(
                    SocialAccount.agent_id == agent_id,
                    SocialAccount.platform == platform,
                    SocialAccount.platform_uid == result.platform_uid,
                )
            )
            if account is None:
                account = SocialAccount(
                    agent_id=agent_id,
                    platform=platform,
                    platform_uid=result.platform_uid,
                    platform_nickname=result.nickname,
                    platform_avatar=result.avatar_url,
                    access_token_encrypted=encrypt_token(result.access_token),
                )
                db.add(account)
            account.platform_nickname = result.nickname
            account.platform_avatar = result.avatar_url
            account.access_token_encrypted = encrypt_token(result.access_token)
            account.refresh_token_encrypted = (
                encrypt_token(result.refresh_token) if result.refresh_token else None
            )
            account.token_expires_at = datetime.now(timezone.utc) + timedelta(
                seconds=result.expires_in
            )
            account.scope = result.scope
            account.metadata_json = result.metadata
            account.status = "active"
            await db.commit()
    except (ValueError, ExternalServiceError):
        return RedirectResponse(
            f"{settings.public_base_url.rstrip('/')}/profile/accounts?bind=failed",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    return RedirectResponse(
        f"{settings.public_base_url.rstrip('/')}/profile/accounts?bind={platform}",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.delete("/{account_id}", response_model=MessageResponse)
async def delete_social_account(
    account_id: int,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> MessageResponse:
    account = await db.scalar(
        select(SocialAccount).where(
            SocialAccount.id == account_id,
            SocialAccount.agent_id == current_agent.id,
        )
    )
    if account is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="平台账号不存在")
    account.status = "disconnected"
    account.access_token_encrypted = encrypt_token("revoked")
    account.refresh_token_encrypted = None
    account.token_expires_at = None
    account.scope = ""
    # 登录态一并作废：徽标只读 login_status，不解绑侧重置的话，
    # 不过滤 status 的查询（topics.py:485 刷新入口）会把已解绑账号显示成「登录有效」
    account.login_status = "pending_scan"
    account.last_login_at = None
    account.metadata_json = {"disconnected_at": datetime.now(timezone.utc).isoformat()}
    await db.commit()
    return MessageResponse(message="平台账号已解绑")
