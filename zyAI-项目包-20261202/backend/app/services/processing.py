from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select

from app.config import settings
from app.database import SessionLocal
from app.models import (
    Comment,
    DirectMessage,
    PublishMetricSnapshot,
    PublishRecord,
    Script,
    SocialAccount,
    UsageLog,
    VideoTask,
)
from app.schemas import ScriptPlan
from app.services.account_tokens import ensure_account_access_token
from app.services.ai_video import ai_video_service
from app.services.encryption import decrypt_token
from app.services.errors import ExternalServiceError, IntegrationNotConfigured
from app.services.llm import get_llm_provider
from app.services.platforms import get_platform_adapter
from app.services.platforms.base import AccountCredentials
from app.services.storage import storage_service
from app.services.video import video_service


def _safe_error(exc: Exception) -> str:
    if isinstance(exc, IntegrationNotConfigured):
        return str(exc)
    if isinstance(exc, ExternalServiceError):
        return str(exc)[:1000]
    return "任务执行失败，请查看 Worker 日志"


def _metric_int(metrics: dict, name: str) -> int:
    value = metrics.get(name, 0)
    if isinstance(value, bool):
        return 0
    if isinstance(value, (int, float, str)) and str(value).isdigit():
        return int(value)
    return 0


async def record_metric_snapshot(
    db,
    record: PublishRecord,
    *,
    source: str,
    captured_at: datetime,
) -> bool:
    """Append an interaction-metrics snapshot; skip if identical to the latest point."""
    latest = await db.scalar(
        select(PublishMetricSnapshot)
        .where(PublishMetricSnapshot.publish_record_id == record.id)
        .order_by(
            PublishMetricSnapshot.captured_at.desc(),
            PublishMetricSnapshot.id.desc(),
        )
        .limit(1)
    )
    metrics = record.metrics_json or {}
    values = {key: _metric_int(metrics, key) for key in ("views", "likes", "comments", "shares")}
    if latest is not None and all(getattr(latest, key) == value for key, value in values.items()):
        return False
    db.add(
        PublishMetricSnapshot(
            publish_record_id=record.id,
            agent_id=record.agent_id,
            platform=record.platform,
            source=source,
            captured_at=captured_at,
            **values,
        )
    )
    await db.flush()
    return True


async def process_video_task(task_id: int) -> None:
    async with SessionLocal() as db:
        task = await db.get(VideoTask, task_id)
        if task is None:
            return
        script = await db.get(Script, task.script_id)
        if script is None:
            task.status = "failed"
            task.error_msg = "关联方案不存在"
            await db.commit()
            return
        task.status = "processing"
        task.progress = 5
        task.error_msg = None
        await db.commit()
        agent_id = task.agent_id
        task_settings = dict(task.settings_json)
        voice_type = str(task_settings.get("voice_type", "female_warm"))
        video_provider = str(task_settings.get("video_provider", "classic"))

    async def update_progress(progress: int) -> None:
        async with SessionLocal() as progress_db:
            current = await progress_db.get(VideoTask, task_id)
            if current is not None and current.status == "processing":
                current.progress = max(current.progress, min(progress, 99))
                await progress_db.commit()

    async def update_provider_state(changes: dict) -> None:
        task_settings.update(changes)
        async with SessionLocal() as state_db:
            current = await state_db.get(VideoTask, task_id)
            if current is not None:
                current.settings_json = {**current.settings_json, **changes}
                await state_db.commit()

    try:
        plan = ScriptPlan.model_validate(script.content_json)
        if video_provider == "classic":
            result = await video_service.generate(
                task_id,
                plan,
                voice_type=voice_type,
                on_progress=update_progress,
            )
            output_duration = plan.total_duration
        else:
            output_duration = int(task_settings.get("duration") or 5)
            result = await ai_video_service.generate(
                video_provider,
                task_id,
                plan,
                aspect_ratio=str(task_settings.get("aspect_ratio", "9:16")),
                duration=output_duration,
                current=task_settings,
                on_progress=update_progress,
                on_state=update_provider_state,
            )
        async with SessionLocal() as db:
            task = await db.get(VideoTask, task_id)
            if task is None:
                return
            task.status = "completed"
            task.progress = 100
            task.video_url = result["video_url"]
            task.thumbnail_url = result["thumbnail_url"]
            task.video_object_key = result["video_object_key"]
            task.thumbnail_object_key = result["thumbnail_object_key"]
            task.duration = output_duration
            task.settings_json = {
                **task.settings_json,
                "provider_state": "completed",
            }
            task.completed_at = datetime.now(timezone.utc)
            script = await db.get(Script, task.script_id)
            if script is not None:
                script.status = "video_ready"
            db.add(
                UsageLog(
                    agent_id=agent_id,
                    type="video",
                    detail={
                        "task_id": task_id,
                        "duration": output_duration,
                        "video_provider": video_provider,
                    },
                )
            )
            temp_keys = list((task.settings_json or {}).get("dh_temp_object_keys") or [])
            await db.commit()
        # 数字人临时公网素材：成片完成后立即删除，缩小暴露窗口
        # （失败任务不删，续跑/重投时火山可能回拉；残留由 OSS 生命周期兜底）
        for key in temp_keys:
            try:
                await storage_service.delete_object(key)
            except Exception:
                pass
    except Exception as exc:
        async with SessionLocal() as db:
            task = await db.get(VideoTask, task_id)
            if task is not None:
                task.status = "failed"
                task.error_msg = _safe_error(exc)
                task.completed_at = datetime.now(timezone.utc)
                task.retry_count += 1
                script = await db.get(Script, task.script_id)
                if script is not None:
                    script.status = "confirmed"
                await db.commit()
        raise


