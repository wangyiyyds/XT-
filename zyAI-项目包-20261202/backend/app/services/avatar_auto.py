from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import Script, UsageLog, VideoTask
from app.services.capabilities import get_capabilities
from app.services.video_quotes import create_video_quote
from app.tasks.dispatch import dispatch_video


logger = logging.getLogger(__name__)

AUTO_PROVIDER = "volc_avatar"


def _avatar_capability() -> dict[str, Any] | None:
    providers = get_capabilities()["video"].get("providers", [])
    return next((item for item in providers if item["id"] == AUTO_PROVIDER), None)


async def maybe_auto_avatar(
    db: AsyncSession,
    script: Script,
    *,
    trigger: str,
) -> int | None:
    """文案确认→自动创建火山数字人合成任务。

    安全闸：总开关 volc_avatar_auto、凭证已配置、单价已配置（防无声计费）、
    同一文案幂等（已有任务不再建，失败也不自动重触发，重试走原有人工端点）。
    任何失败只记日志，绝不影响"文案确认"本身。返回新建 VideoTask.id 或 None。
    """
    try:
        if not settings.volc_avatar_auto:
            return None
        if not settings.volc_avatar_configured:
            logger.info("avatar_auto_skip agent_id=%s script_id=%s reason=not_configured", script.agent_id, script.id)
            return None
        if settings.volc_avatar_cny_per_second is None:
            logger.warning(
                "avatar_auto_skip agent_id=%s script_id=%s reason=price_not_configured",
                script.agent_id,
                script.id,
            )
            return None
        capability = _avatar_capability()
        if capability is None or not capability.get("configured"):
            logger.warning(
                "avatar_auto_skip agent_id=%s script_id=%s reason=missing_deps missing=%s",
                script.agent_id,
                script.id,
                (capability or {}).get("missing"),
            )
            return None
        existing = await db.scalar(
            select(VideoTask.id).where(
                VideoTask.script_id == script.id,
                VideoTask.agent_id == script.agent_id,
            ).limit(1)
        )
        if existing is not None:
            return None

        duration = int(script.total_duration or 0)
        if duration < 3:
            logger.info("avatar_auto_skip agent_id=%s script_id=%s reason=too_short", script.agent_id, script.id)
            return None
        quote = create_video_quote(
            agent_id=script.agent_id,
            provider=AUTO_PROVIDER,
            model=str(capability.get("model") or AUTO_PROVIDER),
            aspect_ratio="9:16",
            duration=duration,
        )
        if not quote.get("quote_token"):
            logger.warning(
                "avatar_auto_skip agent_id=%s script_id=%s reason=quote_unavailable",
                script.agent_id,
                script.id,
            )
            return None
        task = VideoTask(
            script_id=script.id,
            agent_id=script.agent_id,
            settings_json={
                "voice_type": settings.digital_human_voice_type or "female_warm",
                "video_provider": AUTO_PROVIDER,
                "provider_model": capability.get("model"),
                "aspect_ratio": "9:16",
                "duration": duration,
                "paid_confirmed": True,
                "auto": True,
                "trigger": trigger,
                "quote_id": quote["quote_id"],
                "quoted_amount_minor": quote["amount_minor"],
                "quote_currency": quote["currency"],
                "provider_state": "prepared",
            },
        )
        db.add(task)
        script.status = "generating_video"
        db.add(
            UsageLog(
                agent_id=script.agent_id,
                type="video",
                detail={
                    "action": "auto_avatar_task",
                    "trigger": trigger,
                    "script_id": script.id,
                    "video_provider": AUTO_PROVIDER,
                    "quoted_amount_minor": quote["amount_minor"],
                    "quote_currency": quote["currency"],
                },
            )
        )
        await db.commit()
        await db.refresh(task)
        task.celery_task_id = dispatch_video(task.id)
        await db.commit()
        logger.info(
            "avatar_auto_created agent_id=%s script_id=%s task_id=%s duration=%s",
            script.agent_id,
            script.id,
            task.id,
            duration,
        )
        return task.id
    except Exception:
        # 自动合成异常绝不影响文案确认主流程
        logger.exception("avatar_auto_failed agent_id=%s script_id=%s", script.agent_id, script.id)
        try:
            await db.rollback()
        except Exception:  # pragma: no cover
            pass
        return None
