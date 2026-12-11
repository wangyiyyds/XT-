from __future__ import annotations

from datetime import datetime, timedelta, timezone

from typing import Literal

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, select

from app.config import settings
from app.dependencies import CurrentAgent, DatabaseSession
from app.models import (
    PUBLISH_PLATFORM_CODES,
    PublishPreference,
    PublishRecord,
    SocialAccount,
    VideoTask,
)
from app.schemas import (
    PublishBatchResponse,
    PublishCreateRequest,
    PublishListResponse,
    PublishMetricsAccount,
    PublishMetricsDm,
    PublishMetricsItem,
    PublishMetricsPlatform,
    PublishMetricsSummaryResponse,
    PublishOneClickRequest,
    PublishOneClickResponse,
    PublishPreferenceResponse,
    PublishPreferenceUpdate,
    PublishRecordResponse,
    PublishSkipItem,
)
from app.services.capabilities import get_capabilities
from app.tasks.dispatch import dispatch_publish


router = APIRouter(prefix="/publish", tags=["publishing"])

# 手动交接（拉起平台发布页）物料：平台未开通自动发布时，发布=复制文案+下载视频+打开此页
PLATFORM_HANDOFF = {
    "douyin": {
        "label": "抖音",
        "creator_upload_url": "https://creator.douyin.com/creator-micro/content/upload",
        "instructions": "复制文案、下载成片后，在打开的抖音创作者中心上传发布；完成后回来点「已发布」。",
    },
    "kuaishou": {
        "label": "快手",
        "creator_upload_url": "https://cp.kuaishou.com/article/publish/video",
        "instructions": "复制文案、下载成片后，在打开的快手创作者平台上传发布；完成后回来点「已发布」。",
    },
    "wechat": {
        "label": "视频号",
        "creator_upload_url": "https://channels.weixin.qq.com",
        "instructions": "下载视频后前往视频号助手上传，并在完成后人工确认。",
    },
    "xiaohongshu": {
        "label": "小红书",
        "creator_upload_url": "https://creator.xiaohongshu.com/publish/publish",
        "instructions": "下载视频后前往小红书创作中心上传发布；完成后回来点「已发布」。",
    },
}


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

    # 手动发布入口语义：交接单不按账号扇出、不排期，防御掉误传参数
    if payload.mode == "manual" and (payload.account_ids or payload.scheduled_at):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="手动发布不支持指定账号与定时",
        )
    entries, _skipped = await _build_records(
        db,
        video=video,
        agent_id=current_agent.id,
        platforms=payload.platforms,
        title=payload.title,
        hashtags=_join_hashtags(payload.hashtags),
        scheduled_at=scheduled_at,
        account_ids=payload.account_ids,
        on_unbound="raise",
        force_manual=payload.mode == "manual",
    )
    await db.commit()
    for record, _created, is_browser in entries:
        await db.refresh(record)
        # waiting_manual/waiting_login 不投递；复用的 published 记录也不能再触发分发
        if record.status not in ("waiting_manual", "waiting_login", "published"):
            if not (scheduled_at and settings.task_mode == "celery"):
                dispatch_publish(record.id, scheduled_at, browser=is_browser)
    return PublishBatchResponse(items=[record for record, _c, _b in entries])


def _join_hashtags(tags: list[str]) -> str:
    return " ".join(tag if tag.startswith("#") else f"#{tag}" for tag in tags)