async def process_publish_record(record_id: int) -> None:
    # 浏览器扫码账号先探测分流：执行器要横跨数分钟的子进程作业，
    # 绝不能被本函数的读事务包住（SQLite 长事务会锁死后续写入），故提前独立返回。
    async with SessionLocal() as probe:
        account_mode = await probe.scalar(
            select(SocialAccount.auth_mode)
            .join(PublishRecord, PublishRecord.social_account_id == SocialAccount.id)
            .where(PublishRecord.id == record_id)
        )
    if account_mode == "browser":
        # 惰性导入避免未装 playwright 时影响本模块加载；守卫逻辑在执行器内自洽
        from app.services.browser.executor import process_browser_publish_record

        await process_browser_publish_record(record_id)
        return

    async with SessionLocal() as db:
        record = await db.get(PublishRecord, record_id)
        if record is None or record.status == "published":
            return
        video = await db.get(VideoTask, record.video_task_id)
        account = (
            await db.get(SocialAccount, record.social_account_id)
            if record.social_account_id
            else None
        )
        if video is None or video.status != "completed" or not video.video_object_key:
            record.status = "failed"
            record.error_msg = "视频任务尚未完成"
            await db.commit()
            return
        if account is None:
            record.status = "failed"
            record.error_msg = "平台账号不存在或已解绑"
            await db.commit()
            return

        record.status = "publishing"
        record.last_attempt_at = datetime.now(timezone.utc)
        record.error_msg = None
        await db.commit()
        try:
            access_token = await ensure_account_access_token(db, account)
            credentials = AccountCredentials(
                platform_uid=account.platform_uid,
                access_token=access_token,
                refresh_token=(
                    decrypt_token(account.refresh_token_encrypted)
                    if account.refresh_token_encrypted
                    else ""
                ),
                scope=account.scope,
            )
        except Exception as exc:
            record.status = "failed"
            record.error_msg = _safe_error(exc)
            record.retry_count += 1
            await db.commit()
            raise
        video_key = video.video_object_key
        thumbnail_key = video.thumbnail_object_key
        title = record.title
        hashtags = [item for item in record.hashtags.split(" ") if item]
        agent_id = record.agent_id
        platform = record.platform

    work_dir = settings.resolve_project_path(settings.video_work_root) / f"publish-{record_id}"
    work_dir.mkdir(parents=True, exist_ok=True)
    video_path = work_dir / "video.mp4"
    cover_path = work_dir / "cover.jpg"
    try:
        await storage_service.download(video_key, video_path)
        if not thumbnail_key:
            raise ExternalServiceError("视频封面不存在")
        await storage_service.download(thumbnail_key, cover_path)
        adapter = get_platform_adapter(platform, credentials)
        result = await adapter.upload_and_publish(video_path, cover_path, title, hashtags)
        async with SessionLocal() as db:
            record = await db.get(PublishRecord, record_id)
            if record is None:
                return
            record.status = "pending_review" if result.pending_review else "published"
            record.platform_video_id = result.video_id
            record.platform_video_url = result.video_url
            record.published_at = datetime.now(timezone.utc)
            initial = result.raw.get("video_info", {})
            record.metrics_json = {
                **record.metrics_json,
                "pending_review": result.pending_review,
                "views": int(initial.get("view_count") or 0),
                "likes": int(initial.get("like_count") or 0),
                "comments": int(initial.get("comment_count") or 0),
            }
            await record_metric_snapshot(
                db, record, source="publish", captured_at=record.published_at
            )
            db.add(
                UsageLog(
                    agent_id=agent_id,
                    type="publish",
                    detail={"record_id": record_id, "platform": platform},
                )
            )
            await db.commit()
    except Exception as exc:
        async with SessionLocal() as db:
            record = await db.get(PublishRecord, record_id)
            if record is not None:
                record.status = "failed"
                record.error_msg = _safe_error(exc)
                record.retry_count += 1
                await db.commit()
        raise


