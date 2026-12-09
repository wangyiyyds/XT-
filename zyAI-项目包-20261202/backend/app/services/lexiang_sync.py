from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from typing import Any, Literal

from bs4 import BeautifulSoup
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import SessionLocal
from app.models import (
    KnowledgeBase,
    KnowledgeChunk,
    KnowledgeDocument,
    LexiangSource,
    utc_now,
)
from app.services.errors import (
    ExternalServiceError,
    IntegrationNotConfigured,
    LexiangAPIError,
)
from app.services.knowledge import extract_pdf_text, rebuild_chunks, vectorize_document
from app.services.lexiang import LexiangClient, get_lexiang_client
from app.services.vector_store import delete_document_vectors


logger = logging.getLogger(__name__)

# 乐享 file 节点里首期可直接解析的文本类后缀；docx/xlsx 等计入 skipped_unsupported
SUPPORTED_FILE_SUFFIXES = {".pdf", ".txt", ".md", ".markdown"}
MAX_DOCUMENT_CHARS = 100_000
LEXIANG_EXTERNAL_SOURCE = "lexiang"


def html_to_text(html: str) -> str:
    """乐享线上文档 HTML → 纯文本。剥脚本/样式，附件链接换成 [附件: xxx] 占位。"""
    soup = BeautifulSoup(html or "", "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    for anchor in soup.find_all("a", href=re.compile(r"/kb_files/")):
        name = anchor.get_text(" ", strip=True) or "文件"
        anchor.replace_with(f"[附件: {name}]")
    text = soup.get_text("\n")
    text = re.sub(r"[ \t\r\f]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _file_suffix(name: str) -> str:
    from pathlib import Path

    return Path(name).suffix.lower()


async def claim_binding(db: AsyncSession, binding_id: int) -> LexiangSource | None:
    """sync_state=running 即乐观锁：原子抢占，beat 定时与手动触发互斥（SQLite/PG 通用）。"""
    result = await db.execute(
        update(LexiangSource)
        .where(LexiangSource.id == binding_id, LexiangSource.sync_state != "running")
        .values(sync_state="running", last_sync_at=utc_now())
    )
    if result.rowcount != 1:
        await db.rollback()
        return None
    await db.commit()
    binding = await db.get(LexiangSource, binding_id)
    return binding


async def _reset_sync_state(db: AsyncSession, binding_id: int, state: str) -> None:
    await db.execute(
        update(LexiangSource)
        .where(LexiangSource.id == binding_id)
        .values(sync_state=state)
    )
    await db.commit()


async def _fetch_file_text(client: LexiangClient, entry: dict[str, Any]) -> tuple[str, str]:
    """返回 (文本, 待置状态)。未解析完成时抛 _RetryLater 语义：状态 processing/failed。"""
    detail = await client.get_entry(entry["entry_id"])
    attributes = detail.get("data", {}).get("attributes") or {}
    parse_status = str(attributes.get("parse_status") or "")
    if parse_status in {"processing", "unprocessed"}:
        return "", "processing"
    if parse_status in {"failed", "unsupported"}:
        reason = str(attributes.get("parse_failed_reason") or "乐享解析失败或格式不支持")
        return reason, "failed"
    links = detail.get("data", {}).get("links") or {}
    download_url = str(links.get("download") or "")
    if not download_url:
        return "文件无可下载链接（可能为公众号导入等非上传文件）", "failed"
    payload = await client.download(download_url)
    suffix = _file_suffix(entry.get("name", ""))
    if suffix == ".pdf":
        return extract_pdf_text(payload), "ready"
    return payload.decode("utf-8-sig").strip(), "ready"


async def _document_from_entry(
    db: AsyncSession, client: LexiangClient, entry: dict[str, Any], base: KnowledgeBase
) -> tuple[KnowledgeDocument, str]:
    """拉取单篇乐享内容并落库（不含向量）。返回 (document, 结果: created|updated|unchanged)。"""
    entry_type = entry["entry_type"]
    text: str
    new_status: str
    if entry_type == "page":
        content_payload = await client.get_page_content(entry["entry_id"])
        attributes = content_payload.get("data", {}).get("attributes") or {}
        text = html_to_text(str(attributes.get("html_content") or ""))
        new_status = "ready"
    elif entry_type == "file":
        if _file_suffix(entry.get("name", "")) not in SUPPORTED_FILE_SUFFIXES:
            raise ValueError(f"暂不支持的乐享文件格式: {entry.get('name')}")
        text, new_status = await _fetch_file_text(client, entry)
        # new_status=failed 时 text 即失败原因，用于 error_message
    else:
        raise ValueError(f"暂不支持的乐享节点类型: {entry_type}")

    if new_status == "ready":
        if not text:
            raise ValueError("乐享文档没有可导入的文字")
        if len(text) > MAX_DOCUMENT_CHARS:
            raise ValueError("乐享文档解析后的文字超过 10 万字，请在乐享端拆分")

    remote_updated_at = _as_utc(entry.get("updated_at"))
    document = await db.scalar(
        select(KnowledgeDocument).where(
            KnowledgeDocument.external_source == LEXIANG_EXTERNAL_SOURCE,
            KnowledgeDocument.external_id == entry["entry_id"],
        )
    )
    action = "updated"
    if document is None:
        document = KnowledgeDocument(
            knowledge_base_id=base.id,
            agent_id=base.agent_id,
            external_source=LEXIANG_EXTERNAL_SOURCE,
            external_id=entry["entry_id"],
            content="",
        )
        db.add(document)
        action = "created"

    document.title = (entry.get("name") or "未命名")[:200]
    document.source_type = "lexiang_page" if entry_type == "page" else "lexiang_file"
    document.source_label = f"乐享/{entry.get('path') or entry.get('name')}"[:500]
    document.external_updated_at = remote_updated_at

    if new_status == "ready":
        document.content = text
        count = await rebuild_chunks(db, document)
        if count == 0:  # pragma: no cover - rebuild_chunks 里 ready 文本必有 chunk，防御性
            document.status = "failed"
            document.error_message = "分块结果为空"
    elif new_status == "processing":
        document.status = "processing"
        document.error_message = None
    else:
        document.status = "failed"
        document.error_message = text[:500] or "乐享解析失败"
    await db.flush()
    return document, action


async def sync_binding(
    db: AsyncSession, binding_id: int, *, mode: Literal["incremental", "full"] = "incremental"
) -> dict[str, Any]:
    """同步一个乐享绑定。单文档失败只计数不中断；返回 stats。"""
    binding = await claim_binding(db, binding_id)
    if binding is None:
        return {"binding_id": binding_id, "skipped": "already_running"}
    stats: dict[str, int] = {
        "entries_seen": 0,
        "created": 0,
        "updated": 0,
        "skipped_unchanged": 0,
        "skipped_unsupported": 0,
        "failed": 0,
        "deleted": 0,
        "chunks": 0,
        "vectors": 0,
        "vectors_failed": 0,
    }
    error_text: str | None = None
    watermark = _as_utc(binding.watermark_at)
    max_seen: datetime | None = None
    try:
        client = get_lexiang_client()
        base = await db.get(KnowledgeBase, binding.knowledge_base_id)
        if base is None:  # pragma: no cover - FK cascade 已保证，防御性
            raise ExternalServiceError("绑定的平台知识库不存在")

        # 空间存在性校验：详情接口不依赖 team_id（列表接口在乐享侧强制要求 team_id）
        try:
            await client.get_space(binding.space_id)
        except LexiangAPIError as exc:
            if exc.status_code == 404:
                binding.status = "missing_space"
                raise ExternalServiceError(
                    f"乐享知识库 {binding.space_id} 已删除或不在授权范围内"
                ) from exc
            raise

        entries = await client.walk_space(binding.space_id)
        stats["entries_seen"] = len(entries)
        remote_ids: set[str] = set()
        any_change = False

        for entry in entries:
            entry_id = entry["entry_id"]
            if not entry_id:
                continue
            if entry["entry_type"] not in {"page", "file"} or (
                entry["entry_type"] == "file"
                and _file_suffix(entry.get("name", "")) not in SUPPORTED_FILE_SUFFIXES
            ):
                stats["skipped_unsupported"] += 1
                continue
            remote_ids.add(entry_id)
            observed_at = _as_utc(entry.get("updated_at"))
            if observed_at and (max_seen is None or observed_at > max_seen):
                max_seen = observed_at

            existing = await db.scalar(
                select(KnowledgeDocument).where(
                    KnowledgeDocument.external_source == LEXIANG_EXTERNAL_SOURCE,
                    KnowledgeDocument.external_id == entry_id,
                )
            )
            if (
                mode == "incremental"
                and existing is not None
                and existing.status == "ready"
                and observed_at
                and existing.external_updated_at
                and observed_at <= _as_utc(existing.external_updated_at)
            ):
                stats["skipped_unchanged"] += 1
                continue
            # 乐享解析完成可能不刷新 updated_at：processing/failed 的文档无视水位线重试
            try:
                document, action = await _document_from_entry(db, client, entry, base)
            except Exception as exc:  # 单文档失败不拖垮整批
                stats["failed"] += 1
                logger.warning(
                    "lexiang_sync binding=%s entry=%s failed: %s", binding_id, entry_id, exc
                )
                if existing is not None and existing.status == "ready":
                    pass  # 保留旧内容
                else:
                    if existing is None:
                        existing = KnowledgeDocument(
                            knowledge_base_id=base.id,
                            agent_id=base.agent_id,
                            external_source=LEXIANG_EXTERNAL_SOURCE,
                            external_id=entry_id,
                            title=(entry.get("name") or "未命名")[:200],
                            source_type="lexiang_page"
                            if entry["entry_type"] == "page"
                            else "lexiang_file",
                            source_label=f"乐享/{entry.get('path') or ''}"[:500],
                            content="",
                            status="failed",
                            error_message=str(exc)[:500],
                        )
                        db.add(existing)
                    else:
                        existing.status = "failed"
                        existing.error_message = str(exc)[:500]
                await db.commit()
                continue

            stats[action] += 1
            if action != "unchanged":
                any_change = True
            stats["chunks"] += document.chunk_count

            # 向量化：失败不回滚 PG（关键词路仍覆盖该文档），只计数 vectors_failed
            if document.status == "ready" and settings.vector_ready and action != "unchanged":
                try:
                    stats["vectors"] += await vectorize_document(db, document)
                except Exception as exc:
                    stats["vectors_failed"] += 1
                    logger.warning(
                        "lexiang_sync vectorize binding=%s document=%s failed: %s",
                        binding_id,
                        document.id,
                        exc,
                    )
            await db.commit()

        # 对账删除：乐享端已消失的外部文档（连 chunk 级联删）+ 向量
        stale_documents = (
            await db.scalars(
                select(KnowledgeDocument).where(
                    KnowledgeDocument.knowledge_base_id == base.id,
                    KnowledgeDocument.external_source == LEXIANG_EXTERNAL_SOURCE,
                )
            )
        ).all()
        to_delete = [item for item in stale_documents if item.external_id not in remote_ids]
        if to_delete:
            await db.execute(
                delete(KnowledgeChunk).where(
                    KnowledgeChunk.knowledge_document_id.in_([item.id for item in to_delete])
                )
            )
            for item in to_delete:
                await db.delete(item)
            any_change = True
            stats["deleted"] = len(to_delete)
            if settings.vector_ready:
                try:
                    await delete_document_vectors([item.id for item in to_delete])
                except Exception as exc:
                    logger.warning("lexiang_sync vector delete failed: %s", exc)

        if any_change:
            base.revision = KnowledgeBase.revision + 1
            base.updated_at = utc_now()
        if max_seen and (watermark is None or max_seen > watermark):
            binding.watermark_at = max_seen
        binding.last_success_at = utc_now()
        binding.last_mode = mode
        binding.stats_json = {**stats}
        binding.last_error = None
        await db.commit()
        await _reset_sync_state(db, binding_id, "completed")
    except Exception as exc:
        error_text = str(exc)[:2000]
        binding.last_error = error_text
        await db.commit()
        await _reset_sync_state(db, binding_id, "failed")
        logger.exception("lexiang_sync binding=%s failed", binding_id)
    finally:
        stats["ok"] = 1 if error_text is None else 0
    return {"binding_id": binding_id, "mode": mode, "stats": stats}


async def sync_all_bindings() -> dict[str, int]:
    """Celery beat 入口：逐个同步 active 绑定（增量）。"""
    if not settings.lexiang_configured:
        return {"skipped": 1}
    totals = {"bindings": 0, "completed": 0, "failed": 0, "skipped": 0}
    async with SessionLocal() as db:
        binding_ids = list(
            await db.scalars(
                select(LexiangSource.id).where(LexiangSource.status == "active")
            )
        )
    for binding_id in binding_ids:
        async with SessionLocal() as db:
            result = await sync_binding(db, binding_id, mode="incremental")
        totals["bindings"] += 1
        if result.get("skipped"):
            totals["skipped"] += 1
        elif result["stats"].get("ok"):
            totals["completed"] += 1
        else:
            totals["failed"] += 1
    return totals


async def bind_space(
    db: AsyncSession,
    *,
    space_id: str,
    name: str,
    knowledge_base_id: int | None,
    created_by_agent_id: int,
) -> LexiangSource:
    if not settings.lexiang_configured:
        raise IntegrationNotConfigured("乐享 AppKey/AppSecret 未配置")
    existing = await db.scalar(select(LexiangSource).where(LexiangSource.space_id == space_id))
    if existing is not None:
        raise ValueError("该乐享知识库已绑定")
    client = get_lexiang_client()
    if settings.lexiang_team_id:
        spaces = await client.list_spaces()
        space = next((item for item in spaces if str(item.get("id")) == space_id), None)
        if space is None:
            raise ValueError("乐享知识库不存在或不在 AppKey 授权范围内")
        space_name = str((space.get("attributes") or {}).get("name") or name)[:200]
    else:
        # 乐享的团队列表接口强制要求 team_id；未配置时用空间详情接口直连校验
        try:
            space_detail = await client.get_space(space_id)
        except LexiangAPIError as exc:
            raise ValueError("乐享知识库不存在或不在 AppKey 授权范围内") from exc
        space_name = str(
            ((space_detail.get("data") or {}).get("attributes") or {}).get("name") or name
        )[:200]

    if knowledge_base_id is not None:
        base = await db.get(KnowledgeBase, knowledge_base_id)
        if base is None:
            raise ValueError("平台知识库不存在")
    else:
        base = KnowledgeBase(
            agent_id=created_by_agent_id,
            name=name[:100],
            description=f"腾讯乐享知识库同步：{space_name}",
            scope="global",
            category="enterprise",
        )
        db.add(base)
        await db.flush()

    binding = LexiangSource(
        space_id=space_id,
        space_name=space_name,
        team_id=settings.lexiang_team_id,
        knowledge_base_id=base.id,
        created_by_agent_id=created_by_agent_id,
    )
    db.add(binding)
    await db.commit()
    await db.refresh(binding)
    return binding


async def unbind_source(
    db: AsyncSession, binding: LexiangSource, *, purge_documents: bool = True
) -> None:
    if purge_documents:
        documents = (
            await db.scalars(
                select(KnowledgeDocument).where(
                    KnowledgeDocument.knowledge_base_id == binding.knowledge_base_id,
                    KnowledgeDocument.external_source == LEXIANG_EXTERNAL_SOURCE,
                )
            )
        ).all()
        if documents:
            await db.execute(
                delete(KnowledgeChunk).where(
                    KnowledgeChunk.knowledge_document_id.in_([item.id for item in documents])
                )
            )
            for item in documents:
                await db.delete(item)
            if settings.vector_ready:
                try:
                    await delete_document_vectors([item.id for item in documents])
                except Exception as exc:
                    logger.warning("lexiang unbind vector delete failed: %s", exc)
    await db.delete(binding)
    await db.commit()
