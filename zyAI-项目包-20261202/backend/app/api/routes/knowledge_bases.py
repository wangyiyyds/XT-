from __future__ import annotations

import logging
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, UploadFile, status
from pypdf.errors import PyPdfError
from sqlalchemy import case, delete, func, or_, select
from sqlalchemy.exc import IntegrityError

from app.config import settings
from app.dependencies import CurrentAgent, DatabaseSession
from app.models import KnowledgeBase, KnowledgeChunk, KnowledgeDocument, utc_now
from app.schemas import (
    KnowledgeBaseCreateRequest,
    KnowledgeBaseListResponse,
    KnowledgeBaseResponse,
    KnowledgeBaseUpdateRequest,
    KnowledgeDocumentCreateRequest,
    KnowledgeDocumentListResponse,
    KnowledgeDocumentResponse,
    KnowledgeDocumentUpdateRequest,
    MessageResponse,
)
from app.services.knowledge import extract_pdf_text, rebuild_chunks, vectorize_document
from app.services.video_materials import MATERIAL_CATEGORIES


logger = logging.getLogger(__name__)


router = APIRouter(prefix="/knowledge-bases", tags=["knowledge-bases"])
MAX_UPLOAD_BYTES = 10 * 1024 * 1024


async def _get_owned_base(
    db: DatabaseSession,
    *,
    knowledge_base_id: int,
    agent_id: int,
) -> KnowledgeBase:
    knowledge_base = await db.scalar(
        select(KnowledgeBase).where(
            KnowledgeBase.id == knowledge_base_id,
            KnowledgeBase.agent_id == agent_id,
        )
    )
    if knowledge_base is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="知识库不存在")
    return knowledge_base


async def _get_owned_document(
    db: DatabaseSession,
    *,
    knowledge_base_id: int,
    document_id: int,
    agent_id: int,
) -> KnowledgeDocument:
    document = await db.scalar(
        select(KnowledgeDocument).where(
            KnowledgeDocument.id == document_id,
            KnowledgeDocument.knowledge_base_id == knowledge_base_id,
            KnowledgeDocument.agent_id == agent_id,
        )
    )
    if document is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="知识资料不存在")
    return document


async def _base_response(
    db: DatabaseSession,
    knowledge_base: KnowledgeBase,
) -> KnowledgeBaseResponse:
    (
        document_count,
        total_chars,
        ready_document_count,
        processing_document_count,
        failed_document_count,
        usable_fragment_count,
    ) = (
        await db.execute(
            select(
                func.count(KnowledgeDocument.id),
                func.coalesce(func.sum(KnowledgeDocument.char_count), 0),
                func.coalesce(
                    func.sum(case((KnowledgeDocument.status == "ready", 1), else_=0)),
                    0,
                ),
                func.coalesce(
                    func.sum(
                        case(
                            (KnowledgeDocument.status.in_(("queued", "processing")), 1),
                            else_=0,
                        )
                    ),
                    0,
                ),
                func.coalesce(
                    func.sum(case((KnowledgeDocument.status == "failed", 1), else_=0)),
                    0,
                ),
                func.coalesce(
                    func.sum(
                        case(
                            (
                                KnowledgeDocument.status == "ready",
                                KnowledgeDocument.chunk_count,
                            ),
                            else_=0,
                        )
                    ),
                    0,
                ),
            ).where(
                KnowledgeDocument.knowledge_base_id == knowledge_base.id,
                KnowledgeDocument.agent_id == knowledge_base.agent_id,
            )
        )
    ).one()
    if document_count == 0:
        availability_status = "empty"
    elif ready_document_count and (processing_document_count or failed_document_count):
        availability_status = "partially_ready"
    elif ready_document_count:
        availability_status = "ready"
    elif processing_document_count:
        availability_status = "processing"
    else:
        availability_status = "failed"
    return KnowledgeBaseResponse(
        id=knowledge_base.id,
        name=knowledge_base.name,
        description=knowledge_base.description,
        status=knowledge_base.status,
        revision=knowledge_base.revision,
        scope=knowledge_base.scope,
        category=knowledge_base.category,
        is_default=knowledge_base.is_default,
        inherited=False,
        availability_status=availability_status,
        is_selectable=bool(ready_document_count),
        document_count=document_count,
        ready_document_count=ready_document_count,
        processing_document_count=processing_document_count,
        failed_document_count=failed_document_count,
        usable_fragment_count=usable_fragment_count,
        total_chars=total_chars,
        created_at=knowledge_base.created_at,
        updated_at=knowledge_base.updated_at,
    )


async def _replace_chunks(
    db: DatabaseSession,
    document: KnowledgeDocument,
) -> None:
    count = await rebuild_chunks(db, document)
    if count == 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="知识内容不能为空",
        )
    if settings.vector_ready:
        # best-effort 向量化：与乐享同步口径一致，失败只记日志（关键词路仍覆盖检索）
        try:
            await vectorize_document(db, document)
        except Exception:
            logger.warning("文档 %s 向量写入失败，已保留关键词检索", document.id, exc_info=True)


