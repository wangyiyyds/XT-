from __future__ import annotations

import json
import logging
import time
from datetime import date as date_type
from datetime import datetime, timedelta, timezone

import httpx
from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select

from app.database import SessionLocal
from app.dependencies import CurrentAgent, DatabaseSession, PersonaReadyAgent
from app.models import (
    PUBLISH_PLATFORM_CODES,
    Agent,
    Conversation,
    PublishRecord,
    Script,
    SocialAccount,
    Topic,
    TopicPerformance,
    UsageLog,
    VideoTask,
)
from app.schemas import (
    ChatRequest,
    ConversationResponse,
    DailyTopicsResponse,
    LexiangSyncTriggerResponse,
    ScriptResponse,
    TopicCreateRequest,
    TopicListResponse,
    TopicMetricsRefreshAccount,
    TopicMetricsRefreshResponse,
    TopicPerformanceResponse,
    TopicPerformanceUpdateRequest,
    TopicPlatformMetricItem,
    TopicPlatformMetricRow,
    TopicPlatformMetricsResponse,
    TopicResponse,
    TopicUpdateRequest,
)
from app.config import settings
from app.services.avatar_chat import handle_avatar_confirm, is_feature_live, match_confirm_intent
from app.services.daily_topics import ensure_daily_topics_block, spec_for_video_type
from app.services.browser.collect import account_gate_state
from app.tasks.dispatch import dispatch_collect_accounts, dispatch_daily_topic_generation
from app.services.knowledge import (
    retrieve_compliance_context,
    retrieve_knowledge,
    selectable_knowledge_base_ids,
    validate_owned_knowledge_bases,
)
from app.services.generation_model_settings import get_generation_model
from app.services.llm import LLMNotConfigured, get_llm_provider
from app.services.system_parameters import get_performance_formula, get_system_prompt
from app.services.video_materials import resolve_material_kb_ids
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
    topic_ids = [t.id for t in topics]
    in_use_ids: set[int] = set()
    if topic_ids:
        conv_ids = await db.scalars(
            select(Conversation.topic_id).where(
                Conversation.agent_id == current_agent.id,
                Conversation.topic_id.in_(topic_ids),
            )
        )
        script_ids = await db.scalars(
            select(Script.topic_id).where(
                Script.agent_id == current_agent.id,
                Script.topic_id.in_(topic_ids),
            )
        )
        in_use_ids = set(conv_ids) | {s for s in script_ids if s is not None}
    items = []
    for topic in topics:
        item = TopicResponse.model_validate(topic)
        item.in_use = topic.id in in_use_ids
        items.append(item)
    return TopicListResponse(items=items, total=total, page=page, page_size=page_size)


@router.get("/daily", response_model=DailyTopicsResponse)
async def get_daily_topics(
    current_agent: CurrentAgent,
    db: DatabaseSession,
    date_param: str | None = Query(default=None, alias="date"),
) -> DailyTopicsResponse:
    target = None
    if date_param is not None:
        try:
            target = date_type.fromisoformat(date_param)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="date 参数格式无效，应为 YYYY-MM-DD",
            ) from None
    block = await ensure_daily_topics_block(
        db,
        agent_id=current_agent.id,
        task_date=target,
    )
    return DailyTopicsResponse(**block)


@router.post("/daily/generate", response_model=LexiangSyncTriggerResponse)
async def regenerate_daily_topics(
    current_agent: PersonaReadyAgent,
) -> LexiangSyncTriggerResponse:
    task_ref = dispatch_daily_topic_generation(current_agent.id, force=True)
    return LexiangSyncTriggerResponse(
        task_ref=task_ref,
        message="今日推荐选题生成已触发，请稍后刷新查看",
    )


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


TOPIC_METRICS_WINDOW_DAYS = 30


async def _topic_publish_records(db, topic_id: int, agent_id: int) -> list[PublishRecord]:
    # 话题→脚本→视频→发布记录 反查；口径与浏览器回采窗口一致（只采/只显近30天）
    return list(
        await db.scalars(
            select(PublishRecord)
            .join(VideoTask, PublishRecord.video_task_id == VideoTask.id)
            .join(Script, VideoTask.script_id == Script.id)
            .where(
                Script.topic_id == topic_id,
                PublishRecord.agent_id == agent_id,
                PublishRecord.status.in_(("published", "pending_review")),
                PublishRecord.created_at
                >= datetime.now(timezone.utc) - timedelta(days=TOPIC_METRICS_WINDOW_DAYS),
            )
            .order_by(PublishRecord.created_at.desc())
        )
    )


