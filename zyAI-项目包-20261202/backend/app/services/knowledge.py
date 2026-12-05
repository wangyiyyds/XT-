from __future__ import annotations

import math
import re
import uuid
from io import BytesIO
from dataclasses import dataclass
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from pypdf import PdfReader

from app.models import KnowledgeBase, KnowledgeChunk, KnowledgeDocument


MAX_CHUNK_CHARS = 900
CHUNK_OVERLAP_CHARS = 120
MAX_RETRIEVAL_CHUNKS = 8
MAX_CONTEXT_CHARS = 6_000
MAX_COMPLIANCE_CONTEXT_CHARS = 30_000


@dataclass(slots=True)
class RetrievalResult:
    context: str
    usage: dict[str, Any]


@dataclass(slots=True)
class ComplianceContextResult:
    context: str
    knowledge_base_count: int
    document_count: int


def chunk_document(content: str) -> list[str]:
    """Split user knowledge deterministically without relying on an external service."""
    cleaned = re.sub(r"\r\n?", "\n", content).strip()
    paragraphs = [re.sub(r"[ \t]+", " ", item).strip() for item in re.split(r"\n{2,}", cleaned)]
    paragraphs = [item for item in paragraphs if item]
    if not paragraphs:
        return []

    pieces: list[str] = []
    for paragraph in paragraphs:
        if len(paragraph) <= MAX_CHUNK_CHARS:
            pieces.append(paragraph)
            continue
        start = 0
        while start < len(paragraph):
            end = min(start + MAX_CHUNK_CHARS, len(paragraph))
            pieces.append(paragraph[start:end].strip())
            if end >= len(paragraph):
                break
            start = max(end - CHUNK_OVERLAP_CHARS, start + 1)

    chunks: list[str] = []
    current = ""
    for piece in pieces:
        separator = "\n\n" if current else ""
        if len(current) + len(separator) + len(piece) <= MAX_CHUNK_CHARS:
            current = f"{current}{separator}{piece}"
            continue
        if current:
            chunks.append(current)
        current = piece
    if current:
        chunks.append(current)
    return chunks


def extract_pdf_text(content: bytes) -> str:
    """Extract readable text from a PDF upload without storing the original binary."""
    reader = PdfReader(BytesIO(content))
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception as exc:
            raise ValueError("PDF 已加密，请先移除密码后再上传") from exc
    pages = [text.strip() for page in reader.pages if (text := (page.extract_text() or ""))]
    extracted = "\n\n".join(pages).strip()
    if not extracted:
        raise ValueError("PDF 中没有可提取的文字，请上传文本型 PDF 或粘贴规则正文")
    return extracted


def _search_terms(text: str) -> set[str]:
    lowered = text.lower()
    terms = {
        token
        for token in re.findall(r"[a-z0-9][a-z0-9_.-]{1,31}", lowered)
        if len(token) >= 2
    }
    chinese = "".join(re.findall(r"[\u4e00-\u9fff]", lowered))
    if len(chinese) == 1:
        terms.add(chinese)
    else:
        terms.update(chinese[index : index + 2] for index in range(len(chinese) - 1))
    return terms


async def validate_owned_knowledge_bases(
    db: AsyncSession,
    *,
    agent_id: int,
    knowledge_base_ids: list[int],
) -> list[KnowledgeBase]:
    unique_ids = list(dict.fromkeys(knowledge_base_ids))
    if not unique_ids:
        return []
    bases = (
        await db.scalars(
            select(KnowledgeBase)
            .where(
                or_(KnowledgeBase.agent_id == agent_id, KnowledgeBase.scope == "global"),
                KnowledgeBase.id.in_(unique_ids),
                KnowledgeBase.status == "active",
            )
            .order_by(KnowledgeBase.created_at.asc())
        )
    ).all()
    by_id = {item.id: item for item in bases}
    return [by_id[item_id] for item_id in unique_ids if item_id in by_id]


