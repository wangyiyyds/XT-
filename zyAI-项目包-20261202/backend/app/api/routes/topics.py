from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timezone

import httpx
from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select

from app.database import SessionLocal
from app.dependencies import CurrentAgent, DatabaseSession, PersonaReadyAgent
from app.models import Agent, Conversation, Script, Topic, TopicPerformance, UsageLog
from app.schemas import (
    ChatRequest,
    ConversationResponse,
    ScriptResponse,
    TopicCreateRequest,
    TopicListResponse,
    TopicPerformanceResponse,
    TopicPerformanceUpdateRequest,
    TopicResponse,
    TopicUpdateRequest,
)
from app.services.knowledge import (
    retrieve_compliance_context,
    retrieve_knowledge,
    selectable_knowledge_base_ids,
    validate_owned_knowledge_bases,
)
from app.services.generation_model_settings import get_generation_model
from app.services.llm import LLMNotConfigured, get_llm_provider
from app.services.system_parameters import get_performance_formula, get_system_prompt
from app.services.topic_performance import (
    calculate_score_x10,
    performance_is_qualified,
    published_copy_from_message,
    remove_high_frequency_document,
    sync_high_frequency_document,
)


router = APIRouter(prefix="/topics", tags=["topics"])
logger = logging.getLogger(__name__)


def _role_aware_context(agent, knowledge_context: str) -> str:
    role = (
        "[当前创作角色｜必须贯穿本次输出]\n"
        f"角色名称：{agent.role_title}\n"
        f"角色说明：{agent.role_description}\n"
        "输出必须符合该角色的专业背景、观察视角、措辞习惯和受众价值；"
        "不得声称角色说明之外未经证实的个人经历。"
    )
    return f"{role}\n\n[可引用知识]\n{knowledge_context}" if knowledge_context else role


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
    current_agent: PersonaReadyAgent,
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
    retrieval_started = time.perf_counter()
    knowledge = await retrieve_knowledge(
        db,
        agent_id=current_agent.id,
        knowledge_base_ids=payload.knowledge_base_ids,
        query=payload.raw_input,
    )
    retrieval_ms = (time.perf_counter() - retrieval_started) * 1000
    selected_provider, selected_model, selected_api_key = await get_generation_model(db)
    system_prompt = await get_system_prompt(db)
    provider = get_llm_provider(
        selected_model,
        selected_provider,
        selected_api_key,
        system_prompt,
    )
    model_started = time.perf_counter()
    try:
        candidates = await provider.suggest_topics(
            payload.raw_input, _role_aware_context(current_agent, knowledge.context)
        )
    except (LLMNotConfigured, httpx.HTTPError, ValueError) as exc:
        model_ms = (time.perf_counter() - model_started) * 1000
        logger.warning(
            "topic_generation_failed agent_id=%s retrieval_ms=%.0f model_ms=%.0f error=%s",
            current_agent.id,
            retrieval_ms,
            model_ms,
            exc,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"选题服务暂不可用：{exc}",
        ) from exc
    model_ms = (time.perf_counter() - model_started) * 1000
    logger.info(
        "topic_generation agent_id=%s retrieval_ms=%.0f model_ms=%.0f candidate_count=%d",
        current_agent.id,
        retrieval_ms,
        model_ms,
        len(candidates),
    )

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
                "retrieval_ms": round(retrieval_ms),
                "model_ms": round(model_ms),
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


