from __future__ import annotations

import json
from collections.abc import Mapping

from sqlalchemy import delete, select

from app.models import (
    Agent,
    KnowledgeBase,
    KnowledgeChunk,
    KnowledgeDocument,
    Topic,
    TopicPerformance,
    utc_now,
)
from app.services.knowledge import chunk_document


HIGH_FREQUENCY_BASE_NAME = "高频文案知识库"


def calculate_score_x10(
    *,
    view_count: int,
    share_count: int,
    like_count: int,
    comment_count: int,
    private_message_count: int,
    weights: Mapping[str, int],
) -> int:
    """Return the configured weighted score multiplied by ten."""
    weighted_numerator = (
        view_count * weights["view"]
        + share_count * weights["share"]
        + like_count * weights["like"]
        + comment_count * weights["comment"]
        + private_message_count * weights["private_message"]
    )
    return (weighted_numerator + 5) // 10


def performance_is_qualified(
    *,
    view_count: int,
    share_count: int,
    like_count: int,
    comment_count: int,
    private_message_count: int,
    thresholds: Mapping[str, int],
    score_x10: int,
    total_score_threshold: int,
) -> bool:
    """Accept performance when all metric minimums or the total-score minimum is met."""
    metrics_qualified = (
        view_count >= thresholds["view"]
        and share_count >= thresholds["share"]
        and like_count >= thresholds["like"]
        and comment_count >= thresholds["comment"]
        and private_message_count >= thresholds["private_message"]
    )
    score_qualified = score_x10 >= total_score_threshold * 10
    return metrics_qualified or score_qualified


def published_copy_from_message(message: dict) -> str:
    content = str(message.get("content") or "").strip()
    if message.get("generation_type") != "script":
        return content

    try:
        plan = json.loads(content)
    except (TypeError, ValueError, json.JSONDecodeError):
        return content
    if not isinstance(plan, dict):
        return content

    lines: list[str] = []
    title = str(plan.get("title") or "").strip()
    if title:
        lines.append(title)
    for scene in plan.get("scenes") or []:
        if not isinstance(scene, dict):
            continue
        narration = str(scene.get("narration") or "").strip()
        if narration:
            lines.append(narration)
    return "\n\n".join(lines) or content


async def _target_knowledge_base(db, current_agent: Agent) -> KnowledgeBase | None:
    knowledge_base = await db.scalar(
        select(KnowledgeBase)
        .where(
            KnowledgeBase.scope == "global",
            KnowledgeBase.category == "high_frequency_copy",
            KnowledgeBase.status == "active",
        )
        .order_by(KnowledgeBase.is_default.desc(), KnowledgeBase.id.asc())
        .limit(1)
    )
    if knowledge_base is not None or not current_agent.is_admin:
        return knowledge_base

    conflicting_name = await db.scalar(
        select(KnowledgeBase).where(
            KnowledgeBase.agent_id == current_agent.id,
            KnowledgeBase.name == HIGH_FREQUENCY_BASE_NAME,
        )
    )
    if conflicting_name is not None:
        if (
            conflicting_name.scope == "global"
            and conflicting_name.category == "high_frequency_copy"
            and conflicting_name.status == "active"
        ):
            return conflicting_name
        return None

    knowledge_base = KnowledgeBase(
        agent_id=current_agent.id,
        name=HIGH_FREQUENCY_BASE_NAME,
        description="自动收录五项指标全部达标或加权总分达标的已发布文案。",
        scope="global",
        category="high_frequency_copy",
        is_default=True,
    )
    db.add(knowledge_base)
    await db.flush()
    return knowledge_base


async def _replace_chunks(db, document: KnowledgeDocument) -> None:
    await db.execute(
        delete(KnowledgeChunk).where(
            KnowledgeChunk.knowledge_document_id == document.id,
            KnowledgeChunk.agent_id == document.agent_id,
        )
    )
    chunks = chunk_document(document.content)
    for index, content in enumerate(chunks):
        db.add(
            KnowledgeChunk(
                knowledge_base_id=document.knowledge_base_id,
                knowledge_document_id=document.id,
                agent_id=document.agent_id,
                chunk_index=index,
                content=content,
                char_count=len(content),
            )
        )
    document.char_count = len(document.content)
    document.chunk_count = len(chunks)
    document.status = "ready"
    document.error_message = None


def _source_label(performance: TopicPerformance) -> str:
    return (
        f"topic_id={performance.topic_id}; views={performance.view_count}; "
        f"shares={performance.share_count}; likes={performance.like_count}; "
        f"comments={performance.comment_count}; messages={performance.private_message_count}; "
        f"score={performance.weighted_score:g}"
    )[:500]


async def remove_high_frequency_document(
    db,
    *,
    performance: TopicPerformance,
    knowledge_status: str = "not_qualified",
) -> None:
    document = None
    knowledge_base = None
    if performance.knowledge_document_id is not None:
        document = await db.get(KnowledgeDocument, performance.knowledge_document_id)
        if document is not None:
            knowledge_base = await db.get(KnowledgeBase, document.knowledge_base_id)

    performance.knowledge_status = knowledge_status
    performance.knowledge_base_id = None
    performance.knowledge_document_id = None
    performance.imported_at = None
    await db.flush()

    if document is not None:
        await db.execute(
            delete(KnowledgeChunk).where(
                KnowledgeChunk.knowledge_document_id == document.id,
                KnowledgeChunk.agent_id == document.agent_id,
            )
        )
        await db.delete(document)
    if knowledge_base is not None:
        knowledge_base.revision = KnowledgeBase.revision + 1
        knowledge_base.updated_at = utc_now()


async def sync_high_frequency_document(
    db,
    *,
    current_agent: Agent,
    topic: Topic,
    performance: TopicPerformance,
) -> None:
    document = None
    knowledge_base = None
    if performance.knowledge_document_id is not None:
        document = await db.get(KnowledgeDocument, performance.knowledge_document_id)
        if document is not None:
            knowledge_base = await db.get(KnowledgeBase, document.knowledge_base_id)

    if document is None:
        knowledge_base = await _target_knowledge_base(db, current_agent)
        if knowledge_base is None:
            performance.knowledge_status = "pending_base"
            performance.knowledge_base_id = None
            performance.knowledge_document_id = None
            return
        document = KnowledgeDocument(
            knowledge_base_id=knowledge_base.id,
            agent_id=knowledge_base.agent_id,
            title=f"[高频文案] {topic.title}"[:200],
            source_type="text",
            source_label=_source_label(performance),
            content=performance.copy_snapshot,
            status="processing",
            char_count=len(performance.copy_snapshot),
        )
        db.add(document)
        await db.flush()
    else:
        document.title = f"[高频文案] {topic.title}"[:200]
        document.source_label = _source_label(performance)
        document.content = performance.copy_snapshot
        document.status = "processing"

    await _replace_chunks(db, document)
    if knowledge_base is not None:
        knowledge_base.revision = KnowledgeBase.revision + 1
        knowledge_base.updated_at = utc_now()
    performance.knowledge_status = "imported"
    performance.knowledge_base_id = document.knowledge_base_id
    performance.knowledge_document_id = document.id
    performance.imported_at = performance.imported_at or utc_now()