async def _build_records(
    db: DatabaseSession,
    *,
    video: VideoTask,
    agent_id: int,
    platforms: list[str],
    title: str,
    hashtags: str,
    scheduled_at: datetime | None,
    account_ids: list[int] | None,
    on_unbound: Literal["raise", "skip"],
    force_manual: bool = False,
) -> tuple[list[tuple[PublishRecord, bool, bool]], list[dict[str, str]]]:
    """逐平台选号建记录，返回 ([(record, created, is_browser)], skipped)。

    on_unbound="raise"：auto 平台无可用账号 → 整批 409（POST /publish 旧语义，勿改）。
    on_unbound="skip"：无账号的平台只记 skipped，不影响其他平台（一键发布语义）。
    force_manual=True：全部平台强制按手动交接处理（手动发布入口语义，免绑账号、不投递）。
    """
    # 能力驱动：该平台没开通自动发布 → 走手动交接（无需绑定账号）。
    # 将来配置了抖音/快手凭证后 auto_publish=True，自动回到"必须绑账号"的严格路径。
    platform_caps = get_capabilities()["platforms"]

    def is_handoff(platform: str) -> bool:
        return force_manual or not bool(platform_caps.get(platform, {}).get("auto_publish"))

    # 多账号扇出：account_ids 给定则该平台逐账号建记录（须属于本人且 active）；
    # 未给定的平台回退旧行为（该平台最新一个 active 账号）
    explicit: list[SocialAccount] = []
    if account_ids:
        explicit = list(
            await db.scalars(
                select(SocialAccount).where(
                    SocialAccount.id.in_(account_ids),
                    SocialAccount.agent_id == agent_id,
                    SocialAccount.status == "active",
                )
            )
        )
        if len(explicit) != len(set(account_ids)):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="account_ids 中存在无效或已解绑的账号",
            )

    entries: list[tuple[PublishRecord, bool, bool]] = []
    skipped: list[dict[str, str]] = []
    for platform in platforms:
        picked = [a for a in explicit if a.platform == platform]
        default = await db.scalar(
            select(SocialAccount)
            .where(
                SocialAccount.agent_id == agent_id,
                SocialAccount.platform == platform,
                SocialAccount.status == "active",
            )
            .order_by(SocialAccount.created_at.desc())
        )
        if picked:
            account_list: list[SocialAccount | None] = picked
        elif default is not None or is_handoff(platform):
            account_list = [default]
        elif on_unbound == "skip":
            skipped.append({"platform": platform, "reason": "unbound"})
            continue
        else:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"请先绑定 {platform} 平台账号",
            )
        for account in account_list:
            record, created = await _create_one_record(
                db,
                video=video,
                agent_id=agent_id,
                platform=platform,
                account=account,
                manual=is_handoff(platform),
                title=title,
                hashtags=hashtags,
                scheduled_at=scheduled_at,
            )
            if record is not None:
                entries.append(
                    (record, created, bool(account is not None and account.auth_mode == "browser"))
                )
    return entries, skipped


async def _create_one_record(
    db,
    *,
    video: VideoTask,
    agent_id: int,
    platform: str,
    account: SocialAccount | None,
    manual: bool,
    title: str,
    hashtags: str,
    scheduled_at: datetime | None,
) -> tuple[PublishRecord | None, bool]:
    # 幂等：同一 视频×平台×账号 已有活跃/已发布记录则复用——
    # 自动链路尤其重要：重复建记录=同内容对同账号发布两次，是账号风控大忌。
    # 自动路径必须按账号圈定（多账号扇出互不吞并）；手动交接沿用无账号口径。
    status_scope = (
        ("waiting_manual", "published")
        if manual
        else ("pending", "publishing", "scheduled", "waiting_login", "pending_review", "published")
    )
    conditions = [
        PublishRecord.agent_id == agent_id,
        PublishRecord.video_task_id == video.id,
        PublishRecord.platform == platform,
        PublishRecord.status.in_(status_scope),
    ]
    if not manual and account is not None:
        conditions.append(PublishRecord.social_account_id == account.id)
    existing = await db.scalar(
        select(PublishRecord).where(*conditions).order_by(PublishRecord.id.desc())
    )
    if existing is not None:
        return existing, False
    if account is None and not manual:
        # 理论不可达（auto 分支上层已保证有账号），防御
        return None, False
    if manual:
        status_value = "waiting_manual"
    elif account is not None and account.auth_mode == "browser" and account.login_status != "valid":
        # 浏览器账号未扫码/已过期：挂起等扫码，成功回调会自动重投（login_flow._requeue_waiting_records）
        status_value = "waiting_login"
    else:
        status_value = "scheduled" if scheduled_at else "pending"
    record = PublishRecord(
        video_task_id=video.id,
        agent_id=agent_id,
        social_account_id=account.id if account else None,
        platform=platform,
        title=title,
        hashtags=hashtags,
        status=status_value,
        scheduled_at=scheduled_at,
        manual_handoff_json=(
            {
                "video_url": video.video_url,
                "thumbnail_url": video.thumbnail_url,
                "title": title,
                "hashtags": hashtags,
                "creator_upload_url": PLATFORM_HANDOFF[platform]["creator_upload_url"],
                "platform_label": PLATFORM_HANDOFF[platform]["label"],
                "instructions": PLATFORM_HANDOFF[platform]["instructions"],
            }
            if manual
            else {}
        ),
    )
    if status_value == "waiting_login":
        record.browser_json = {"error_kind": "login_expired", "reason": "账号未扫码登录"}
    db.add(record)
    return record, True