def _bump_knowledge_revision(knowledge_base: KnowledgeBase) -> None:
    knowledge_base.revision = KnowledgeBase.revision + 1
    knowledge_base.updated_at = utc_now()


@router.get("", response_model=KnowledgeBaseListResponse)
async def list_knowledge_bases(
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> KnowledgeBaseListResponse:
    bases = (
        await db.scalars(
            select(KnowledgeBase)
            .where(or_(KnowledgeBase.agent_id == current_agent.id, KnowledgeBase.scope == "global"))
            .order_by(KnowledgeBase.updated_at.desc())
        )
    ).all()
    return KnowledgeBaseListResponse(
        items=[
            (await _base_response(db, item)).model_copy(
                update={"inherited": item.scope == "global" and item.agent_id != current_agent.id}
            )
            for item in bases
        ],
        total=len(bases),
    )


@router.post(
    "",
    response_model=KnowledgeBaseResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_knowledge_base(
    payload: KnowledgeBaseCreateRequest,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> KnowledgeBaseResponse:
    if payload.scope == "global" and not current_agent.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="仅管理员可创建公共知识库")
    if payload.scope == "private" and (payload.is_default or payload.category != "general"):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="私有知识库不能设置公共分类或默认继承")
    # 素材库走"按视频类型路由"检索；若勾默认继承会被 retrieve_knowledge 无条件注入
    # 所有检索（含手动选题/聊天），破坏类型隔离并挤占上下文预算
    if payload.category in MATERIAL_CATEGORIES and payload.is_default:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="素材库按视频类型自动路由，不支持默认继承",
        )
    knowledge_base = KnowledgeBase(
        agent_id=current_agent.id,
        name=payload.name.strip(),
        description=payload.description.strip(),
        scope=payload.scope,
        category=payload.category,
        is_default=payload.is_default,
    )
    db.add(knowledge_base)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="已有同名知识库",
        ) from exc
    await db.refresh(knowledge_base)
    return await _base_response(db, knowledge_base)


@router.get("/{knowledge_base_id}", response_model=KnowledgeBaseResponse)
async def get_knowledge_base(
    knowledge_base_id: int,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> KnowledgeBaseResponse:
    knowledge_base = await _get_owned_base(
        db,
        knowledge_base_id=knowledge_base_id,
        agent_id=current_agent.id,
    )
    return await _base_response(db, knowledge_base)


@router.patch("/{knowledge_base_id}", response_model=KnowledgeBaseResponse)
async def update_knowledge_base(
    knowledge_base_id: int,
    payload: KnowledgeBaseUpdateRequest,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> KnowledgeBaseResponse:
    knowledge_base = await _get_owned_base(
        db,
        knowledge_base_id=knowledge_base_id,
        agent_id=current_agent.id,
    )
    if payload.name is not None:
        knowledge_base.name = payload.name.strip()
    if payload.description is not None:
        knowledge_base.description = payload.description.strip()
    if payload.category is not None:
        if knowledge_base.scope != "global" or not current_agent.is_admin:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="仅管理员可修改公共知识库分类")
        knowledge_base.category = payload.category
    if payload.is_default is not None:
        if knowledge_base.scope != "global" or not current_agent.is_admin:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="仅管理员可修改默认继承")
        knowledge_base.is_default = payload.is_default
    if knowledge_base.category in MATERIAL_CATEGORIES and knowledge_base.is_default:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="素材库按视频类型自动路由，不支持默认继承",
        )
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="已有同名知识库",
        ) from exc
    await db.refresh(knowledge_base)
    return await _base_response(db, knowledge_base)


