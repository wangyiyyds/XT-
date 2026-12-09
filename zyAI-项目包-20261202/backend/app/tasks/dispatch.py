from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from app.config import settings
from app.services.processing import process_publish_record, process_video_task
from app.tasks.publishing import publish_record
from app.tasks.sync import sync_platform_interactions
from app.tasks.video import generate_video


async def _run_at(when: datetime, record_id: int) -> None:
    delay = max(0.0, (when.astimezone(timezone.utc) - datetime.now(timezone.utc)).total_seconds())
    await asyncio.sleep(delay)
    await process_publish_record(record_id)


def dispatch_video(task_id: int) -> str:
    if settings.task_mode == "celery":
        result = generate_video.delay(task_id)
        return str(result.id)
    asyncio.create_task(process_video_task(task_id))
    return f"inline-video-{task_id}"


def dispatch_publish(record_id: int, scheduled_at: datetime | None = None) -> str:
    if settings.task_mode == "celery":
        result = publish_record.apply_async(
            args=[record_id],
            eta=scheduled_at,
        )
        return str(result.id)
    if scheduled_at and scheduled_at > datetime.now(timezone.utc):
        asyncio.create_task(_run_at(scheduled_at, record_id))
    else:
        asyncio.create_task(process_publish_record(record_id))
    return f"inline-publish-{record_id}"


def dispatch_sync() -> str:
    if settings.task_mode == "celery":
        result = sync_platform_interactions.delay()
        return str(result.id)
    from app.services.processing import sync_interactions

    asyncio.create_task(sync_interactions())
    return "inline-sync"


def dispatch_daily_topic_generation(agent_id: int, force: bool = True) -> str:
    from app.services.daily_topics import generate_daily_topics_for_agent
    from app.tasks.daily_topics import generate_daily_topics_for_agent_task

    if settings.task_mode == "celery":
        result = generate_daily_topics_for_agent_task.delay(agent_id, force)
        return str(result.id)

    async def _inline() -> None:
        # HTTP 请求会话内不能跑 run_async（会 dispose 全局 engine），任务自开会话
        from app.database import SessionLocal

        async with SessionLocal() as db:
            await generate_daily_topics_for_agent(db, agent_id, force=force)

    asyncio.create_task(_inline())
    return f"inline-daily-topics-{agent_id}"


def dispatch_lexiang_sync(binding_id: int, mode: str = "incremental") -> str:
    from app.services.lexiang_sync import sync_binding
    from app.tasks.lexiang import sync_lexiang_source

    if settings.task_mode == "celery":
        result = sync_lexiang_source.delay(binding_id, mode)
        return str(result.id)

    async def _inline() -> None:
        # HTTP 请求会话内不能跑 run_async（会 dispose 全局 engine），任务自开会话
        from app.database import SessionLocal

        async with SessionLocal() as db:
            await sync_binding(db, binding_id, mode=mode)

    asyncio.create_task(_inline())
    return f"inline-lexiang-sync-{binding_id}"
