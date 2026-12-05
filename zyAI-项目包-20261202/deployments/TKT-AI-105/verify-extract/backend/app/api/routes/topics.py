from __future__ import annotations

import json
from datetime import datetime, timezone

import httpx
from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select

from app.database import SessionLocal
from app.dependencies import CurrentAgent, DatabaseSession
from app.models import Agent, Conversation, Script, Topic, UsageLog
from app.schemas import (
    ChatRequest,
    ConversationResponse,
    TopicCreateRequest,
    TopicListResponse,
    TopicResponse,
    TopicUpdateRequest,
)
from app.services.knowledge import (
    retrieve_knowledge,
    selectable_knowledge_base_ids,
    validate_owned_knowledge_bases,
)
from app.services.llm import LLMNotConfigured, get_llm_provider


router = APIRouter(prefix="/topics", tags=["topics"])


async def _get_owned_topic(db: DatabaseSession, topic_id: int, agent_id: int) -> Topic:
    topic = await db.scalar(
        select(Topic).where(Topic.id == topic_id, Topic.agent_id == agent_id)
    )
    if topic is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="选题不存在")
    return topic


def _sse(event: dict) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


@router.post("", response_model=TopicResponse, status_code=status.HTTP_201_CREATED)
async def create_topic(
    payload: TopicCreateRequest,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> Topic:
    if current_agent.used_quota >= current_agent.monthly_quota:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="本月生成额度已用完",
        )
    owned_bases = await validate_owned_knowledge_bases(
        db,
        agent_id=current_agent.id,
        knowledge_base_ids=payload.knowledge_base_ids,
    )
    if len(owned_bases) != len(payload.knowledge_base_ids):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="所选知识库不存在或不属于当前账号",
        )
    selectable_ids = await selectable_knowledge_base_ids(
        db,
        agent_id=current_agent.id,
        knowledge_base_ids=payload.knowledge_base_ids,
    )
    if selectable_ids != set(payload.knowledge_base_ids):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="所选知识库尚无可用资料，请添加或等待资料处理完成",
        )
    knowledge = await retrieve_knowledge(
        db,
        agent_id=current_agent.id,
        knowledge_base_ids=payload.knowledge_base_ids,
        query=payload.raw_input,
    )
    provider = get_llm_provider()
    try:
        candidates = await provider.suggest_topics(payload.raw_input, knowledge.context)
    except (LLMNotConfigured, httpx.HTTPError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"选题服务暂不可用：{exc}",
        ) from exc

    title = candidates[0]["title"] if candidates else payload.raw_input[:200]
    topic = Topic(
        agent_id=current_agent.id,
        title=title,
        source=payload.source,
        raw_input=payload.raw_input.strip(),
        status="completed",
        candidates_json=candidates,
        knowledge_base_ids_json=payload.knowledge_base_ids,
        knowledge_usage_json=knowledge.usage,
    )
    db.add(topic)
    db.add(
        UsageLog(
            agent_id=current_agent.id,
            type="llm",
            detail={
                "action": "topic_suggestions",
                "provider_mode": provider.mode,
                "knowledge_base_ids": payload.knowledge_base_ids,
                "knowledge_fragment_count": knowledge.usage["used_fragment_count"],
            },
        )
    )
    current_agent.used_quota += 1
    await db.commit()
    await db.refresh(topic)
    return topic