@router.delete("/{knowledge_base_id}", response_model=MessageResponse)
async def delete_knowledge_base(
    knowledge_base_id: int,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> MessageResponse:
    knowledge_base = await _get_owned_base(
        db,
        knowledge_base_id=knowledge_base_id,
        agent_id=current_agent.id,
    )
    await db.execute(
        delete(KnowledgeChunk).where(
            KnowledgeChunk.knowledge_base_id == knowledge_base.id,
            KnowledgeChunk.agent_id == current_agent.id,
        )
    )
    await db.execute(
        delete(KnowledgeDocument).where(
            KnowledgeDocument.knowledge_base_id == knowledge_base.id,
            KnowledgeDocument.agent_id == current_agent.id,
        )
    )
    await db.delete(knowledge_base)
    await db.commit()
    return MessageResponse(message="知识库已删除")


@router.get(
    "/{knowledge_base_id}/documents",
    response_model=KnowledgeDocumentListResponse,
)
async def list_knowledge_documents(
    knowledge_base_id: int,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> KnowledgeDocumentListResponse:
    await _get_owned_base(
        db,
        knowledge_base_id=knowledge_base_id,
        agent_id=current_agent.id,
    )
    documents = (
        await db.scalars(
            select(KnowledgeDocument)
            .where(
                KnowledgeDocument.knowledge_base_id == knowledge_base_id,
                KnowledgeDocument.agent_id == current_agent.id,
            )
            .order_by(KnowledgeDocument.updated_at.desc())
        )
    ).all()
    return KnowledgeDocumentListResponse(items=list(documents), total=len(documents))


@router.post(
    "/{knowledge_base_id}/documents",
    response_model=KnowledgeDocumentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_knowledge_document(
    knowledge_base_id: int,
    payload: KnowledgeDocumentCreateRequest,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> KnowledgeDocument:
    knowledge_base = await _get_owned_base(
        db,
        knowledge_base_id=knowledge_base_id,
        agent_id=current_agent.id,
    )
    content = payload.content.strip()
    document = KnowledgeDocument(
        knowledge_base_id=knowledge_base.id,
        agent_id=current_agent.id,
        title=payload.title.strip(),
        source_type=payload.source_type,
        source_label=payload.source_label.strip(),
        content=content,
        status="processing",
        char_count=len(content),
    )
    db.add(document)
    await db.flush()
    await _replace_chunks(db, document)
    _bump_knowledge_revision(knowledge_base)
    await db.commit()
    await db.refresh(document)
    return document


@router.post(
    "/{knowledge_base_id}/documents/upload",
    response_model=KnowledgeDocumentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_knowledge_document(
    knowledge_base_id: int,
    current_agent: CurrentAgent,
    db: DatabaseSession,
    file: UploadFile = File(...),
    title: str = Form(default=""),
) -> KnowledgeDocument:
    knowledge_base = await _get_owned_base(
        db,
        knowledge_base_id=knowledge_base_id,
        agent_id=current_agent.id,
    )
    filename = Path(file.filename or "uploaded-document").name
    suffix = Path(filename).suffix.lower()
    if suffix not in {".pdf", ".txt", ".md"}:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="仅支持 PDF、TXT 和 Markdown 文件",
        )
    payload = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(payload) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="单个文件不能超过 10MB",
        )
    try:
        if suffix == ".pdf":
            content = extract_pdf_text(payload)
            source_type = "pdf_file"
        else:
            content = payload.decode("utf-8-sig").strip()
            source_type = "markdown_file" if suffix == ".md" else "text_file"
    except (UnicodeDecodeError, ValueError, OSError, PyPdfError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc) or "文件文字解析失败",
        ) from exc
    if not content:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="文件中没有可导入的文字",
        )
    if len(content) > 100_000:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="文件解析后的文字超过 10 万字，请拆分后上传",
        )

    document = KnowledgeDocument(
        knowledge_base_id=knowledge_base.id,
        agent_id=current_agent.id,
        title=(title.strip() or Path(filename).stem)[:200],
        source_type=source_type,
        source_label=filename[:500],
        content=content,
        status="processing",
        char_count=len(content),
    )
    db.add(document)
    await db.flush()
    await _replace_chunks(db, document)
    _bump_knowledge_revision(knowledge_base)
    await db.commit()
    await db.refresh(document)
    return document


@router.get(
    "/{knowledge_base_id}/documents/{document_id}",
    response_model=KnowledgeDocumentResponse,
)
async def get_knowledge_document(
    knowledge_base_id: int,
    document_id: int,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> KnowledgeDocument:
    await _get_owned_base(
        db,
        knowledge_base_id=knowledge_base_id,
        agent_id=current_agent.id,
    )
    return await _get_owned_document(
        db,
        knowledge_base_id=knowledge_base_id,
        document_id=document_id,
        agent_id=current_agent.id,
    )


@router.patch(
    "/{knowledge_base_id}/documents/{document_id}",
    response_model=KnowledgeDocumentResponse,
)
async def update_knowledge_document(
    knowledge_base_id: int,
    document_id: int,
    payload: KnowledgeDocumentUpdateRequest,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> KnowledgeDocument:
    knowledge_base = await _get_owned_base(
        db,
        knowledge_base_id=knowledge_base_id,
        agent_id=current_agent.id,
    )
    document = await _get_owned_document(
        db,
        knowledge_base_id=knowledge_base_id,
        document_id=document_id,
        agent_id=current_agent.id,
    )
    if payload.title is not None:
        document.title = payload.title.strip()
    if payload.source_label is not None:
        document.source_label = payload.source_label.strip()
    if payload.content is not None:
        document.content = payload.content.strip()
        document.status = "processing"
        await _replace_chunks(db, document)
    _bump_knowledge_revision(knowledge_base)
    await db.commit()
    await db.refresh(document)
    return document


@router.delete(
    "/{knowledge_base_id}/documents/{document_id}",
    response_model=MessageResponse,
)
async def delete_knowledge_document(
    knowledge_base_id: int,
    document_id: int,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> MessageResponse:
    knowledge_base = await _get_owned_base(
        db,
        knowledge_base_id=knowledge_base_id,
        agent_id=current_agent.id,
    )
    document = await _get_owned_document(
        db,
        knowledge_base_id=knowledge_base_id,
        document_id=document_id,
        agent_id=current_agent.id,
    )
    await db.execute(
        delete(KnowledgeChunk).where(
            KnowledgeChunk.knowledge_document_id == document.id,
            KnowledgeChunk.agent_id == current_agent.id,
        )
    )
    await db.delete(document)
    _bump_knowledge_revision(knowledge_base)
    await db.commit()
    return MessageResponse(message="知识资料已删除")