async def selectable_knowledge_base_ids(
    db: AsyncSession,
    *,
    agent_id: int,
    knowledge_base_ids: list[int],
) -> set[int]:
    if not knowledge_base_ids:
        return set()
    values = (
        await db.scalars(
            select(KnowledgeDocument.knowledge_base_id).join(
                KnowledgeBase, KnowledgeBase.id == KnowledgeDocument.knowledge_base_id
            )
            .where(
                or_(KnowledgeBase.agent_id == agent_id, KnowledgeBase.scope == "global"),
                KnowledgeDocument.knowledge_base_id.in_(knowledge_base_ids),
                KnowledgeDocument.status == "ready",
                KnowledgeDocument.chunk_count > 0,
            )
            .distinct()
        )
    ).all()
    return set(values)


async def retrieve_knowledge(
    db: AsyncSession,
    *,
    agent_id: int,
    knowledge_base_ids: list[int],
    query: str,
) -> RetrievalResult:
    default_ids = list(
        await db.scalars(
            select(KnowledgeBase.id).where(
                KnowledgeBase.scope == "global",
                KnowledgeBase.is_default.is_(True),
                KnowledgeBase.category != "compliance",
                KnowledgeBase.status == "active",
            )
        )
    )
    requested_ids = list(dict.fromkeys([*default_ids, *knowledge_base_ids]))
    bases = await validate_owned_knowledge_bases(
        db,
        agent_id=agent_id,
        knowledge_base_ids=requested_ids,
    )
    base_ids = [item.id for item in bases]
    base_names = {item.id: item.name for item in bases}
    generation_id = str(uuid.uuid4())
    empty_usage = {
        "generation_id": generation_id,
        "status": "not_requested" if not base_ids else "completed",
        "generation_mode": "no_knowledge_selected" if not base_ids else "no_match",
        "selected_base_count": len(base_ids),
        "selected_bases": [{"id": item.id, "name": item.name} for item in bases],
        "matched_document_count": 0,
        "matched_fragment_count": 0,
        "used_base_count": 0,
        "used_document_count": 0,
        "used_fragment_count": 0,
        "retrieval_mode": "none",
        "fragments": [],
    }
    if not base_ids:
        return RetrievalResult(context="", usage=empty_usage)

    rows = (
        await db.execute(
            select(
                KnowledgeChunk.id,
                KnowledgeChunk.knowledge_base_id,
                KnowledgeChunk.knowledge_document_id,
                KnowledgeChunk.chunk_index,
                KnowledgeChunk.content,
                KnowledgeDocument.title,
            )
            .join(
                KnowledgeDocument,
                KnowledgeDocument.id == KnowledgeChunk.knowledge_document_id,
            )
            .join(KnowledgeBase, KnowledgeBase.id == KnowledgeChunk.knowledge_base_id)
            .where(
                KnowledgeChunk.knowledge_base_id.in_(base_ids),
                or_(KnowledgeBase.agent_id == agent_id, KnowledgeBase.scope == "global"),
                KnowledgeDocument.status == "ready",
            )
            .order_by(
                KnowledgeChunk.knowledge_document_id.asc(),
                KnowledgeChunk.chunk_index.asc(),
            )
            .limit(1_500)
        )
    ).all()
    if not rows:
        return RetrievalResult(context="", usage=empty_usage)

    query_terms = _search_terms(query)
    scored: list[tuple[float, Any]] = []
    for row in rows:
        body_terms = _search_terms(row.content)
        title_terms = _search_terms(row.title)
        overlap = len(query_terms & body_terms)
        title_overlap = len(query_terms & title_terms)
        if overlap or title_overlap:
            score = (overlap + title_overlap * 2.5) / math.sqrt(max(len(query_terms), 1))
            scored.append((score, row))
    scored.sort(key=lambda item: (-item[0], item[1].id))

    matched_fragment_count = len(scored)
    selected_rows = [row for _, row in scored[:MAX_RETRIEVAL_CHUNKS]]

    context_blocks: list[str] = []
    fragment_meta: list[dict[str, Any]] = []
    context_chars = 0
    for row in selected_rows:
        header = (
            f"[知识库：{base_names.get(row.knowledge_base_id, '未命名')}｜"
            f"资料：{row.title}｜片段 {row.chunk_index + 1}]"
        )
        block = f"{header}\n{row.content.strip()}"
        if context_blocks and context_chars + len(block) > MAX_CONTEXT_CHARS:
            break
        if len(block) > MAX_CONTEXT_CHARS:
            block = block[:MAX_CONTEXT_CHARS]
        context_blocks.append(block)
        context_chars += len(block)
        fragment_meta.append(
            {
                "chunk_id": row.id,
                "knowledge_base_id": row.knowledge_base_id,
                "knowledge_base_name": base_names.get(row.knowledge_base_id, "未命名"),
                "document_id": row.knowledge_document_id,
                "document_title": row.title,
                "chunk_index": row.chunk_index,
            }
        )

    usage = {
        **empty_usage,
        "status": "completed",
        "generation_mode": "grounded" if fragment_meta else "no_match",
        "matched_document_count": len(
            {row.knowledge_document_id for _, row in scored}
        ),
        "matched_fragment_count": matched_fragment_count,
        "used_base_count": len(
            {item["knowledge_base_id"] for item in fragment_meta}
        ),
        "used_document_count": len({item["document_id"] for item in fragment_meta}),
        "used_fragment_count": len(fragment_meta),
        "retrieval_mode": "matched" if fragment_meta else "none",
        "fragments": fragment_meta,
    }
    return RetrievalResult(context="\n\n".join(context_blocks), usage=usage)


