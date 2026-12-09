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
from app.models import Script, VideoTask, PublishRecord
from app.services.processing import process_publish_record, process_video_task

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
    if settings.task_mode == "celery":
        return
    resumed: list[int] = []
    async with SessionLocal() as db:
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

        if stale_videos or stale_publishes:
            await db.commit()

    if stale_publishes:
        logger.warning("startup recovery: marked %d publishing records failed", len(stale_publishes))
    for task_id in resumed:
        logger.warning("startup recovery: resuming video task %s", task_id)
        handle = asyncio.create_task(process_video_task(task_id))
        _recovery_handles.add(handle)
        handle.add_done_callback(_recovery_handles.discard)