@router.get("", response_model=TopicListResponse)
async def list_topics(
    current_agent: CurrentAgent,
    db: DatabaseSession,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> TopicListResponse:
    where_clause = Topic.agent_id == current_agent.id
    total = await db.scalar(select(func.count(Topic.id)).where(where_clause)) or 0
    topics = (
        await db.scalars(
            select(Topic)
            .where(where_clause)
            .order_by(Topic.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()
    return TopicListResponse(items=list(topics), total=total, page=page, page_size=page_size)


@router.get("/{topic_id}", response_model=TopicResponse)
async def get_topic(
    topic_id: int,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> Topic:
    return await _get_owned_topic(db, topic_id, current_agent.id)


@router.patch("/{topic_id}", response_model=TopicResponse)
async def update_topic(
    topic_id: int,
    payload: TopicUpdateRequest,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> Topic:
    topic = await _get_owned_topic(db, topic_id, current_agent.id)
    topic.title = payload.title.strip()
    await db.commit()
    await db.refresh(topic)
    return topic


@router.get("/{topic_id}/conversations", response_model=list[ConversationResponse])
async def list_conversations(
    topic_id: int,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> list[Conversation]:
    await _get_owned_topic(db, topic_id, current_agent.id)
    conversations = (
        await db.scalars(
            select(Conversation)
            .where(
                Conversation.topic_id == topic_id,
                Conversation.agent_id == current_agent.id,
            )
            .order_by(Conversation.updated_at.desc())
        )
    ).all()
    return list(conversations)


@router.post("/{topic_id}/chat")
async def chat(
    topic_id: int,
    payload: ChatRequest,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> StreamingResponse:
    if current_agent.used_quota >= current_agent.monthly_quota:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="本月生成额度已用完",
        )
    topic = await _get_owned_topic(db, topic_id, current_agent.id)
    knowledge = await retrieve_knowledge(
        db,
        agent_id=current_agent.id,
        knowledge_base_ids=list(topic.knowledge_base_ids_json or []),
        query=f"{topic.title}\n{payload.message}",
    )
    topic.knowledge_usage_json = knowledge.usage

    conversation: Conversation | None = None
    if payload.conversation_id is not None:
        conversation = await db.scalar(
            select(Conversation).where(
                Conversation.id == payload.conversation_id,
                Conversation.topic_id == topic.id,
                Conversation.agent_id == current_agent.id,
            )
        )
        if conversation is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="对话不存在或不属于当前选题",
            )
    else:
        conversation = Conversation(
            topic_id=topic.id,
            agent_id=current_agent.id,
            messages_json=[],
        )
        db.add(conversation)
        await db.flush()
    await db.commit()
    await db.refresh(conversation)

    history = list(conversation.messages_json or [])[-20:]
    conversation_id = conversation.id
    provider = get_llm_provider()
    wants_plan = any(keyword in payload.message for keyword in ("方案", "脚本", "分镜"))

    async def event_stream():
        assistant_text = ""
        try:
            yield _sse(
                {
                    "type": "meta",
                    "conversation_id": conversation_id,
                    "provider_mode": provider.mode,
                    "knowledge_usage": knowledge.usage,
                }
            )

            generated_plan = None
            if wants_plan:
                yield _sse({"type": "chunk", "content": "正在校验方案结构…"})
                generated_plan = await provider.generate_plan(
                    topic.title,
                    payload.message,
                    history,
                    knowledge.context,
                )
                assistant_text = generated_plan.model_dump_json()
            else:
                async for chunk in provider.stream_chat(
                    topic.title,
                    payload.message,
                    history,
                    knowledge.context,
                ):
                    assistant_text += chunk
                    yield _sse({"type": "chunk", "content": chunk})

            async with SessionLocal() as write_db:
                stored_conversation = await write_db.get(Conversation, conversation_id)
                if stored_conversation is None or stored_conversation.agent_id != current_agent.id:
                    yield _sse({"type": "error", "message": "对话保存失败"})
                    return

                messages = list(stored_conversation.messages_json or [])[-18:]
                messages.extend(
                    [
                        {
                            "role": "user",
                            "content": payload.message,
                            "created_at": datetime.now(timezone.utc).isoformat(),
                        },
                        {
                            "role": "assistant",
                            "content": assistant_text,
                            "created_at": datetime.now(timezone.utc).isoformat(),
                            "provider_mode": provider.mode,
                            "generation_id": knowledge.usage["generation_id"],
                            "knowledge_usage": knowledge.usage,
                        },
                    ]
                )
                stored_conversation.messages_json = messages[-20:]
                stored_conversation.updated_at = datetime.now(timezone.utc)
                write_db.add(
                    UsageLog(
                        agent_id=current_agent.id,
                        type="llm",
                        detail={
                            "action": "generate_plan" if generated_plan else "chat",
                            "provider_mode": provider.mode,
                            "knowledge_base_ids": list(topic.knowledge_base_ids_json or []),
                            "knowledge_fragment_count": knowledge.usage[
                                "used_fragment_count"
                            ],
                        },
                    )
                )
                billing_agent = await write_db.get(Agent, current_agent.id)
                if billing_agent is not None:
                    billing_agent.used_quota += 1

                if generated_plan is not None:
                    current_version = (
                        await write_db.scalar(
                            select(func.max(Script.version)).where(
                                Script.conversation_id == conversation_id
                            )
                        )
                        or 0
                    )
                    script = Script(
                        topic_id=topic.id,
                        conversation_id=conversation_id,
                        agent_id=current_agent.id,
                        title=generated_plan.title,
                        content_json=generated_plan.model_dump(),
                        total_duration=generated_plan.total_duration,
                        version=current_version + 1,
                    )
                    write_db.add(script)
                    await write_db.flush()
                    stored_conversation.current_script_id = script.id
                    await write_db.commit()
                    yield _sse(
                        {
                            "type": "script",
                            "script_id": script.id,
                            "content": generated_plan.model_dump(),
                        }
                    )
                else:
                    await write_db.commit()

            yield _sse({"type": "done"})
        except Exception as exc:
            yield _sse({"type": "error", "message": f"生成失败：{exc}"})

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
