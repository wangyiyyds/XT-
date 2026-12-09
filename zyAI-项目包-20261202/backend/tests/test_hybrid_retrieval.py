from sqlalchemy import select

from app.config import settings
from app.database import SessionLocal
from app.models import KnowledgeChunk
from app.services.knowledge import retrieve_knowledge
from app.services.vector_store import VectorHit
from tests.conftest import register_user


async def setup_knowledge(client, monkeypatch, phone: str) -> tuple[int, int, dict[str, int]]:
    monkeypatch.setattr(settings, "admin_phones", phone)
    user = await register_user(client, phone, nickname="检索测试管理员")
    headers = {"Authorization": f"Bearer {user['access_token']}"}
    created = await client.post(
        "/api/v1/knowledge-bases",
        json={"name": "混合检索库", "scope": "private"},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    base_id = created.json()["id"]
    titles = {}
    for title, content in (
        ("产品事实", "星河引擎支持团队知识协作与内容方案生成，覆盖多渠道分发。"),
        ("计费说明", "按坐席订阅付费，年付享受折扣，试用期十四天。"),
    ):
        response = await client.post(
            f"/api/v1/knowledge-bases/{base_id}/documents",
            json={"title": title, "content": content},
            headers=headers,
        )
        assert response.status_code == 201, response.text
        titles[title] = response.json()["id"]
    async with SessionLocal() as db:
        chunk_ids = {}
        for label, document_id in titles.items():
            chunk_id = await db.scalar(
                select(KnowledgeChunk.id).where(
                    KnowledgeChunk.knowledge_document_id == document_id
                )
            )
            chunk_ids[label] = chunk_id
    return user["user"]["id"], base_id, chunk_ids


def enable_vector_path(monkeypatch):
    monkeypatch.setattr(settings, "milvus_uri", "http://milvus.invalid:19530")
    monkeypatch.setattr(settings, "embedding_provider", "mock")


async def fake_embed(texts, *, text_type="document"):
    return [[0.1, 0.2, 0.3, 0.4] for _ in texts]


async def test_vector_hit_merges_via_rrf(client, monkeypatch):
    agent_id, base_id, chunk_ids = await setup_knowledge(client, monkeypatch, "13800000621")
    enable_vector_path(monkeypatch)
    monkeypatch.setattr("app.services.embeddings.embed_texts", fake_embed)

    async def fake_search(query_vector, *, agent_id, kb_ids, limit):
        return [VectorHit(chunk_id=chunk_ids["计费说明"], score=0.93)]

    monkeypatch.setattr("app.services.vector_store.search_vectors", fake_search)

    async with SessionLocal() as db:
        result = await retrieve_knowledge(
            db, agent_id=agent_id, knowledge_base_ids=[base_id], query="星河引擎"
        )
    usage = result.usage
    assert usage["retrieval_mode"] == "hybrid"
    assert usage["vector_available"] is True
    assert usage["vector_candidate_count"] == 1
    assert usage["used_fragment_count"] >= 2  # 关键词命中 + 向量命中都进入结果
    titles = {fragment["document_title"] for fragment in usage["fragments"]}
    assert "计费说明" in titles
    assert "产品事实" in titles


async def test_stale_vector_id_dropped_by_pg_rejoin(client, monkeypatch):
    agent_id, base_id, _ = await setup_knowledge(client, monkeypatch, "13800000622")
    enable_vector_path(monkeypatch)
    monkeypatch.setattr("app.services.embeddings.embed_texts", fake_embed)

    async def fake_search(query_vector, *, agent_id, kb_ids, limit):
        return [VectorHit(chunk_id=999_999, score=0.99)]  # PG 中已不存在的陈旧向量

    monkeypatch.setattr("app.services.vector_store.search_vectors", fake_search)

    async with SessionLocal() as db:
        result = await retrieve_knowledge(
            db, agent_id=agent_id, knowledge_base_ids=[base_id], query="星河引擎"
        )
    usage = result.usage
    assert usage["vector_available"] is True
    assert usage["vector_candidate_count"] == 0  # 回表后全部丢弃
    assert usage["retrieval_mode"] == "keyword_only"  # 关键词路仍在
    assert any(fragment["document_title"] == "产品事实" for fragment in usage["fragments"])


async def test_milvus_failure_degrades_to_keyword(client, monkeypatch):
    agent_id, base_id, _ = await setup_knowledge(client, monkeypatch, "13800000623")
    enable_vector_path(monkeypatch)
    monkeypatch.setattr("app.services.embeddings.embed_texts", fake_embed)

    async def boom(query_vector, *, agent_id, kb_ids, limit):
        raise TimeoutError("milvus unavailable")

    monkeypatch.setattr("app.services.vector_store.search_vectors", boom)

    async with SessionLocal() as db:
        result = await retrieve_knowledge(
            db, agent_id=agent_id, knowledge_base_ids=[base_id], query="星河引擎"
        )
    usage = result.usage
    assert usage["vector_available"] is False
    assert usage["vector_reason"] == "TimeoutError"
    assert usage["retrieval_mode"] == "keyword_only"
    assert usage["used_fragment_count"] >= 1


async def test_vector_disabled_without_milvus_uri(client, monkeypatch):
    agent_id, base_id, _ = await setup_knowledge(client, monkeypatch, "13800000624")
    monkeypatch.setattr(settings, "milvus_uri", "")

    async with SessionLocal() as db:
        result = await retrieve_knowledge(
            db, agent_id=agent_id, knowledge_base_ids=[base_id], query="星河引擎"
        )
    usage = result.usage
    assert usage["vector_available"] is False
    assert usage["vector_reason"] == "disabled"
    assert usage["retrieval_mode"] == "keyword_only"
    assert usage["used_fragment_count"] >= 1


async def test_usage_backward_compatible_keys(client, monkeypatch):
    agent_id, base_id, _ = await setup_knowledge(client, monkeypatch, "13800000625")
    monkeypatch.setattr(settings, "milvus_uri", "")

    async with SessionLocal() as db:
        result = await retrieve_knowledge(
            db, agent_id=agent_id, knowledge_base_ids=[base_id], query="星河引擎"
        )
    usage = result.usage
    # 原有 topics/测试消费的字段全部保留
    for key in (
        "generation_id",
        "status",
        "selected_base_count",
        "selected_bases",
        "matched_document_count",
        "matched_fragment_count",
        "used_base_count",
        "used_document_count",
        "used_fragment_count",
        "retrieval_mode",
        "fragments",
    ):
        assert key in usage
    fragment = usage["fragments"][0]
    assert {"chunk_id", "knowledge_base_id", "document_id", "document_title", "chunk_index"} <= set(
        fragment
    )


async def test_milvus_filter_has_no_agent_id_condition(monkeypatch):
    """回归：跨 agent 全局库命中 bug——Milvus filter 不得再按 chunk.agent_id 过滤。"""
    from app.services import vector_store

    captured: dict = {}

    class FakeClient:
        def search(self, **kwargs):
            captured.update(kwargs)
            return [[]]

    monkeypatch.setattr(vector_store, "_get_client", lambda: FakeClient())
    monkeypatch.setattr(vector_store, "_ensure_collection_sync", lambda: None)

    vector_store._search_sync([0.1, 0.2], agent_id=42, kb_ids=[7, 8], limit=3)
    assert captured["filter"] == "kb_id in [7,8]"
    assert "agent_id" not in captured["filter"]


async def test_global_base_vectors_reachable_by_other_agent(client, monkeypatch):
    monkeypatch.setattr(settings, "admin_phones", "13800000629")
    admin = await register_user(client, "13800000629", nickname="全局库主人")
    headers = {"Authorization": f"Bearer {admin['access_token']}"}
    created = await client.post(
        "/api/v1/knowledge-bases",
        json={"name": "全局企业资料", "scope": "global"},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    base_id = created.json()["id"]
    document = await client.post(
        f"/api/v1/knowledge-bases/{base_id}/documents",
        json={"title": "办学事实", "content": "先霆教育位于郑州，专注短视频与直播运营人才培养十二年。"},
        headers=headers,
    )
    assert document.status_code == 201, document.text
    async with SessionLocal() as db:
        chunk_id = await db.scalar(
            select(KnowledgeChunk.id).where(
                KnowledgeChunk.knowledge_document_id == document.json()["id"]
            )
        )

    normal = await register_user(client, "13800000630", nickname="普通用户")
    enable_vector_path(monkeypatch)
    monkeypatch.setattr("app.services.embeddings.embed_texts", fake_embed)

    seen: dict = {}

    async def fake_search(query_vector, *, agent_id, kb_ids, limit):
        seen["kb_ids"] = list(kb_ids)
        return [VectorHit(chunk_id=chunk_id, score=0.9)]

    monkeypatch.setattr("app.services.vector_store.search_vectors", fake_search)

    async with SessionLocal() as db:
        result = await retrieve_knowledge(
            db, agent_id=normal["user"]["id"], knowledge_base_ids=[base_id], query="郑州人才培养"
        )
    assert base_id in seen["kb_ids"]
    usage = result.usage
    # 修复语义：回表不再用 chunk.agent_id 排除他人全局库，向量候选必须存活
    assert usage["vector_candidate_count"] == 1
    assert "办学事实" in {fragment["document_title"] for fragment in usage["fragments"]}
