from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, select

from app.config import settings
from app.dependencies import CurrentAgent, DatabaseSession
from app.models import PublishRecord, SocialAccount, VideoTask
from app.schemas import (
    PublishBatchResponse,
    PublishCreateRequest,
    PublishListResponse,
    PublishRecordResponse,
)
from app.tasks.dispatch import dispatch_publish


router = APIRouter(prefix="/publish", tags=["publishing"])


async def _owned_record(
    db: DatabaseSession,
    record_id: int,
    agent_id: int,
) -> PublishRecord:
    record = await db.scalar(
        select(PublishRecord).where(
            PublishRecord.id == record_id,
            PublishRecord.agent_id == agent_id,
        )
    )
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="分发记录不存在")
    return record


@router.post("", response_model=PublishBatchResponse, status_code=status.HTTP_201_CREATED)
async def create_publish_records(
    payload: PublishCreateRequest,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> PublishBatchResponse:
    video = await db.scalar(
        select(VideoTask).where(
            VideoTask.id == payload.video_task_id,
            VideoTask.agent_id == current_agent.id,
        )
    )
    if video is None or video.status != "completed" or not video.video_url:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="视频尚未生成完成")

    scheduled_at = payload.scheduled_at
    if scheduled_at and scheduled_at.tzinfo is None:
        scheduled_at = scheduled_at.replace(tzinfo=timezone.utc)
    if scheduled_at and scheduled_at <= datetime.now(timezone.utc):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="定时时间必须晚于当前时间")

    accounts: dict[str, SocialAccount | None] = {}
    for platform in payload.platforms:
        if platform == "wechat" and settings.wechat_publish_mode == "manual":
            accounts[platform] = await db.scalar(
                select(SocialAccount)
                .where(
                    SocialAccount.agent_id == current_agent.id,
                    SocialAccount.platform == platform,
                    SocialAccount.status == "active",
                )
                .order_by(SocialAccount.created_at.desc())
            )
            continue
        account = await db.scalar(
            select(SocialAccount)
            .where(
                SocialAccount.agent_id == current_agent.id,
                SocialAccount.platform == platform,
                SocialAccount.status == "active",
            )
            .order_by(SocialAccount.created_at.desc())
        )
        if account is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"请先绑定 {platform} 平台账号",
            )
        accounts[platform] = account

    records: list[PublishRecord] = []
    hashtags = " ".join(
        tag if tag.startswith("#") else f"#{tag}" for tag in payload.hashtags
    )
    for platform in payload.platforms:
        account = accounts[platform]
        manual = platform == "wechat" and settings.wechat_publish_mode == "manual"
        record = PublishRecord(
            video_task_id=video.id,
            agent_id=current_agent.id,
            social_account_id=account.id if account else None,
            platform=platform,
            title=payload.title,
            hashtags=hashtags,
            status="waiting_manual" if manual else ("scheduled" if scheduled_at else "pending"),
            scheduled_at=scheduled_at,
            manual_handoff_json=(
                {
                    "video_url": video.video_url,
                    "thumbnail_url": video.thumbnail_url,
                    "title": payload.title,
                    "hashtags": hashtags,
                    "instructions": "下载视频后前往视频号助手上传，并在完成后人工确认。",
                }
                if manual
                else {}
            ),
        )
        db.add(record)
        records.append(record)
    await db.commit()
    for record in records:
        await db.refresh(record)
        if record.status != "waiting_manual":
            if not (scheduled_at and settings.task_mode == "celery"):
                dispatch_publish(record.id, scheduled_at)
    return PublishBatchResponse(items=records)


@router.get("", response_model=PublishListResponse)
async def list_publish_records(
    current_agent: CurrentAgent,
    db: DatabaseSession,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> PublishListResponse:
    clause = PublishRecord.agent_id == current_agent.id
    total = await db.scalar(select(func.count(PublishRecord.id)).where(clause)) or 0
    items = (
        await db.scalars(
            select(PublishRecord)
            .where(clause)
            .order_by(PublishRecord.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()
    return PublishListResponse(items=list(items), total=total, page=page, page_size=page_size)


@router.get("/{record_id}", response_model=PublishRecordResponse)
async def get_publish_record(
    record_id: int,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> PublishRecord:
    return await _owned_record(db, record_id, current_agent.id)


@router.post("/{record_id}/retry", response_model=PublishRecordResponse)
async def retry_publish_record(
    record_id: int,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> PublishRecord:
    record = await _owned_record(db, record_id, current_agent.id)
    if record.status != "failed":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="只有失败记录可以重试")
    if record.retry_count >= 3:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="已达到最大重试次数")
    record.status = "pending"
    record.error_msg = None
    await db.commit()
    dispatch_publish(record.id)
    await db.refresh(record)
    return record


@router.post("/{record_id}/manual-complete", response_model=PublishRecordResponse)
async def complete_manual_publish(
    record_id: int,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> PublishRecord:
    record = await _owned_record(db, record_id, current_agent.id)
    if record.status != "waiting_manual":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="该记录不是手动发布任务")
    record.status = "published"
    record.published_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(record)
    return record
