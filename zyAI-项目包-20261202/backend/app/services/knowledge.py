from __future__ import annotations

import logging
import math
import re
import time
import uuid
from io import BytesIO
from dataclasses import dataclass
from typing import Any

from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from pypdf import PdfReader

from app.config import settings
from app.models import KnowledgeBase, KnowledgeChunk, KnowledgeDocument
from app.services.embeddings import embed_texts
from app.services.vector_store import VectorRow, upsert_document_vectors


logger = logging.getLogger(__name__)


MAX_CHUNK_CHARS = 900
CHUNK_OVERLAP_CHARS = 120
MAX_RETRIEVAL_CHUNKS = 8
MAX_CONTEXT_CHARS = 6_000
MAX_COMPLIANCE_CONTEXT_CHARS = 30_000
# 向量路候选数与 RRF 融合常数（RRF 对两路分数量纲差异免疫，优于归一化加权和）
VECTOR_TOP_K = 16
RRF_K = 60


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


async def rebuild_chunks(db: AsyncSession, document: KnowledgeDocument) -> int:
    """Rebuild a document's chunk rows (delete-then-create). Returns chunk count.

    纯服务层函数：HTTP 路由与乐享同步共用，空内容返回 0（由调用方决定报错语义）。
    调用方负责 flush/commit；同事务内旧 chunk 会被删除。
    """
    await db.execute(
        delete(KnowledgeChunk).where(
            KnowledgeChunk.knowledge_document_id == document.id,
            KnowledgeChunk.agent_id == document.agent_id,
        )
    )
    chunks = chunk_document(document.content)
    document.char_count = len(document.content)
    document.chunk_count = len(chunks)
    if not chunks:
        return 0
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
    document.status = "ready"
    document.error_message = None
    return len(chunks)


async def vectorize_document(db: AsyncSession, document: KnowledgeDocument) -> int:
    """Embed the document's chunks and upsert them into the vector store. Returns vector count.

    调用方负责 best-effort 容错（如 lexiang_sync 的 vectors_failed 计数）；
    `settings.vector_ready` 为 False 时应直接跳过，由调用方判断。
    原为乐享同步私有实现，评论入痛点库与 admin 手工文档共用后上移至此。
    """
    chunks = (
        await db.scalars(
            select(KnowledgeChunk)
            .where(KnowledgeChunk.knowledge_document_id == document.id)
            .order_by(KnowledgeChunk.chunk_index.asc())
        )
    ).all()
    if not chunks:
        return 0
    vectors = await embed_texts([chunk.content for chunk in chunks], text_type="document")
    rows = [
        VectorRow(
            chunk_id=chunk.id,
            agent_id=chunk.agent_id,
            knowledge_base_id=chunk.knowledge_base_id,
            knowledge_document_id=document.id,
            chunk_index=chunk.chunk_index,
            source=document.source_type,
            title=document.title,
            content=chunk.content,
            embedding=vector,
        )
        for chunk, vector in zip(chunks, vectors)
    ]
    return await upsert_document_vectors(rows)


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


async def _vector_candidates(
    db: AsyncSession,
    *,
    query: str,
    agent_id: int,
    kb_ids: list[int],
) -> tuple[dict[str, Any], list[Any]]:
    """向量检索路：query embedding → Milvus 相似度 → 回表 PG 校验。

    PG 是唯一事实源：Milvus 删除异步/compaction 延迟导致的陈旧命中、越权命中，
    都会在回表 join（ready 状态 + 归属校验）时被自然丢弃。
    绝不抛出：embedding/Milvus 不可用时返回 (meta, [])，调用方自动降级为关键词检索。
    """
    meta: dict[str, Any] = {
        "vector_available": False,
        "vector_reason": None,
        "vector_candidate_count": 0,
        "vector_latency_ms": None,
        "embedding_latency_ms": None,
    }
    if not kb_ids:
        meta["vector_reason"] = "no_kbs"
        return meta, []
    if not settings.vector_ready:
        meta["vector_reason"] = "disabled"
        return meta, []
    try:
        from app.services.embeddings import embed_texts
        from app.services.vector_store import search_vectors

        started = time.perf_counter()
        query_vectors = await embed_texts([query], text_type="query")
        meta["embedding_latency_ms"] = round((time.perf_counter() - started) * 1000, 1)
        started = time.perf_counter()
        hits = await search_vectors(
            query_vectors[0], agent_id=agent_id, kb_ids=kb_ids, limit=VECTOR_TOP_K
        )
        meta["vector_latency_ms"] = round((time.perf_counter() - started) * 1000, 1)
    except Exception as exc:
        meta["vector_reason"] = type(exc).__name__
        logger.warning("vector_retrieval_degraded agent=%s error=%s", agent_id, exc)
        return meta, []
    chunk_ids = [hit.chunk_id for hit in hits]
    meta["vector_available"] = True
    if not chunk_ids:
        return meta, []
    joined = (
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
                KnowledgeChunk.id.in_(chunk_ids),
                KnowledgeChunk.knowledge_base_id.in_(kb_ids),
                or_(KnowledgeBase.agent_id == agent_id, KnowledgeBase.scope == "global"),
                KnowledgeDocument.status == "ready",
            )
        )
    ).all()
    by_id = {row.id: row for row in joined}
    ordered_rows = [by_id[chunk_id] for chunk_id in chunk_ids if chunk_id in by_id]
    meta["vector_candidate_count"] = len(ordered_rows)
    return meta, ordered_rows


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
        "keyword_candidate_count": 0,
        "vector_available": False,
        "vector_reason": "not_attempted",
        "vector_candidate_count": 0,
        "vector_latency_ms": None,
        "embedding_latency_ms": None,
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

    # 双路融合：关键词排名 + 向量相似度排名 → RRF（量纲免疫）
    vector_meta, vector_rows = await _vector_candidates(
        db,
        query=query,
        agent_id=agent_id,
        kb_ids=base_ids,
    )
    fused: dict[int, float] = {}
    for rank, row in enumerate((row for _, row in scored)):
        fused[row.id] = 1.0 / (RRF_K + rank + 1)
    for rank, row in enumerate(vector_rows):
        fused[row.id] = fused.get(row.id, 0.0) + 1.0 / (RRF_K + rank + 1)
    row_by_id = {row.id: row for _, row in scored}
    for row in vector_rows:
        row_by_id.setdefault(row.id, row)
    ordered_ids = sorted(fused, key=lambda chunk_id: (-fused[chunk_id], chunk_id))
    selected_rows = [row_by_id[chunk_id] for chunk_id in ordered_ids[:MAX_RETRIEVAL_CHUNKS]]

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
        "retrieval_mode": (
            ("hybrid" if vector_meta["vector_candidate_count"] else "keyword_only")
            if fragment_meta
            else "none"
        ),
        "keyword_candidate_count": matched_fragment_count,
        **vector_meta,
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