@router.get("/{topic_id}/performance/platform-metrics", response_model=TopicPlatformMetricsResponse)
async def topic_platform_metrics(
    topic_id: int,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> TopicPlatformMetricsResponse:
    topic = await _get_owned_topic(db, topic_id, current_agent.id)
    records = await _topic_publish_records(db, topic.id, current_agent.id)
    buckets: dict[str, TopicPlatformMetricRow] = {}
    for record in records:
        bucket = buckets.get(record.platform)
        if bucket is None:
            bucket = TopicPlatformMetricRow(platform=record.platform)
            buckets[record.platform] = bucket
        metrics = record.metrics_json or {}
        values = {
            key: int(metrics.get(key) or 0) for key in ("views", "likes", "comments", "shares")
        }
        bucket.works += 1
        for key, value in values.items():
            setattr(bucket, key, getattr(bucket, key) + value)
        synced_at = metrics.get("last_synced_at")
        synced_at = synced_at if isinstance(synced_at, str) else None
        if synced_at and synced_at > (bucket.last_synced_at or ""):
            bucket.last_synced_at = synced_at
        bucket.items.append(
            TopicPlatformMetricItem(
                record_id=record.id,
                title=record.title,
                status=record.status,
                last_synced_at=synced_at,
                **values,
            )
        )
    # 采集轮次与失败原因按平台透出。collect_at 是「这一轮跑完了没」的唯一可靠判据：
    # last_collect_at/last_collect_error 每轮回采（无论成败）都会覆盖，取各账号最新那条。
    account_ids = {r.social_account_id for r in records if r.social_account_id}
    if account_ids:
        newest: dict[str, tuple[str, str | None]] = {}
        accounts = await db.scalars(
            select(SocialAccount).where(SocialAccount.id.in_(account_ids))
        )
        for acc in accounts:
            if acc.auth_mode != "browser":
                continue
            meta = acc.metadata_json or {}
            at = str(meta.get("last_collect_at") or "")
            if not at:
                continue
            err = meta.get("last_collect_error")
            if at >= newest.get(acc.platform, ("", None))[0]:
                newest[acc.platform] = (at, str(err)[:200] if err else None)
        for platform, row in buckets.items():
            at, err = newest.get(platform, ("", None))
            row.collect_at = at or None
            row.collect_error = err
    ordered = [
        buckets[p] for p in PUBLISH_PLATFORM_CODES if p in buckets
    ] + [row for p, row in buckets.items() if p not in PUBLISH_PLATFORM_CODES]
    return TopicPlatformMetricsResponse(days=TOPIC_METRICS_WINDOW_DAYS, platforms=ordered)


@router.post("/{topic_id}/performance/refresh-metrics", response_model=TopicMetricsRefreshResponse)
async def refresh_topic_metrics(
    topic_id: int,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> TopicMetricsRefreshResponse:
    # 手动定向回采：话题关联的浏览器账号逐个拉起采集子进程（10 分钟冷却在 gate 里挡）
    if not settings.browser_enabled:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="浏览器自动回采未启用（BROWSER_ENABLED），可在上方手动填写平台数据",
        )
    topic = await _get_owned_topic(db, topic_id, current_agent.id)
    records = await _topic_publish_records(db, topic.id, current_agent.id)
    account_ids = list(dict.fromkeys(r.social_account_id for r in records if r.social_account_id))
    accounts = (
        list(
            await db.scalars(
                select(SocialAccount)
                .where(SocialAccount.id.in_(account_ids))
                .order_by(SocialAccount.created_at.desc())
            )
        )
        if account_ids
        else []
    )
    now = datetime.now(timezone.utc)
    rows: list[TopicMetricsRefreshAccount] = []
    queued: list[int] = []
    for account in accounts:
        state = account_gate_state(account, now)
        if state["gate"] == "queued":
            queued.append(account.id)
        rows.append(
            TopicMetricsRefreshAccount(
                account_id=account.id,
                platform=account.platform,
                login_status=account.login_status,
                **state,
            )
        )
    if queued:
        dispatch_collect_accounts(queued)
    return TopicMetricsRefreshResponse(accounts=rows, started=len(queued))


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
    # 定稿意图（"好了"等）短路：不调大模型，直接封稿→确认→自动建数字人任务。
    # 仅在已有会话时拦截；无会话则回落到普通聊天（新用户随口"好了"交给模型礼貌处理）。
    if match_confirm_intent(payload.message, payload.generation_type, payload.intent) is not None and payload.conversation_id is not None:
        confirm_conversation = await db.scalar(
            select(Conversation).where(
                Conversation.id == payload.conversation_id,
                Conversation.topic_id == topic.id,
                Conversation.agent_id == current_agent.id,
            )
        )
        if confirm_conversation is not None:
            confirm_events = await handle_avatar_confirm(
                db,
                topic_id=topic.id,
                topic_title=topic.title,
                agent_id=current_agent.id,
                conversation=confirm_conversation,
                message=payload.message,
                generation_type=payload.generation_type,
                intent=payload.intent,
            )
            if confirm_events is not None:
                async def confirm_stream():
                    yield _sse(
                        {
                            "type": "meta",
                            "conversation_id": confirm_conversation.id,
                            "provider_mode": "avatar",
                            "knowledge_usage": {},
                        }
                    )
                    for event in confirm_events:
                        yield _sse(event)
                    last = confirm_events[-1]
                    async with SessionLocal() as write_db:
                        stored = await write_db.get(Conversation, confirm_conversation.id)
                        if stored is not None and stored.agent_id == current_agent.id:
                            now_iso = datetime.now(timezone.utc).isoformat()
                            messages = list(stored.messages_json or [])[-18:]
                            messages.append({"role": "user", "content": payload.message, "created_at": now_iso})
                            assistant_msg = {
                                "role": "assistant",
                                "content": last.get("content", ""),
                                "video_event": last.get("type"),
                                "task_id": last.get("task_id"),
                                "video_url": last.get("video_url"),
                                "thumbnail_url": last.get("thumbnail_url"),
                                "created_at": now_iso,
                            }
                            # video_reply 只是纯文本回复（无任务）：不能标 kind=video，
                            # 否则历史渲染成"生成中"卡片且没有轮询对象，转圈永不停
                            if last.get("type") != "video_reply":
                                assistant_msg["kind"] = "video"
                            messages.append(assistant_msg)
                            stored.messages_json = messages[-20:]
                            stored.updated_at = datetime.now(timezone.utc)
                            await write_db.commit()
                    yield _sse({"type": "done"})

                return StreamingResponse(
                    confirm_stream(),
                    media_type="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
                )
    # 每日推荐选题带当日视频类型：检索词与模型消息都显式注入，保证成稿符合类型
    # （手动选题无 video_type，行为保持原样；会话历史存储仍用用户原文）
    type_spec = spec_for_video_type(topic.video_type or "")
    retrieval_query = (
        f"{type_spec.name}｜{type_spec.goal}\n{topic.title}\n{payload.message}"
        if type_spec
        else f"{topic.title}\n{payload.message}"
    )
    # 数字人链路激活时，口播预算字数作为硬性约束【前置】（决策 2A；模型对开头指令遵循度更高）。
    # 注意口径：只数汉字/字母/数字，标题行也要念所以一并计入。
    if type_spec:
        model_message = (
            f"【本条视频类型：{type_spec.name}（目标：{type_spec.goal}）】\n"
            f"该类型叙事要求：{type_spec.narrative}\n\n{payload.message}"
        )
    else:
        model_message = payload.message
    # 聊天时按选题的视频类型重新解析素材库（admin 后建库/改类立即生效），与用户勾选的
    # 持久化库合并；不回写 knowledge_base_ids_json，保持其"用户勾选"的溯源语义
    chat_kb_ids = list(
        dict.fromkeys(
            [*(topic.knowledge_base_ids_json or []), *await resolve_material_kb_ids(db, topic.video_type)]
        )
    )
    knowledge = await retrieve_knowledge(
        db,
        agent_id=current_agent.id,
        knowledge_base_ids=chat_kb_ids,
        query=retrieval_query,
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
        if topic.status == "draft":
            # 点击进入写文案即"开工"：内容界面据此过滤未使用的推荐选题
            topic.status = "writing"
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
                    model_message,
                    history,
                    _role_aware_context(current_agent, knowledge.context),
                    compliance.context,
                )
                assistant_text = generated_plan.model_dump_json()
            else:
                async for chunk in provider.stream_chat(
                    topic.title,
                    model_message,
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
