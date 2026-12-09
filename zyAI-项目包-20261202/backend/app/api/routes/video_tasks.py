from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, select

from app.dependencies import CurrentAgent, DatabaseSession
from app.models import Script, VideoTask
from app.schemas import (
    MessageResponse,
    VideoQuoteRequest,
    VideoQuoteResponse,
    VideoTaskCreateRequest,
    VideoTaskListResponse,
    VideoTaskResponse,
)
from app.services.capabilities import get_capabilities
from app.services.video_quotes import create_video_quote, verify_video_quote
from app.tasks.dispatch import dispatch_video


router = APIRouter(prefix="/video-tasks", tags=["video"])


async def _owned_task(db: DatabaseSession, task_id: int, agent_id: int) -> VideoTask:
    task = await db.scalar(
        select(VideoTask).where(VideoTask.id == task_id, VideoTask.agent_id == agent_id)
    )
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="视频任务不存在")
    return task


@router.post("/quote", response_model=VideoQuoteResponse)
async def quote_video_task(
    payload: VideoQuoteRequest,
    current_agent: CurrentAgent,
) -> dict:
    providers = get_capabilities()["video"].get("providers", [])
    provider = next(
        (item for item in providers if item["id"] == payload.video_provider),
        None,
    )
    if provider is None or not provider["configured"]:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="所选模型尚未完成服务端配置",
        )
    if payload.video_provider == "volc_avatar":
        # 数字人时长按文案口播实际秒数计价（3~300 秒），不受固定档位限制
        if not 3 <= payload.duration <= 300:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="数字人报价时长需在 3~300 秒之间",
            )
    elif payload.duration not in provider.get("durations", []):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"所选模型不支持 {payload.duration} 秒时长",
        )
    if payload.aspect_ratio not in provider.get("aspect_ratios", []):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"所选模型不支持 {payload.aspect_ratio} 画幅",
        )
    return create_video_quote(
        agent_id=current_agent.id,
        provider=payload.video_provider,
        model=provider["model"],
        aspect_ratio=payload.aspect_ratio,
        duration=payload.duration,
    )


@router.post("", response_model=VideoTaskResponse, status_code=status.HTTP_201_CREATED)
async def create_video_task(
    payload: VideoTaskCreateRequest,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> VideoTask:
    capabilities = get_capabilities()["video"]
    providers = capabilities.get("providers", [])
    provider_capability = next(
        (item for item in providers if item["id"] == payload.video_provider),
        None,
    )
    provider_configured = (
        bool(provider_capability["configured"])
        if provider_capability is not None
        else payload.video_provider == "classic" and bool(capabilities["configured"])
    )
    quote: dict = {}
    if not provider_configured:
        missing = (
            "、".join(provider_capability.get("missing", []))
            if provider_capability is not None
            else "供应商密钥"
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"所选视频模型尚未配置完整：{missing}",
        )
    script = await db.scalar(
        select(Script).where(
            Script.id == payload.script_id,
            Script.agent_id == current_agent.id,
        )
    )
    if script is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="方案不存在")
    if script.status != "confirmed":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="请先确认方案")
    duration = payload.duration
    if payload.video_provider == "classic":
        if payload.aspect_ratio != "9:16":
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="经典智能合成当前仅支持 9:16 竖版",
            )
        duration = None
    else:
        if payload.video_provider == "volc_avatar":
            # 数字人口播时长由文案实际秒数决定，不选固定档
            duration = script.total_duration
        else:
            supported_durations = (
                provider_capability.get("durations", []) if provider_capability else []
            )
            duration = duration or (supported_durations[0] if supported_durations else 5)
            if duration not in supported_durations:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f"所选模型不支持 {duration} 秒时长",
                )
        if payload.aspect_ratio not in provider_capability.get("aspect_ratios", []):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"所选模型不支持 {payload.aspect_ratio} 画幅",
            )
        if not payload.paid_confirmed:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="本次 AI 视频生成会产生平台费用，请先确认付费生成",
            )
        if not payload.quote_token:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="付费报价缺失，请返回模型页重新获取",
            )
        try:
            quote = verify_video_quote(
                payload.quote_token,
                agent_id=current_agent.id,
                provider=payload.video_provider,
                model=provider_capability["model"],
                aspect_ratio=payload.aspect_ratio,
                duration=duration,
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=str(exc),
            ) from exc
    active = await db.scalar(
        select(VideoTask.id).where(
            VideoTask.script_id == script.id,
            VideoTask.agent_id == current_agent.id,
            VideoTask.status.in_(("pending", "processing")),
        )
    )
    if active:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="该方案已有生成任务")

    task = VideoTask(
        script_id=script.id,
        agent_id=current_agent.id,
        settings_json={
            "voice_type": payload.voice_type,
            "video_provider": payload.video_provider,
            "provider_model": (
                provider_capability.get("model") if provider_capability else "classic"
            ),
            "aspect_ratio": payload.aspect_ratio,
            "duration": duration,
            "paid_confirmed": payload.paid_confirmed,
            "quote_id": quote.get("jti") if payload.video_provider != "classic" else None,
            "quoted_amount_minor": (
                quote.get("amount_minor") if payload.video_provider != "classic" else 0
            ),
            "quote_currency": (
                quote.get("currency") if payload.video_provider != "classic" else "CNY"
            ),
            "provider_state": "prepared",
        },
    )
    db.add(task)
    script.status = "generating_video"
    await db.commit()
    await db.refresh(task)
    task.celery_task_id = dispatch_video(task.id)
    await db.commit()
    await db.refresh(task)
    return task


@router.get("", response_model=VideoTaskListResponse)
async def list_video_tasks(
    current_agent: CurrentAgent,
    db: DatabaseSession,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> VideoTaskListResponse:
    clause = VideoTask.agent_id == current_agent.id
    total = await db.scalar(select(func.count(VideoTask.id)).where(clause)) or 0
    items = (
        await db.scalars(
            select(VideoTask)
            .where(clause)
            .order_by(VideoTask.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()
    return VideoTaskListResponse(items=list(items), total=total, page=page, page_size=page_size)


@router.get("/{task_id}", response_model=VideoTaskResponse)
async def get_video_task(
    task_id: int,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> VideoTask:
    return await _owned_task(db, task_id, current_agent.id)


@router.get("/{task_id}/progress", response_model=VideoTaskResponse)
async def get_video_progress(
    task_id: int,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> VideoTask:
    return await _owned_task(db, task_id, current_agent.id)


@router.post("/{task_id}/retry", response_model=VideoTaskResponse)
async def retry_video_task(
    task_id: int,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> VideoTask:
    task = await _owned_task(db, task_id, current_agent.id)
    if task.status != "failed":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="只有失败任务可以重试")
    if task.retry_count >= 3:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="任务已达到最大重试次数")
    if task.settings_json.get("provider_state") == "create_outcome_unknown":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="供应商是否已计费尚不明确，为避免重复扣费已禁止自动重试，请联系管理员核对账单",
        )
    task.status = "pending"
    task.progress = 0
    task.error_msg = None
    await db.commit()
    task.celery_task_id = dispatch_video(task.id)
    await db.commit()
    await db.refresh(task)
    return task


@router.delete("/{task_id}", response_model=MessageResponse)
async def delete_video_task(
    task_id: int,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> MessageResponse:
    task = await _owned_task(db, task_id, current_agent.id)
    if task.status in {"pending", "processing"}:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="进行中的任务不能删除")
    await db.delete(task)
    await db.commit()
    return MessageResponse(message="视频任务已删除")
