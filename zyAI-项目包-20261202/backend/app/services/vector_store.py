from __future__ import annotations

import asyncio
import threading
from dataclasses import dataclass
from typing import Any, Sequence

from app.config import settings


class VectorStoreUnavailable(RuntimeError):
    """Milvus 不可用：未配置、连接失败、维度不符或操作超时。上层必须捕获并降级。"""


@dataclass(slots=True)
class VectorHit:
    chunk_id: int
    score: float


@dataclass(slots=True)
class VectorRow:
    chunk_id: int
    agent_id: int
    knowledge_base_id: int
    knowledge_document_id: int
    chunk_index: int
    source: str
    title: str
    content: str
    embedding: list[float]


# pymilvus MilvusClient 是同步 gRPC 客户端且线程安全；这里按 uri 缓存实例，
# 全部阻塞调用通过 asyncio.to_thread 收敛在本模块内，对外只暴露 async 接口。
_CLIENTS: dict[str, Any] = {}
_CLIENT_LOCK = threading.Lock()

_INSERT_BATCH = 500


def _get_client():
    uri = settings.milvus_uri
    if not uri:
        raise VectorStoreUnavailable("MILVUS_URI 未配置，向量路径关闭")
    with _CLIENT_LOCK:
        client = _CLIENTS.get(uri)
        if client is None:
            try:
                from pymilvus import MilvusClient
            except ImportError as exc:  # pragma: no cover
                raise VectorStoreUnavailable("pymilvus 未安装") from exc
            client = MilvusClient(
                uri=uri,
                token=settings.milvus_token or None,
                timeout=settings.milvus_timeout,
            )
            _CLIENTS[uri] = client
        return client


def _collection() -> str:
    return settings.milvus_collection or "knowledge_chunks"


def _ensure_collection_sync() -> None:
    from pymilvus import DataType

    client = _get_client()
    name = _collection()
    if client.has_collection(name):
        info = client.describe_collection(name)
        for field in info.get("fields", []) or []:
            if field.get("name") == "embedding":
                dim = int((field.get("params") or {}).get("dim") or 0)
                if dim != settings.embedding_dimensions:
                    raise VectorStoreUnavailable(
                        f"collection {name} 向量维度 {dim} 与当前 EMBEDDING_DIMENSIONS="
                        f"{settings.embedding_dimensions} 不一致：换模型/维度必须换 MILVUS_COLLECTION 并全量重建"
                    )
        return
    schema = client.create_schema(auto_id=False, enable_dynamic_field=False)
    schema.add_field("chunk_id", DataType.VARCHAR, is_primary=True, max_length=64)
    schema.add_field("agent_id", DataType.INT64)
    schema.add_field("kb_id", DataType.INT64)
    schema.add_field("document_id", DataType.INT64)
    schema.add_field("chunk_index", DataType.INT64)
    schema.add_field("source", DataType.VARCHAR, max_length=64)
    schema.add_field("title", DataType.VARCHAR, max_length=1024)
    # Milvus VARCHAR max_length 按字节计；chunk ≤900 汉字约 2700 字节，留 8192 冗余
    schema.add_field("content", DataType.VARCHAR, max_length=8192)
    schema.add_field("embedding", DataType.FLOAT_VECTOR, dim=settings.embedding_dimensions)
    index_params = client.prepare_index_params()
    index_params.add_index(
        field_name="embedding",
        index_type="HNSW",
        metric_type="COSINE",
        params={"M": 16, "efConstruction": 200},
    )
    for scalar_field in ("kb_id", "document_id", "agent_id"):
        index_params.add_index(field_name=scalar_field, index_type="INVERTED")
    client.create_collection(name, schema=schema, index_params=index_params)


def _to_entity(row: VectorRow) -> dict[str, Any]:
    return {
        "chunk_id": str(row.chunk_id),
        "agent_id": row.agent_id,
        "kb_id": row.knowledge_base_id,
        "document_id": row.knowledge_document_id,
        "chunk_index": row.chunk_index,
        "source": row.source[:21],
        "title": row.title[:300],
        # 冗余存正文便于调试对账；检索结果一律回表 PG 取权威内容
        "content": row.content[:2500],
        "embedding": row.embedding,
    }