async def retrieve_compliance_context(db: AsyncSession) -> ComplianceContextResult:
    """Load active global compliance rules independently from optional knowledge retrieval."""
    rows = (
        await db.execute(
            select(
                KnowledgeBase.id.label("knowledge_base_id"),
                KnowledgeBase.name.label("knowledge_base_name"),
                KnowledgeDocument.id.label("document_id"),
                KnowledgeDocument.title.label("document_title"),
                KnowledgeChunk.chunk_index,
                KnowledgeChunk.content,
            )
            .join(
                KnowledgeDocument,
                KnowledgeDocument.knowledge_base_id == KnowledgeBase.id,
            )
            .join(
                KnowledgeChunk,
                KnowledgeChunk.knowledge_document_id == KnowledgeDocument.id,
            )
            .where(
                KnowledgeBase.scope == "global",
                KnowledgeBase.category == "compliance",
                KnowledgeBase.status == "active",
                KnowledgeDocument.status == "ready",
            )
            .order_by(
                KnowledgeBase.id.asc(),
                KnowledgeDocument.id.asc(),
                KnowledgeChunk.chunk_index.asc(),
            )
            .limit(1_500)
        )
    ).all()
    if not rows:
        return ComplianceContextResult(context="", knowledge_base_count=0, document_count=0)

    blocks: list[str] = []
    context_chars = 0
    used_base_ids: set[int] = set()
    used_document_ids: set[int] = set()
    for row in rows:
        header = (
            f"[合规库：{row.knowledge_base_name}｜"
            f"资料：{row.document_title}｜片段 {row.chunk_index + 1}]"
        )
        block = f"{header}\n{row.content.strip()}"
        if blocks and context_chars + len(block) > MAX_COMPLIANCE_CONTEXT_CHARS:
            break
        if len(block) > MAX_COMPLIANCE_CONTEXT_CHARS:
            block = block[:MAX_COMPLIANCE_CONTEXT_CHARS]
        blocks.append(block)
        context_chars += len(block)
        used_base_ids.add(row.knowledge_base_id)
        used_document_ids.add(row.document_id)
    return ComplianceContextResult(
        context="\n\n".join(blocks),
        knowledge_base_count=len(used_base_ids),
        document_count=len(used_document_ids),
    )