@router.put("/{topic_id}/performance", response_model=TopicPerformanceResponse)
async def update_topic_performance(
    topic_id: int,
    payload: TopicPerformanceUpdateRequest,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> TopicPerformance:
    topic = await _get_owned_topic(db, topic_id, current_agent.id)
    conversation = await db.scalar(
        select(Conversation).where(
            Conversation.id == payload.conversation_id,
            Conversation.topic_id == topic.id,
            Conversation.agent_id == current_agent.id,
        )
    )
    if conversation is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="所选文案不存在")

    messages = list(conversation.messages_json or [])
    if payload.message_index >= len(messages):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="所选文案版本无效")
    message = messages[payload.message_index]
    if not isinstance(message, dict) or message.get("role") != "assistant":
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="只能选择 AI 生成的文案")
    copy_snapshot = published_copy_from_message(message)
    if len(copy_snapshot) < 2:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="所选文案内容为空")

    performance = await db.scalar(
        select(TopicPerformance).where(
            TopicPerformance.topic_id == topic.id,
            TopicPerformance.agent_id == current_agent.id,
        )
    )
    if performance is None:
        performance = TopicPerformance(
            topic_id=topic.id,
            agent_id=current_agent.id,
            conversation_id=conversation.id,
            message_index=payload.message_index,
            copy_snapshot=copy_snapshot,
        )
        db.add(performance)

    performance.conversation_id = conversation.id
    performance.message_index = payload.message_index
    performance.copy_snapshot = copy_snapshot
    performance.view_count = payload.view_count
    performance.share_count = payload.share_count
    performance.like_count = payload.like_count
    performance.comment_count = payload.comment_count
    performance.private_message_count = payload.private_message_count
    formula = await get_performance_formula(db)
    performance.score_x10 = calculate_score_x10(
        view_count=payload.view_count,
        share_count=payload.share_count,
        like_count=payload.like_count,
        comment_count=payload.comment_count,
        private_message_count=payload.private_message_count,
        weights=formula["weights"],
    )
    performance.qualified = performance_is_qualified(
        view_count=payload.view_count,
        share_count=payload.share_count,
        like_count=payload.like_count,
        comment_count=payload.comment_count,
        private_message_count=payload.private_message_count,
        thresholds=formula["thresholds"],
        score_x10=performance.score_x10,
        total_score_threshold=formula["total_score_threshold"],
    )
    if performance.qualified and formula["auto_import_enabled"]:
        await sync_high_frequency_document(
            db,
            current_agent=current_agent,
            topic=topic,
            performance=performance,
        )
    else:
        await remove_high_frequency_document(
            db,
            performance=performance,
            knowledge_status="not_qualified" if not performance.qualified else "disabled",
        )

    await db.commit()
    await db.refresh(performance)
    return performance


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


@router.get("/{topic_id}/latest-script", response_model=ScriptResponse)
async def get_latest_topic_script(
    topic_id: int,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> Script:
    await _get_owned_topic(db, topic_id, current_agent.id)
    script = await db.scalar(
        select(Script)
        .where(
            Script.topic_id == topic_id,
            Script.agent_id == current_agent.id,
        )
        .order_by(Script.created_at.desc(), Script.id.desc())
        .limit(1)
    )
    if script is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="该选题还没有已保存的文案",
        )
    return script


@router.post("/{topic_id}/chat")
async def chat(
    topic_id: int,
    payload: ChatRequest,
    current_agent: PersonaReadyAgent,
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
    compliance = await retrieve_compliance_context(db)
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
    selected_provider, selected_model, selected_api_key = await get_generation_model(db)
    system_prompt = await get_system_prompt(db)
    provider = get_llm_provider(
        selected_model,
        selected_provider,
        selected_api_key,
        system_prompt,
    )
    wants_plan = payload.generation_type == "script" or (
        payload.generation_type is None
        and any(keyword in payload.message for keyword in ("方案", "脚本", "分镜"))
    )

    async def event_stream():
        assistant_text = ""
        try:
            yield _sse(
                {
                    "type": "meta",
                    "conversation_id": conversation_id,
                    "provider_mode": provider.mode,
                    "knowledge_usage": knowledge.usage,
                    "compliance": {
                        "applied": bool(compliance.context),
                        "knowledge_base_count": compliance.knowledge_base_count,
                        "document_count": compliance.document_count,
                    },
                }
            )

            generated_plan = None
            if wants_plan:
                yield _sse({"type": "chunk", "content": "正在整理文案结构…"})
                generated_plan = await provider.generate_plan(
                    topic.title,
                    payload.message,
                    history,
                    _role_aware_context(current_agent, knowledge.context),
                    compliance.context,
                )
                assistant_text = generated_plan.model_dump_json()
            else:
                async for chunk in provider.stream_chat(
                    topic.title,
                    payload.message,
                    history,
                    _role_aware_context(current_agent, knowledge.context),
                    compliance.context,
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
                            "generation_type": "script" if generated_plan else "chat",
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
        except Exception:
            logger.exception(
                "Topic generation failed for topic_id=%s conversation_id=%s",
                topic.id,
                conversation_id,
            )
            yield _sse(
                {
                    "type": "error",
                    "code": "script_generation_failed" if wants_plan else "chat_generation_failed",
                    "message": (
                        "本次文案结构生成失败，系统未保存，请重新生成。"
                        if wants_plan
                        else "本次内容生成失败，请稍后重试。"
                    ),
                }
            )

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