async def sync_interactions() -> dict[str, int]:
    comments_added = 0
    messages_added = 0
    async with SessionLocal() as db:
        records = (
            await db.scalars(
                select(PublishRecord).where(
                    PublishRecord.status.in_(("published", "pending_review")),
                    PublishRecord.platform_video_id.is_not(None),
                    PublishRecord.social_account_id.is_not(None),
                )
            )
        ).all()
        llm = get_llm_provider()
        synced_accounts: set[int] = set()

        for record in records:
            account = await db.get(SocialAccount, record.social_account_id)
            if account is None or account.status != "active":
                continue
            if account.auth_mode != "oauth":
                continue  # manual/browser 账号没有官方 API；browser 指标走回采任务
            try:
                access_token = await ensure_account_access_token(db, account)
                credentials = AccountCredentials(
                    platform_uid=account.platform_uid,
                    access_token=access_token,
                    scope=account.scope,
                )
                adapter = get_platform_adapter(account.platform, credentials)
                metrics = await adapter.get_video_metrics(str(record.platform_video_id))
                if metrics:
                    now = datetime.now(timezone.utc)
                    record.metrics_json = {
                        **record.metrics_json,
                        **metrics,
                        "last_synced_at": now.isoformat(),
                    }
                    await record_metric_snapshot(db, record, source="sync", captured_at=now)
                    if not bool(metrics.get("pending_review", False)):
                        record.status = "published"
                incoming = await adapter.get_comments(str(record.platform_video_id))
                for item in incoming:
                    exists = await db.scalar(
                        select(Comment.id).where(
                            Comment.platform == account.platform,
                            Comment.platform_comment_id == item.comment_id,
                        )
                    )
                    if exists:
                        continue
                    sentiment = await llm.analyze_sentiment(item.content)
                    db.add(
                        Comment(
                            publish_record_id=record.id,
                            agent_id=record.agent_id,
                            platform=account.platform,
                            platform_comment_id=item.comment_id,
                            platform_user_id=item.user_id,
                            platform_user_name=item.user_name,
                            platform_user_avatar=item.user_avatar,
                            content=item.content,
                            sentiment=sentiment,
                            created_at=item.created_at,
                        )
                    )
                    comments_added += 1

                if account.id not in synced_accounts:
                    messages = await adapter.get_messages()
                    for item in messages:
                        exists = await db.scalar(
                            select(DirectMessage.id).where(
                                DirectMessage.social_account_id == account.id,
                                DirectMessage.platform_message_id == item.message_id,
                            )
                        )
                        if exists:
                            continue
                        db.add(
                            DirectMessage(
                                agent_id=account.agent_id,
                                social_account_id=account.id,
                                platform=account.platform,
                                platform_user_id=item.user_id,
                                platform_user_name=item.user_name,
                                platform_message_id=item.message_id,
                                direction=item.direction,
                                content=item.content,
                                is_read=False,
                                created_at=item.created_at,
                            )
                        )
                        messages_added += 1
                    synced_accounts.add(account.id)
            except Exception as exc:
                account.metadata_json = {
                    **account.metadata_json,
                    "last_sync_error": _safe_error(exc),
                    "last_sync_at": datetime.now(timezone.utc).isoformat(),
                }
        await db.commit()
    return {"comments_added": comments_added, "messages_added": messages_added}
