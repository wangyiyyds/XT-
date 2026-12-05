from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Query
from sqlalchemy import func, select

from app.dependencies import CurrentAgent, DatabaseSession
from app.models import Comment, PublishRecord, UsageLog, VideoTask
from app.schemas import (
    DashboardOverview,
    PlatformStatsItem,
    PlatformStatsResponse,
    UsageItem,
    UsageResponse,
)


router = APIRouter(prefix="/dashboard", tags=["dashboard"])


def _metric(record: PublishRecord, name: str) -> int:
    value = record.metrics_json.get(name, 0)
    return int(value) if isinstance(value, (int, float, str)) and str(value).isdigit() else 0


async def _records_since(
    db: DatabaseSession,
    agent_id: int,
    start: datetime,
) -> list[PublishRecord]:
    return list(
        (
            await db.scalars(
                select(PublishRecord).where(
                    PublishRecord.agent_id == agent_id,
                    PublishRecord.created_at >= start,
                )
            )
        ).all()
    )


@router.get("/overview", response_model=DashboardOverview)
async def overview(
    current_agent: CurrentAgent,
    db: DatabaseSession,
    range_value: Literal["today", "7d", "30d"] = Query(default="7d", alias="range"),
) -> DashboardOverview:
    now = datetime.now(timezone.utc)
    start = {
        "today": now.replace(hour=0, minute=0, second=0, microsecond=0),
        "7d": now - timedelta(days=7),
        "30d": now - timedelta(days=30),
    }[range_value]

    videos_total = (
        await db.scalar(
            select(func.count(VideoTask.id)).where(
                VideoTask.agent_id == current_agent.id,
                VideoTask.created_at >= start,
            )
        )
        or 0
    )
    records = await _records_since(db, current_agent.id, start)
    publishes_total = len(records)
    pending_comments = (
        await db.scalar(
            select(func.count(Comment.id)).where(
                Comment.agent_id == current_agent.id,
                Comment.reply_status == "pending",
                Comment.created_at >= start,
            )
        )
        or 0
    )

    return DashboardOverview(
        range=range_value,
        videos_total=videos_total,
        publishes_total=publishes_total,
        views_total=sum(_metric(record, "views") for record in records),
        interactions_total=sum(
            _metric(record, "likes")
            + _metric(record, "comments")
            + _metric(record, "shares")
            for record in records
        ),
        pending_comments=pending_comments,
        monthly_quota=current_agent.monthly_quota,
        used_quota=current_agent.used_quota,
        data_mode="live" if any(record.metrics_json for record in records) else "empty",
    )


@router.get("/platform-stats", response_model=PlatformStatsResponse)
async def platform_stats(
    current_agent: CurrentAgent,
    db: DatabaseSession,
    range_value: Literal["today", "7d", "30d"] = Query(default="7d", alias="range"),
) -> PlatformStatsResponse:
    now = datetime.now(timezone.utc)
    start = {
        "today": now.replace(hour=0, minute=0, second=0, microsecond=0),
        "7d": now - timedelta(days=7),
        "30d": now - timedelta(days=30),
    }[range_value]
    records = await _records_since(db, current_agent.id, start)
    items = []
    for platform in ("douyin", "kuaishou", "wechat"):
        platform_records = [record for record in records if record.platform == platform]
        items.append(
            PlatformStatsItem(
                platform=platform,
                publishes=len(platform_records),
                views=sum(_metric(record, "views") for record in platform_records),
                interactions=sum(
                    _metric(record, "likes")
                    + _metric(record, "comments")
                    + _metric(record, "shares")
                    for record in platform_records
                ),
            )
        )
    return PlatformStatsResponse(
        items=items,
        data_mode="live" if any(record.metrics_json for record in records) else "empty",
    )


@router.get("/usage", response_model=UsageResponse)
async def usage(current_agent: CurrentAgent, db: DatabaseSession) -> UsageResponse:
    month_start = datetime.now(timezone.utc).replace(
        day=1,
        hour=0,
        minute=0,
        second=0,
        microsecond=0,
    )
    rows = (
        await db.execute(
            select(
                UsageLog.type,
                func.count(UsageLog.id),
                func.coalesce(func.sum(UsageLog.cost_tokens), 0),
            )
            .where(
                UsageLog.agent_id == current_agent.id,
                UsageLog.created_at >= month_start,
            )
            .group_by(UsageLog.type)
        )
    ).all()
    return UsageResponse(
        items=[
            UsageItem(type=row[0], count=int(row[1]), cost_tokens=int(row[2]))
            for row in rows
        ],
        monthly_quota=current_agent.monthly_quota,
        used_quota=current_agent.used_quota,
    )