@router.get("", response_model=PublishListResponse)
async def list_publish_records(
    current_agent: CurrentAgent,
    db: DatabaseSession,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    video_task_id: int | None = Query(default=None, ge=1),
    record_status: str | None = Query(default=None, alias="status"),
) -> PublishListResponse:
    # 聊天页成片卡片刷新后恢复发布状态：GET /publish?video_task_id=N
    clauses = [PublishRecord.agent_id == current_agent.id]
    if video_task_id is not None:
        clauses.append(PublishRecord.video_task_id == video_task_id)
    if record_status:
        clauses.append(PublishRecord.status == record_status)
    total = await db.scalar(select(func.count(PublishRecord.id)).where(*clauses)) or 0
    items = (
        await db.scalars(
            select(PublishRecord)
            .where(*clauses)
            .order_by(PublishRecord.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()
    return PublishListResponse(items=list(items), total=total, page=page, page_size=page_size)


async def _load_preference_map(db: DatabaseSession, agent_id: int) -> dict[str, bool]:
    # 无偏好行 = 四平台全开（默认放读取端，存量 agent 零迁移成本）
    pref = await db.scalar(
        select(PublishPreference).where(PublishPreference.agent_id == agent_id)
    )
    stored = (pref.platforms_json or {}) if pref is not None else {}
    return {p: bool(stored.get(p, True)) for p in PUBLISH_PLATFORM_CODES}


@router.get("/preferences", response_model=PublishPreferenceResponse)
async def get_publish_preferences(
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> PublishPreferenceResponse:
    return PublishPreferenceResponse(platforms=await _load_preference_map(db, current_agent.id))


@router.put("/preferences", response_model=PublishPreferenceResponse)
async def update_publish_preferences(
    payload: PublishPreferenceUpdate,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> PublishPreferenceResponse:
    enabled = set(payload.platforms)
    platforms = {p: p in enabled for p in PUBLISH_PLATFORM_CODES}
    pref = await db.scalar(
        select(PublishPreference).where(PublishPreference.agent_id == current_agent.id)
    )
    if pref is None:
        db.add(PublishPreference(agent_id=current_agent.id, platforms_json=platforms))
    else:
        # 必须赋新 dict：原地改 mutable JSON 列不会被 SQLAlchemy 感知
        pref.platforms_json = platforms
    await db.commit()
    return PublishPreferenceResponse(platforms=platforms)


@router.post("/one-click", response_model=PublishOneClickResponse)
async def one_click_publish(
    payload: PublishOneClickRequest,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> PublishOneClickResponse:
    # 一键自动化发布：平台集合 = 开关开的平台；auto+已绑 → 建记录投递；
    # auto+未绑 → skipped 跳过不报错；没开自动发布的平台 → waiting_manual 手动交接单。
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

    prefs = await _load_preference_map(db, current_agent.id)
    enabled = [p for p in PUBLISH_PLATFORM_CODES if prefs[p]]
    entries, skipped = await _build_records(
        db,
        video=video,
        agent_id=current_agent.id,
        platforms=enabled,
        title=payload.title,
        hashtags=_join_hashtags(payload.hashtags),
        scheduled_at=scheduled_at,
        account_ids=None,
        on_unbound="skip",
    )
    await db.commit()
    for record, created, is_browser in entries:
        await db.refresh(record)
        # 只投递本次新建的记录：复用的 pending/published 一律不重投，连点天然防双发
        if created and record.status not in ("waiting_manual", "waiting_login", "published"):
            if not (scheduled_at and settings.task_mode == "celery"):
                dispatch_publish(record.id, scheduled_at, browser=is_browser)
    return PublishOneClickResponse(
        items=[record for record, _c, _b in entries],
        skipped=[PublishSkipItem(**item) for item in skipped],
    )


@router.get("/metrics-summary", response_model=PublishMetricsSummaryResponse)
async def metrics_summary(
    current_agent: CurrentAgent,
    db: DatabaseSession,
    days: int = Query(default=30, ge=1, le=90),
) -> PublishMetricsSummaryResponse:
    # 口径与采集器（collect.py FRESH_DAYS=30）对齐：只统计近 N 天已发布/审核中的作品，
    # 30 天以上的旧作品不再回采，计入会停在过期数值误导用户
    since = datetime.now(timezone.utc) - timedelta(days=days)
    records = list(
        await db.scalars(
            select(PublishRecord)
            .where(
                PublishRecord.agent_id == current_agent.id,
                PublishRecord.status.in_(("published", "pending_review")),
                PublishRecord.created_at >= since,
            )
            .order_by(PublishRecord.created_at.desc())
        )
    )
    accounts = list(
        await db.scalars(
            select(SocialAccount)
            .where(
                SocialAccount.agent_id == current_agent.id,
                SocialAccount.status == "active",
            )
            .order_by(SocialAccount.created_at.desc())
        )
    )
    platforms: dict[str, PublishMetricsPlatform] = {
        p: PublishMetricsPlatform() for p in PUBLISH_PLATFORM_CODES
    }
    account_rows: dict[int, PublishMetricsAccount] = {}
    # 私信统计按平台聚合：同 kind 求和，取最新 collected_at；kind 冲突取采集时间最新的
    dm_by_platform: dict[str, dict[str, dict]] = {}
    for account in accounts:
        meta = account.metadata_json or {}
        if account.platform in platforms:
            row = PublishMetricsAccount(
                account_id=account.id,
                platform_nickname=account.platform_nickname or account.platform_uid,
                login_status=account.login_status,
                last_collect_at=meta.get("last_collect_at"),
                next_collect_at=meta.get("next_collect_at"),
                last_collect_error=meta.get("last_collect_error"),
            )
            account_rows[account.id] = row
            platforms[account.platform].accounts.append(row)
            dm = meta.get("dm_stats")
            if isinstance(dm, dict) and dm.get("kind"):
                kind = str(dm["kind"])
                bucket = dm_by_platform.setdefault(account.platform, {})
                ts = str(dm.get("collected_at") or "")
                agg = bucket.get(kind)
                if agg is None:
                    bucket[kind] = {
                        "kind": kind,
                        "value": int(dm.get("value") or 0),
                        "collected_at": ts or None,
                    }
                else:
                    # 同 kind 无条件求和；采集时间取各账号最新（与账号处理顺序无关）
                    agg["value"] += int(dm.get("value") or 0)
                    if ts > str(agg.get("collected_at") or ""):
                        agg["collected_at"] = ts
    for platform, kinds in dm_by_platform.items():
        latest = max(kinds.values(), key=lambda d: str(d.get("collected_at") or ""))
        platforms[platform].dm = PublishMetricsDm(
            kind=str(latest.get("kind")),
            value=int(latest.get("value") or 0),
            collected_at=latest.get("collected_at"),
        )
    for record in records:
        bucket = platforms.get(record.platform)
        if bucket is None:
            continue
        metrics = record.metrics_json or {}
        values = {
            key: int(metrics.get(key) or 0) for key in ("views", "likes", "comments", "shares")
        }
        bucket.works += 1
        for key, value in values.items():
            setattr(bucket, key, getattr(bucket, key) + value)
        synced_at = metrics.get("last_synced_at")
        if isinstance(synced_at, str) and synced_at > (bucket.last_synced_at or ""):
            bucket.last_synced_at = synced_at
        account_row = account_rows.get(record.social_account_id or 0)
        if account_row is not None:
            account_row.works += 1
            for key, value in values.items():
                setattr(account_row, key, getattr(account_row, key) + value)
        bucket.items.append(
            PublishMetricsItem(
                record_id=record.id,
                title=record.title,
                status=record.status,
                published_at=record.published_at,
                last_synced_at=synced_at if isinstance(synced_at, str) else None,
                **values,
            )
        )
    return PublishMetricsSummaryResponse(days=days, platforms=platforms)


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
    if record.status not in ("failed", "waiting_login"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="只有失败或待扫码的记录可以重试",
        )
    if record.status == "waiting_login":
        # 待扫码：确保有活跃登录会话（用户扫完由 login_flow 回调自动续投），不计入失败重试次数
        account = (
            await db.get(SocialAccount, record.social_account_id)
            if record.social_account_id
            else None
        )
        if account is not None and account.auth_mode == "browser":
            from app.services.browser import login_flow

            await login_flow.start_login_session(db, account, kind="login")
        return record
    if record.retry_count >= 3:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="已达到最大重试次数")
    record.status = "pending"
    record.error_msg = None
    account = (
        await db.get(SocialAccount, record.social_account_id)
        if record.social_account_id
        else None
    )
    await db.commit()
    dispatch_publish(record.id, browser=bool(account and account.auth_mode == "browser"))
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
