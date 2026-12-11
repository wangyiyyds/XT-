from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, select

from app.dependencies import CurrentAgent, DatabaseSession
from app.models import (
    PUBLISH_PLATFORM_CODES,
    Comment,
    PublishMetricSnapshot,
    PublishRecord,
    SocialAccount,
    UsageLog,
    VideoTask,
)
from app.schemas import (
    DashboardOverview,
    MetricTrendPoint,
    MetricTrendResponse,
    MetricValues,
    PlatformStatsItem,
    PlatformStatsResponse,
    PublishMetricItem,
    PublishMetricListResponse,
    UsageItem,
    UsageResponse,
)


router = APIRouter(prefix="/dashboard", tags=["dashboard"])


def _metric(record: PublishRecord, name: str) -> int:
    value = record.metrics_json.get(name, 0)
    return int(value) if isinstance(value, (int, float, str)) and str(value).isdigit() else 0


def _range_start(range_value: str, now: datetime) -> datetime:
    return {
        "today": now.replace(hour=0, minute=0, second=0, microsecond=0),
        "7d": now - timedelta(days=7),
        "30d": now - timedelta(days=30),
    }[range_value]


def _snapshot_values(snapshot: PublishMetricSnapshot) -> MetricValues:
    return MetricValues(
        views=snapshot.views,
        likes=snapshot.likes,
        comments=snapshot.comments,
        shares=snapshot.shares,
    )


def _metrics_last_synced(record: PublishRecord) -> datetime | None:
    raw = (record.metrics_json or {}).get("last_synced_at")
    if isinstance(raw, str) and raw:
        try:
            return datetime.fromisoformat(raw)
        except ValueError:
            return None
    return None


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
    for platform in PUBLISH_PLATFORM_CODES:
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


@router.get("/publish-metrics", response_model=PublishMetricListResponse)
async def publish_metrics(
    current_agent: CurrentAgent,
    db: DatabaseSession,
    range_value: Literal["today", "7d", "30d"] = Query(default="7d", alias="range"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> PublishMetricListResponse:
    start = _range_start(range_value, datetime.now(timezone.utc))
    conditions = (
        PublishRecord.agent_id == current_agent.id,
        PublishRecord.status.in_(("published", "pending_review")),
        PublishRecord.created_at >= start,
    )
    total = await db.scalar(select(func.count(PublishRecord.id)).where(*conditions)) or 0
    records = list(
        (
            await db.scalars(
                select(PublishRecord)
                .where(*conditions)
                .order_by(PublishRecord.created_at.desc(), PublishRecord.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        ).all()
    )

    snapshots_by_record: dict[int, list[PublishMetricSnapshot]] = {
        record.id: [] for record in records
    }
    if records:
        snapshots = (
            await db.scalars(
                select(PublishMetricSnapshot)
                .where(PublishMetricSnapshot.publish_record_id.in_(list(snapshots_by_record)))
                .order_by(
                    PublishMetricSnapshot.publish_record_id,
                    PublishMetricSnapshot.captured_at.desc(),
                    PublishMetricSnapshot.id.desc(),
                )
            )
        ).all()
        for snapshot in snapshots:
            snapshots_by_record[snapshot.publish_record_id].append(snapshot)

    account_ids = {record.social_account_id for record in records if record.social_account_id}
    error_account_ids: set[int] = set()
    if account_ids:
        accounts = (
            await db.scalars(select(SocialAccount).where(SocialAccount.id.in_(account_ids)))
        ).all()
        error_account_ids = {
            account.id
            for account in accounts
            if account.metadata_json and account.metadata_json.get("last_sync_error")
        }

    items = []
    for record in records:
        points = snapshots_by_record.get(record.id, [])
        latest = _snapshot_values(points[0]) if points else MetricValues(
            views=0, likes=0, comments=0, shares=0
        )
        delta = None
        if len(points) >= 2:
            previous = _snapshot_values(points[1])
            delta = MetricValues(
                views=latest.views - previous.views,
                likes=latest.likes - previous.likes,
                comments=latest.comments - previous.comments,
                shares=latest.shares - previous.shares,
            )
        items.append(
            PublishMetricItem(
                record_id=record.id,
                title=record.title,
                platform=record.platform,
                platform_video_url=record.platform_video_url,
                status=record.status,
                published_at=record.published_at,
                # metrics_json 的时间戳在"同步成功但值未变"时也会刷新，优先于快照点
                last_synced_at=_metrics_last_synced(record)
                or (points[0].captured_at if points else None),
                has_error=bool(record.social_account_id in error_account_ids),
                snapshot_count=len(points),
                latest=latest,
                delta=delta,
            )
        )
    has_snapshots = any(points for points in snapshots_by_record.values())
    return PublishMetricListResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        data_mode="live" if has_snapshots else "empty",
    )


@router.get("/publish-metrics/{record_id}/trend", response_model=MetricTrendResponse)
async def publish_metric_trend(
    record_id: int,
    current_agent: CurrentAgent,
    db: DatabaseSession,
    range_value: Literal["today", "7d", "30d", "all"] = Query(default="30d", alias="range"),
) -> MetricTrendResponse:
    record = await db.get(PublishRecord, record_id)
    if record is None or record.agent_id != current_agent.id:
        raise HTTPException(status_code=404, detail="发布记录不存在")

    conditions = [PublishMetricSnapshot.publish_record_id == record.id]
    if range_value != "all":
        conditions.append(
            PublishMetricSnapshot.captured_at >= _range_start(
                range_value, datetime.now(timezone.utc)
            )
        )
    points = list(
        (
            await db.scalars(
                select(PublishMetricSnapshot)
                .where(*conditions)
                .order_by(
                    PublishMetricSnapshot.captured_at.asc(), PublishMetricSnapshot.id.asc()
                )
            )
        ).all()
    )
    snapshot_total = (
        await db.scalar(
            select(func.count(PublishMetricSnapshot.id)).where(
                PublishMetricSnapshot.publish_record_id == record.id
            )
        )
        or 0
    )
    max_captured = await db.scalar(
        select(func.max(PublishMetricSnapshot.captured_at)).where(
            PublishMetricSnapshot.publish_record_id == record.id
        )
    )
    return MetricTrendResponse(
        record_id=record.id,
        title=record.title,
        platform=record.platform,
        platform_video_url=record.platform_video_url,
        status=record.status,
        published_at=record.published_at,
        last_synced_at=_metrics_last_synced(record) or max_captured,
        snapshot_total=snapshot_total,
        range=range_value,
        items=[
            MetricTrendPoint(
                captured_at=point.captured_at,
                source=point.source,
                views=point.views,
                likes=point.likes,
                comments=point.comments,
                shares=point.shares,
            )
            for point in points
        ],
    )