def _delete_documents_sync(document_ids: Sequence[int]) -> None:
    if not document_ids:
        return
    client = _get_client()
    _ensure_collection_sync()
    client.delete(
        collection_name=_collection(),
        filter=f"document_id in [{','.join(str(int(item)) for item in document_ids)}]",
    )


def _insert_sync(rows: Sequence[VectorRow]) -> None:
    client = _get_client()
    for start in range(0, len(rows), _INSERT_BATCH):
        client.insert(
            collection_name=_collection(),
            data=[_to_entity(row) for row in rows[start : start + _INSERT_BATCH]],
        )


def _search_sync(
    query_vector: list[float], *, agent_id: int, kb_ids: Sequence[int], limit: int
) -> list[VectorHit]:
    """向量路过滤只按 kb_id：归属已由调用方 validate_owned_knowledge_bases（自己的库 ∪
    global 库）过滤 kb_ids 保证，PG 回表再校验一次（knowledge.py）。
    不能再按 agent_id 过滤——全局库 chunk 的 agent_id 恒为库主，会让其他用户对
    admin 维护的全局库（乐享企业库/素材库）向量命中恒 0。agent_id 参数保留供日志对账。"""
    if not kb_ids:
        return []
    client = _get_client()
    _ensure_collection_sync()
    filter_expr = f"kb_id in [{','.join(str(int(k)) for k in kb_ids)}]"
    results = client.search(
        collection_name=_collection(),
        data=[query_vector],
        filter=filter_expr,
        limit=limit,
        output_fields=["chunk_id"],
        search_params={"metric_type": "COSINE", "params": {"ef": 64}},
        consistency_level="Eventually",
        timeout=settings.milvus_timeout,
    )
    hits: list[VectorHit] = []
    for group in results or []:
        for hit in group or []:
            entity = hit.get("entity") or {}
            raw_id = entity.get("chunk_id") or hit.get("id")
            try:
                chunk_id = int(str(raw_id))
            except (TypeError, ValueError):
                continue
            hits.append(VectorHit(chunk_id=chunk_id, score=float(hit.get("distance") or 0.0)))
    return hits


def _count_sync(kb_id: int) -> int:
    client = _get_client()
    _ensure_collection_sync()
    try:
        rows = client.query(
            collection_name=_collection(),
            filter=f"kb_id == {int(kb_id)}",
            output_fields=["count(*)"],
        )
        if rows:
            return int(rows[0].get("count(*)") or 0)
    except Exception:
        pass
    rows = client.query(
        collection_name=_collection(),
        filter=f"kb_id == {int(kb_id)}",
        output_fields=["chunk_id"],
        limit=16384,
    )
    return len(rows or [])


async def ensure_collection() -> None:
    await asyncio.to_thread(_ensure_collection_sync)


async def upsert_document_vectors(rows: list[VectorRow]) -> int:
    """删旧插新（不用 Milvus upsert：compaction 前同 PK 新旧并存、非原子）。"""
    if not rows:
        return 0
    document_ids = sorted({row.knowledge_document_id for row in rows})

    def _run() -> None:
        _delete_documents_sync(document_ids)
        _insert_sync(rows)

    await asyncio.to_thread(_run)
    return len(rows)


async def delete_document_vectors(document_ids: Sequence[int]) -> None:
    await asyncio.to_thread(_delete_documents_sync, list(document_ids))


async def delete_kb_vectors(kb_id: int) -> None:
    def _run() -> None:
        client = _get_client()
        _ensure_collection_sync()
        client.delete(collection_name=_collection(), filter=f"kb_id == {int(kb_id)}")

    await asyncio.to_thread(_run)


async def search_vectors(
    query_vector: list[float], *, agent_id: int, kb_ids: Sequence[int], limit: int
) -> list[VectorHit]:
    return await asyncio.to_thread(
        _search_sync, query_vector, agent_id=agent_id, kb_ids=kb_ids, limit=limit
    )


async def count_vectors(kb_id: int) -> int:
    return await asyncio.to_thread(_count_sync, kb_id)
