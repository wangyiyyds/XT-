"""inline 模式启动恢复：进程重启（如 uvicorn --reload）会杀死进行中的
视频/发布协程，把 VideoTask/PublishRecord 永远卡在 pending/processing。

启动时扫一遍孤儿任务：
- 视频任务：火山任务已提交成功（有 provider_task_id）或还没提交 → 断点续跑安全，
  直接重新投递（ai_video 会从轮询断点继续，不会重复扣费）；
  "提交结果未知"（posting/create_outcome_unknown）→ 绝不自动重提，标失败由用户
  显式点重试，避免火山侧重复建任务重复计费。
- 发布记录：外部发布请求结果不可知（可能已发到平台），统一标失败并提示人工核对。

前提假设：inline 模式为单进程部署（本项目 uvicorn --reload 即是）。
多进程/多副本共库部署必须改用 celery 模式，否则本扫描会跨进程重复投递。
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

from sqlalchemy import select

from app.config import settings
from app.database import SessionLocal
from app.models import Script, SocialAccount, VideoTask, PublishRecord
from app.services.processing import process_video_task

logger = logging.getLogger(__name__)

# 提交结果未知、不可自动重提的火山状态
_UNSAFE_RESUBMIT_STATES = {"posting", "create_outcome_unknown"}

# 持有恢复任务引用，防止事件循环垃圾回收半途杀任务
_recovery_handles: set = set()


def _video_resumable(task_settings: dict) -> bool:
    provider = str(task_settings.get("video_provider") or "classic")
    if provider != "volc_avatar":
        # 经典链路无外部建任务扣费语义，重跑即可
        return True
    if task_settings.get("provider_task_id"):
        return True
    return str(task_settings.get("provider_state") or "") not in _UNSAFE_RESUBMIT_STATES


async def recover_orphan_tasks() -> None:
    resumed: list[int] = []
    stale_videos: list[VideoTask] = []
    stale_publishes: list[PublishRecord] = []
    redispatch: list[tuple[int, "datetime | None", bool]] = []
    async with SessionLocal() as db:
        # 视频/发布中断恢复只对 inline 有意义（celery 模式任务活在独立 worker 进程里）
        if settings.task_mode == "inline":
            stale_videos = list(
                await db.scalars(
                    select(VideoTask).where(VideoTask.status.in_(("pending", "processing")))
                )
            )
            for task in stale_videos:
                task_settings = dict(task.settings_json or {})
                if _video_resumable(task_settings):
                    task.settings_json = {
                        **task_settings,
                        "recovered_at": datetime.now(timezone.utc).isoformat(),
                    }
                    resumed.append(task.id)
                    continue
                task.status = "failed"
                task.error_msg = "进程重启打断了提交（结果未知）：为避免重复扣费未自动续跑，请手动重试"
                script = await db.get(Script, task.script_id)
                if script is not None:
                    script.status = "confirmed"

            stale_publishes = list(
                await db.scalars(
                    select(PublishRecord).where(PublishRecord.status == "publishing")
                )
            )
            for record in stale_publishes:
                record.status = "failed"
                record.error_msg = "进程重启打断了发布请求（平台侧结果未知），请到平台后台核对后重试"

            # pending/scheduled 记录：协程随进程死亡、执行器从未启动（publishing 都没置），
            # 对外零副作用 → 重启后安全重投；漏了它们就会出现"点了发布永远停在待发布"
            rows = await db.execute(
                select(
                    PublishRecord.id,
                    PublishRecord.scheduled_at,
                    SocialAccount.auth_mode,
                )
                .outerjoin(SocialAccount, PublishRecord.social_account_id == SocialAccount.id)
                .where(PublishRecord.status.in_(("pending", "scheduled")))
            )
            redispatch = [(rid, when, mode == "browser") for rid, when, mode in rows]

        # 浏览器登录会话：runner 子进程用新进程组启动，可存活于 API 重启——
        # 仅当"子进程已死 且 无 result.json"才判失败（有结果文件的交给轮询收敛终态）
        from pathlib import Path

        from app.models import BrowserLoginSession
        from app.services.browser import runtime
        from app.services.browser.login_flow import ACTIVE_STATUSES
        from app.services.browser.profile_lock import pid_alive

        stale_sessions = list(
            await db.scalars(
                select(BrowserLoginSession).where(
                    BrowserLoginSession.status.in_(ACTIVE_STATUSES)
                )
            )
        )
        # 有 result.json 的非终态会话：不是跳过等轮询，而是当场收敛
        # （轮询可能永远不会来——recheck 没有前端弹层；2026-12-09 实跑卡死案例）。
        converge_ids: list[int] = []
        for session in stale_sessions:
            pid = (session.result_json or {}).get("pid") or 0
            job_dir = Path(session.qr_path).parent if session.qr_path else None
            has_result = bool(job_dir and runtime.read_result(job_dir))
            if pid_alive(pid) and not has_result:
                continue  # 子进程还活着且没出结果：交给轮询/看护收敛
            if has_result:
                converge_ids.append(session.id)
                continue
            session.status = "failed"
            session.error_msg = "进程重启打断了扫码，请重新发起"
            session.finished_at = datetime.now(timezone.utc)

        if stale_videos or stale_publishes or stale_sessions or redispatch:
            await db.commit()

    if converge_ids:
        from app.models import BrowserLoginSession as _BLS
        from app.services.browser import login_flow

        async with SessionLocal() as db:
            for sid in converge_ids:
                session = await db.get(_BLS, sid)
                if session is not None:
                    await login_flow.converge_session(db, session)

    if stale_publishes:
        logger.warning("startup recovery: marked %d publishing records failed", len(stale_publishes))
    for task_id in resumed:
        logger.warning("startup recovery: resuming video task %s", task_id)
        handle = asyncio.create_task(process_video_task(task_id))
        _recovery_handles.add(handle)
        handle.add_done_callback(_recovery_handles.discard)
    if redispatch:
        from app.tasks.dispatch import dispatch_publish

        logger.warning("startup recovery: re-dispatching %d pending/scheduled publish records", len(redispatch))
        for record_id, scheduled_at, is_browser in redispatch:
            dispatch_publish(record_id, scheduled_at, browser=is_browser)
