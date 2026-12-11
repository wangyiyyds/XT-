from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.config import settings
from app.database import SessionLocal
from app.models import BrowserLoginSession, PublishRecord, SocialAccount, utc_now
from app.services.browser import runtime
from app.services.browser.base import PLATFORM_LABELS, PLACEHOLDER_NICKNAME, as_utc
from app.services.browser.profile_lock import pid_alive

# 后台收敛任务引用（防 GC）
_watchers: set = set()

ACTIVE_STATUSES = ("waiting_scan", "scanned")
TERMINAL_STATUSES = ("success", "expired", "failed", "cancelled")


def _tz(dt: datetime) -> datetime:
    # 统一走 base.as_utc（SQLite naive / PG aware 双态兼容）
    return as_utc(dt)  # type: ignore[return-value]


async def start_login_session(
    db, account: SocialAccount, kind: str = "login"
) -> BrowserLoginSession:
    """发起（或复用）登录会话；同账号已有活跃且子进程存活的会话则幂等返回。"""
    existing = await db.scalar(
        select(BrowserLoginSession)
        .where(
            BrowserLoginSession.social_account_id == account.id,
            BrowserLoginSession.kind == kind,
            BrowserLoginSession.status.in_(ACTIVE_STATUSES),
            BrowserLoginSession.expires_at > utc_now(),
        )
        .order_by(BrowserLoginSession.id.desc())
    )
    if existing is not None:
        pid = (existing.result_json or {}).get("pid") or 0
        if pid_alive(pid):
            return existing
        existing.status = "failed"
        existing.error_msg = "上一次登录进程已丢失，自动重发"
        existing.finished_at = utc_now()

    session = BrowserLoginSession(
        agent_id=account.agent_id,
        social_account_id=account.id,
        platform=account.platform,
        kind=kind,
        status="waiting_scan" if kind == "login" else "scanned",
        expires_at=utc_now() + timedelta(
            seconds=settings.browser_login_session_timeout
            if kind == "login"
            else 150
        ),
    )
    db.add(session)
    await db.flush()

    from pathlib import Path

    spec = runtime.make_login_spec(session.id, account.id, account.platform, kind=kind)
    session.qr_path = str(runtime.qr_path_for(spec))
    pid = runtime.spawn_login(runtime.write_spec(Path(spec["job_dir"]), spec))
    session.result_json = {"pid": pid}
    if account.auth_mode == "browser" and account.login_status != "valid":
        account.login_status = "pending_scan" if kind == "login" else account.login_status
    await db.commit()
    await db.refresh(session)
    if kind == "recheck":
        _start_recheck_watcher(session.id)
    return session


def _start_recheck_watcher(session_id: int) -> None:
    """recheck 会话没有前端二维码弹层来轮询收敛，结果文件写盘后没人认领就会永远卡在
    scanned（2026-12-09 实跑发现）。后端发起时自带一个轻量看护协程直到终态。"""

    async def _watch() -> None:
        deadline = asyncio.get_event_loop().time() + 180
        while asyncio.get_event_loop().time() < deadline:
            await asyncio.sleep(3)
            async with SessionLocal() as db:
                session = await db.get(BrowserLoginSession, session_id)
                if session is None or session.status in TERMINAL_STATUSES:
                    return
                await converge_session(db, session)
                refreshed = await db.get(BrowserLoginSession, session_id)
                if refreshed is None or refreshed.status in TERMINAL_STATUSES:
                    return

    handle = asyncio.create_task(_watch())
    _watchers.add(handle)
    handle.add_done_callback(_watchers.discard)


async def converge_session(db, session: BrowserLoginSession) -> BrowserLoginSession:
    """轮询时按工作目录文件收敛会话状态（无状态设计：不依赖内存任务）。"""
    if session.status in TERMINAL_STATUSES:
        return session
    from pathlib import Path

    job_dir = Path(session.qr_path).parent if session.qr_path else None
    now = utc_now()

    result = runtime.read_result(job_dir) if job_dir else None
    if result:
        return await _apply_result(db, session, result)

    state = runtime.read_state(job_dir) if job_dir else None
    if state and state.get("stage") == "scanned" and session.status == "waiting_scan":
        session.status = "scanned"
    pid = (session.result_json or {}).get("pid") or 0
    if (
        state is None or not pid_alive(pid)
    ) and (now - _tz(session.created_at)).total_seconds() > 45:
        session.status = "failed"
        session.error_msg = "登录子进程异常退出"
        session.finished_at = now
    elif _tz(session.expires_at) <= now:
        session.status = "expired"
        session.error_msg = "扫码超时"
        session.finished_at = now
        if pid_alive(pid):
            runtime.kill_pid(pid)
        if session.kind == "login":
            account = await db.get(SocialAccount, session.social_account_id)
            if account is not None and account.login_status == "pending_scan":
                account.login_status = "unknown"
    await db.commit()
    await db.refresh(session)
    return session


