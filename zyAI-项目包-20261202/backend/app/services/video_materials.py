"""素材库按视频类型路由检索 + 评论/私信一键入痛点库。

依据知识库文档《先霆教育短直联动获客文案智能体 System Prompt V3.0》：
- 第六部分：五大核心素材库（客户痛点库/就业认知库/行业趋势库/学生案例库/品牌实力库）；
- 第八部分：七种文案生成模型（痛点/认知/趋势/案例/专业/实力/方案），每库标注主要服务模型；
- 第十七部分：检索优先级（按文案类型确定所需证据）；
- 第二十部分：七天循环（周几→视频类型，见 daily_topics.DAILY_MATRIX）。
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import Comment, DirectMessage, KnowledgeBase, KnowledgeDocument
from app.services.knowledge import rebuild_chunks, vectorize_document


# category 值对应 schemas.KnowledgeBaseCategory 中的五个素材库分类
MATERIAL_CATEGORY_LABELS: dict[str, str] = {
    "pain_point": "客户痛点库",
    "cognition": "就业认知库",
    "trend": "行业趋势库",
    "case": "学生案例库",
    "brand": "品牌实力库",
}

MATERIAL_CATEGORIES: frozenset[str] = frozenset(MATERIAL_CATEGORY_LABELS)

# 键为 daily_topics.DAILY_MATRIX 的完整类型名（= Topic.video_type 存储值）
VIDEO_TYPE_MATERIAL_CATEGORIES: dict[str, tuple[str, ...]] = {
    "痛点型短视频": ("pain_point",),
    "认知型短视频": ("cognition",),
    "趋势型短视频": ("trend",),
    "案例型短视频": ("case",),
    "专业型短视频": ("cognition", "brand"),
    "实力型短视频": ("brand",),
    "方案型短视频": ("pain_point",),
}


async def resolve_material_kb_ids(db: AsyncSession, video_type: str | None) -> list[int]:
    """按视频类型解析对应素材库 id（scope=global + 类别匹配 + active）。

    未知类型/无类型返回 []，调用方行为与路由功能上线前完全一致；
    空库照常返回（检索自然为空），绝不因 admin 未建库阻塞出题/聊天。
    """
    categories = VIDEO_TYPE_MATERIAL_CATEGORIES.get(video_type or "")
    if not categories:
        return []
    return list(
        await db.scalars(
            select(KnowledgeBase.id)
            .where(
                KnowledgeBase.scope == "global",
                KnowledgeBase.category.in_(categories),
                KnowledgeBase.status == "active",
            )
            .order_by(KnowledgeBase.category.asc(), KnowledgeBase.id.asc())
        )
    )


async def find_global_material_base(db: AsyncSession, category: str) -> KnowledgeBase | None:
    """定位某分类的全局素材库（谓词形状对齐 topic_performance._target_knowledge_base）。"""
    return await db.scalar(
        select(KnowledgeBase)
        .where(
            KnowledgeBase.scope == "global",
            KnowledgeBase.category == category,
            KnowledgeBase.status == "active",
        )
        .order_by(KnowledgeBase.is_default.desc(), KnowledgeBase.id.asc())
        .limit(1)
    )


PAIN_POINT_MISSING_DETAIL = "痛点库尚未配置，请联系管理员创建分类为「客户痛点库」的公共知识库"


async def find_pain_point_document(
    db: AsyncSession, *, kind: str, source_id: int
) -> KnowledgeDocument | None:
    return await db.scalar(
        select(KnowledgeDocument).where(
            KnowledgeDocument.external_source == kind,
            KnowledgeDocument.external_id == str(source_id),
        )
    )


async def import_interaction_as_pain_point(
    db: AsyncSession,
    *,
    kind: str,
    source_obj: Comment | DirectMessage,
) -> tuple[KnowledgeDocument, bool]:
    """把一条评论/私信存为客户痛点素材（写入 pain_point 全局库）。

    返回 (document, created)；重复入库幂等（借 uq_knowledge_documents_external）。
    文档 agent_id 必须取 base.agent_id：chunk 删重建谓词带 document.agent_id，
    用操作用户的 id 会导致旧片段删不掉（先例：topic_performance.sync_high_frequency_document）。
    """
    base = await find_global_material_base(db, "pain_point")
    if base is None:
        raise LookupError(PAIN_POINT_MISSING_DETAIL)

    external_id = str(source_obj.id)
    existing = await find_pain_point_document(db, kind=kind, source_id=source_obj.id)
    if existing is not None:
        return existing, False

    if isinstance(source_obj, Comment):
        sentiment = getattr(source_obj, "sentiment", "") or ""
        title = (
            f"[客户痛点] {source_obj.platform}｜{sentiment}"
            if sentiment
            else f"[客户痛点] {source_obj.platform}"
        )
    else:
        title = f"[客户痛点] {source_obj.platform}"
    user_name = getattr(source_obj, "platform_user_name", "") or ""
    document = KnowledgeDocument(
        knowledge_base_id=base.id,
        agent_id=base.agent_id,
        title=title[:200],
        source_type="text",
        source_label=f"{kind}:{external_id} user:{user_name}"[:500],
        content=str(source_obj.content).strip(),
        status="ready",
        external_source=kind,
        external_id=external_id,
    )
    try:
        async with db.begin_nested():
            db.add(document)
            await rebuild_chunks(db, document)
            base.revision += 1
    except IntegrityError:  # 并发重复入库
        raced = await find_pain_point_document(db, kind=kind, source_id=source_obj.id)
        if raced is None:
            raise
        return raced, False

    if settings.vector_ready:
        try:
            await vectorize_document(db, document)
        except Exception:  # best-effort：关键词路对 global 已放行，向量失败不影响可用性
            pass
    return document, True
