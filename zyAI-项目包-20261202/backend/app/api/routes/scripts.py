from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, select

from app.dependencies import CurrentAgent, DatabaseSession
from app.models import Conversation, Script, Topic
from app.schemas import (
    ScriptListResponse,
    ScriptResponse,
    ScriptSaveRequest,
    ScriptUpdateRequest,
)
from app.services.avatar_auto import maybe_auto_avatar


router = APIRouter(prefix="/scripts", tags=["scripts"])


async def _get_owned_script(db: DatabaseSession, script_id: int, agent_id: int) -> Script:
    script = await db.scalar(
        select(Script).where(Script.id == script_id, Script.agent_id == agent_id)
    )
    if script is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="文案不存在")
    return script


@router.post("", response_model=ScriptResponse, status_code=status.HTTP_201_CREATED)
async def save_script(
    payload: ScriptSaveRequest,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> Script:
    topic = await db.scalar(
        select(Topic).where(
            Topic.id == payload.topic_id,
            Topic.agent_id == current_agent.id,
        )
    )
    conversation = await db.scalar(
        select(Conversation).where(
            Conversation.id == payload.conversation_id,
            Conversation.topic_id == payload.topic_id,
            Conversation.agent_id == current_agent.id,
        )
    )
    if topic is None or conversation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="选题或对话不存在",
        )

    version = (
        await db.scalar(
            select(func.max(Script.version)).where(
                Script.conversation_id == payload.conversation_id
            )
        )
        or 0
    ) + 1
    script = Script(
        topic_id=payload.topic_id,
        conversation_id=payload.conversation_id,
        agent_id=current_agent.id,
        title=payload.content.title,
        content_json=payload.content.model_dump(),
        total_duration=payload.content.total_duration,
        version=version,
        status=payload.status,
    )
    db.add(script)
    await db.flush()
    conversation.current_script_id = script.id
    await db.commit()
    await db.refresh(script)
    if payload.status == "confirmed":
        # 数字人自动合成（开关/配置/幂等均在服务层判断，失败不影响文案保存）
        await maybe_auto_avatar(db, script, trigger="script_created_confirmed")
    return script


@router.get("", response_model=ScriptListResponse)
async def list_scripts(
    current_agent: CurrentAgent,
    db: DatabaseSession,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> ScriptListResponse:
    where_clause = Script.agent_id == current_agent.id
    total = await db.scalar(select(func.count(Script.id)).where(where_clause)) or 0
    scripts = (
        await db.scalars(
            select(Script)
            .where(where_clause)
            .order_by(Script.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()
    return ScriptListResponse(items=list(scripts), total=total, page=page, page_size=page_size)


@router.get("/{script_id}", response_model=ScriptResponse)
async def get_script(
    script_id: int,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> Script:
    return await _get_owned_script(db, script_id, current_agent.id)


@router.put("/{script_id}", response_model=ScriptResponse)
async def update_script(
    script_id: int,
    payload: ScriptUpdateRequest,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> Script:
    script = await _get_owned_script(db, script_id, current_agent.id)
    was_confirmed = script.status == "confirmed"
    script.title = payload.content.title
    script.content_json = payload.content.model_dump()
    script.total_duration = payload.content.total_duration
    script.status = payload.status
    await db.commit()
    await db.refresh(script)
    if payload.status == "confirmed" and not was_confirmed:
        await maybe_auto_avatar(db, script, trigger="script_confirmed")
    return script