def _session_job_dir(session: BrowserLoginSession) -> str | None:
    if not session.qr_path:
        return None
    from pathlib import Path

    return str(Path(session.qr_path).parent)


async def _apply_result(
    db, session: BrowserLoginSession, result: dict
) -> BrowserLoginSession:
    account = await db.get(SocialAccount, session.social_account_id)
    now = utc_now()
    pid = (session.result_json or {}).get("pid") or 0
    session.result_json = {**result, "pid": pid}
    status = result.get("status")
    if status == "success":
        if session.kind == "login":
            session.status = "success"
        else:  # recheck
            session.status = "success" if result.get("logged_in") else "failed"
        if account is not None:
            profile = result.get("profile") or {}
            if session.kind == "login" or result.get("logged_in"):
                account.login_status = "valid"
                account.last_login_at = now
                nickname = (profile.get("nickname") or "").strip()
                if nickname:
                    account.platform_nickname = nickname[:100]
                elif (account.platform_nickname or "").strip() in ("", PLACEHOLDER_NICKNAME):
                    # 昵称抓取失败（页面结构漂移）但登录确实有效：
                    # 兜底成"平台名·已登录"，避免列表里挂着"待扫码账号"误导用户（2026-12-10 反馈）。
                    label = PLATFORM_LABELS.get(account.platform, account.platform)
                    account.platform_nickname = f"{label}·已登录"[:100]
                uid = (profile.get("platform_uid") or "").strip()
                if uid and account.platform_uid.startswith("pending:"):
                    account.platform_uid = uid[:100]
                avatar = (profile.get("avatar") or "").strip()
                if avatar:
                    account.platform_avatar = avatar[:500]
            elif session.kind == "recheck":
                account.login_status = "expired"
    else:
        error_kind = result.get("error_kind") or ""
        session.status = "expired" if status == "expired" else "failed"
        session.error_msg = (result.get("error_msg") or "登录失败")[:500]
        if account is not None:
            if error_kind == "blocked":
                account.login_status = "blocked"
            elif error_kind == "captcha":
                account.login_status = "blocked"
            elif status == "expired":
                if account.login_status == "pending_scan":
                    account.login_status = "unknown"
    session.finished_at = now

    # 会话确认登录有效（扫码成功，或 recheck 验活通过）→ 自动重投该账号 waiting_login 的发布记录。
    # recheck 也要能救活记录：否则"账号明明有效但记录挂着"将无人唤醒（2026-12-09 实跑发现）。
    if (
        account is not None
        and session.status == "success"
        and account.login_status == "valid"
    ):
        await _requeue_waiting_records(db, account)
    await db.commit()
    await db.refresh(session)
    return session


async def _requeue_waiting_records(db, account: SocialAccount) -> None:
    from app.tasks.dispatch import dispatch_publish

    records = (
        await db.scalars(
            select(PublishRecord).where(
                PublishRecord.social_account_id == account.id,
                PublishRecord.status == "waiting_login",
            )
        )
    ).all()
    to_dispatch: list[tuple[int, datetime | None]] = []
    for record in records:
        scheduled = record.scheduled_at
        if scheduled and _tz(scheduled) > datetime.now(timezone.utc):
            record.status = "scheduled"
            if settings.task_mode != "celery":
                to_dispatch.append((record.id, scheduled))
        else:
            record.status = "pending"
            record.error_msg = None
            to_dispatch.append((record.id, None))
    await db.flush()
    for record_id, when in to_dispatch:
        dispatch_publish(record_id, when, browser=True)


async def cancel_session(db, session: BrowserLoginSession) -> BrowserLoginSession:
    if session.status not in TERMINAL_STATUSES:
        pid = (session.result_json or {}).get("pid") or 0
        if pid_alive(pid):
            runtime.kill_pid(pid)
        session.status = "cancelled"
        session.finished_at = utc_now()
        await db.commit()
        await db.refresh(session)
    return session
