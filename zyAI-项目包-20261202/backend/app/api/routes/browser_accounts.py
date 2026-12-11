from __future__ import annotations

import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import FileResponse
from sqlalchemy import select

from app.config import settings
from app.dependencies import CurrentAgent, DatabaseSession
from app.models import BrowserLoginSession, PublishRecord, SocialAccount
from app.schemas import (
    BrowserAccountCreateRequest,
    BrowserLoginSessionResponse,
    MessageResponse,
    SocialAccountResponse,
)
from app.services.browser import login_flow, runtime
from app.services.browser.base import PLACEHOLDER_NICKNAME
from app.services.encryption import encrypt_token

router = APIRouter(prefix="/browser", tags=["browser"])


def _require_browser_enabled() -> None:
    if not settings.browser_enabled:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="浏览器自动发布未启用（设置 BROWSER_ENABLED=true 并安装 playwright）",
        )


def _session_response(session: BrowserLoginSession) -> BrowserLoginSessionResponse:
    data = BrowserLoginSessionResponse.model_validate(session)
    if session.qr_path:
        try:
            data.qr_updated_at = datetime.fromtimestamp(
                Path(session.qr_path).stat().st_mtime, tz=timezone.utc
            )
        except OSError:
            pass
    return data


async def _owned_account(db, account_id: int, agent_id: int) -> SocialAccount:
    account = await db.scalar(
        select(SocialAccount).where(
            SocialAccount.id == account_id,
            SocialAccount.agent_id == agent_id,
        )
    )
    if account is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="账号不存在")
    if account.auth_mode != "browser":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="该账号不是浏览器扫码账号")
    return account


async def _owned_session(db, session_id: int, agent_id: int) -> BrowserLoginSession:
    session = await db.scalar(
        select(BrowserLoginSession).where(
            BrowserLoginSession.id == session_id,
            BrowserLoginSession.agent_id == agent_id,
        )
    )
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="登录会话不存在")
    return session


@router.post(
    "/accounts",
    response_model=SocialAccountResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_browser_account(
    payload: BrowserAccountCreateRequest,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> SocialAccount:
    _require_browser_enabled()
    account = SocialAccount(
        agent_id=current_agent.id,
        platform=payload.platform,
        # 扫码成功后由 login_flow 回填真实 uid；pending 前缀绕开唯一约束
        platform_uid=f"pending:{uuid.uuid4().hex}",
        platform_nickname=payload.platform_nickname or PLACEHOLDER_NICKNAME,
        access_token_encrypted=encrypt_token("browser-session"),
        scope="browser_session",
        auth_mode="browser",
        login_status="pending_scan",
        metadata_json={"mode": "browser_qr"},
    )
    db.add(account)
    await db.commit()
    await db.refresh(account)
    await login_flow.start_login_session(db, account, kind="login")
    return account


@router.post(
    "/accounts/{account_id}/login-sessions",
    response_model=BrowserLoginSessionResponse,
)
async def create_login_session(
    account_id: int,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> BrowserLoginSessionResponse:
    _require_browser_enabled()
    account = await _owned_account(db, account_id, current_agent.id)
    session = await login_flow.start_login_session(db, account, kind="login")
    return _session_response(session)


@router.get("/login-sessions/{session_id}", response_model=BrowserLoginSessionResponse)
async def get_login_session(
    session_id: int,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> BrowserLoginSessionResponse:
    session = await _owned_session(db, session_id, current_agent.id)
    # 无状态收敛：子进程产出的 result/state 文件在轮询时同步进 DB
    session = await login_flow.converge_session(db, session)
    return _session_response(session)


@router.get("/login-sessions/{session_id}/qr")
async def get_login_qr(
    session_id: int,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> FileResponse:
    session = await _owned_session(db, session_id, current_agent.id)
    if not session.qr_path or not Path(session.qr_path).is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="二维码尚未生成")
    return FileResponse(
        session.qr_path,
        media_type="image/png",
        headers={"Cache-Control": "no-store"},
    )


@router.post("/login-sessions/{session_id}/cancel", response_model=MessageResponse)
async def cancel_login_session(
    session_id: int,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> MessageResponse:
    session = await _owned_session(db, session_id, current_agent.id)
    await login_flow.cancel_session(db, session)
    return MessageResponse(message="登录会话已取消")


@router.post("/accounts/{account_id}/recheck", response_model=MessageResponse)
async def recheck_account(
    account_id: int,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> MessageResponse:
    _require_browser_enabled()
    account = await _owned_account(db, account_id, current_agent.id)
    await login_flow.start_login_session(db, account, kind="recheck")
    return MessageResponse(message="登录态检测已发起，稍后刷新查看")


@router.delete("/accounts/{account_id}/profile", response_model=MessageResponse)
async def reset_account_profile(
    account_id: int,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> MessageResponse:
    account = await _owned_account(db, account_id, current_agent.id)
    active = await db.scalar(
        select(BrowserLoginSession).where(
            BrowserLoginSession.social_account_id == account.id,
            BrowserLoginSession.status.in_(login_flow.ACTIVE_STATUSES),
        )
    )
    if active is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="存在进行中的登录会话，请先取消再重置",
        )
    profile_dir = runtime.profile_dir_for(f"{account.platform}-{account.id}")
    if profile_dir.exists():
        shutil.rmtree(profile_dir, ignore_errors=True)
    account.login_status = "pending_scan"
    account.last_login_at = None
    await db.commit()
    return MessageResponse(message="登录环境已重置，请重新扫码")


@router.get("/records/{record_id}/failure-screenshot")
async def get_failure_screenshot(
    record_id: int,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> FileResponse:
    record = await db.scalar(
        select(PublishRecord).where(
            PublishRecord.id == record_id,
            PublishRecord.agent_id == current_agent.id,
        )
    )
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="分发记录不存在")
    meta = record.browser_json or {}
    rel = meta.get("failure_screenshot")
    if not rel or not meta.get("job_dir"):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="无失败截图")
    path = Path(meta["job_dir"]) / rel
    if not path.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="截图文件已清理")
    return FileResponse(str(path), media_type="image/png", headers={"Cache-Control": "no-store"})
