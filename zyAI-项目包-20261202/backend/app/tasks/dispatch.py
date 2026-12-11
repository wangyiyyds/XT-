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


def dispatch_publish(
    record_id: int, scheduled_at: datetime | None = None, *, browser: bool = False
) -> str:
    if settings.task_mode == "celery":
        if browser:
            # 浏览器作业走独立 browser 队列（task_routes 同源），避免占死默认 worker
            from app.tasks.browser_publish import browser_publish_record

            result = browser_publish_record.apply_async(args=[record_id], eta=scheduled_at)
        else:
            result = publish_record.apply_async(
                args=[record_id],
                eta=scheduled_at,
            )
        return str(result.id)
    if scheduled_at and scheduled_at > datetime.now(timezone.utc):
        asyncio.create_task(_run_at(scheduled_at, record_id))
    else:
        # inline 统一进 process_publish_record，内部按 auth_mode 分流（执行器不依赖 playwright 父导入）
        asyncio.create_task(process_publish_record(record_id))
    return f"inline-publish-{record_id}"


def dispatch_sync() -> str:
    if settings.task_mode == "celery":
        result = sync_platform_interactions.delay()
        return str(result.id)
    from app.services.processing import sync_interactions

    asyncio.create_task(sync_interactions())
    return "inline-sync"


def dispatch_collect_accounts(account_ids: list[int]) -> str:
    if settings.task_mode == "celery":
        from app.tasks.browser_metrics import collect_accounts_metrics

        result = collect_accounts_metrics.delay(account_ids)
        return str(result.id)
    from app.services.browser.collect import collect_for_accounts

    # 手动回采自开 SessionLocal，不依赖请求会话；子进程最长 300s，放后台跑
    asyncio.create_task(collect_for_accounts(account_ids))
    return f"inline-collect-{account_ids[0] if account_ids else 0}"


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
