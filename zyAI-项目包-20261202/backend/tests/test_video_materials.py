from datetime import date

from sqlalchemy import select

from app.config import settings
from app.database import SessionLocal
from app.models import KnowledgeBase, KnowledgeDocument, Topic
from app.services.daily_topics import generate_daily_topics_for_agent
from app.services.knowledge import rebuild_chunks
from app.services.video_materials import (
    VIDEO_TYPE_MATERIAL_CATEGORIES,
    resolve_material_kb_ids,
)
from tests.conftest import register_user


def _phone(request, suffix: str) -> str:
    return f"13897{abs(hash((request.node.name, suffix))) % 1000000:06d}"


async def _add_base(agent_id: int, name: str, *, category: str, scope: str = "global", status: str = "active") -> int:
    async with SessionLocal() as db:
        base = KnowledgeBase(
            agent_id=agent_id, name=name, scope=scope, category=category, status=status
        )
        db.add(base)
        await db.commit()
        return base.id


async def test_resolver_maps_every_daily_type(client, request):
    agent_id = (await register_user(client, _phone(request, "r")))["user"]["id"]
    ids = {}
    for category in VIDEO_TYPE_MATERIAL_CATEGORIES.values():
        for item in category:
            if item not in ids:
                ids[item] = await _add_base(agent_id, f"素材库-{item}", category=item)

    async with SessionLocal() as db:
        for video_type, categories in VIDEO_TYPE_MATERIAL_CATEGORIES.items():
            resolved = set(await resolve_material_kb_ids(db, video_type))
            # 共享测试库可能有其他用例同分类全局库：断言"本用例建的都在"即可
            assert {ids[category] for category in categories} <= resolved, video_type

        assert await resolve_material_kb_ids(db, None) == []
        assert await resolve_material_kb_ids(db, "") == []
        assert await resolve_material_kb_ids(db, "自由选题") == []


async def test_resolver_excludes_inactive_and_private(client, request):
    agent_id = (await register_user(client, _phone(request, "x")))["user"]["id"]
    good = await _add_base(agent_id, "有效趋势库", category="trend")
    inactive = await _add_base(agent_id, "停用趋势库", category="trend", status="inactive")
    private = await _add_base(agent_id, "私有趋势库", category="trend", scope="private")

    async with SessionLocal() as db:
        resolved = await resolve_material_kb_ids(db, "趋势型短视频")
    # 共享测试库可能有其他用例的 global trend 库：断言"包含有效、排除停用与私有"
    assert good in resolved
    assert inactive not in resolved
    assert private not in resolved


async def test_daily_generation_routes_to_case_library(client, request):
    agent_id = (await register_user(client, _phone(request, "d")))["user"]["id"]
    case_base_id = await _add_base(agent_id, "周四案例库", category="case")
    task_date = date(2026, 12, 3)  # 周四 → 案例型

    async with SessionLocal() as db:
        await generate_daily_topics_for_agent(db, agent_id, task_date=task_date)

    async with SessionLocal() as db:
        topics = list(
            await db.scalars(
                select(Topic).where(Topic.agent_id == agent_id, Topic.task_date == task_date)
            )
        )
    assert topics, "周四应生成日更选题"
    for topic in topics:
        assert case_base_id in topic.knowledge_base_ids_json
        selected = {item["id"] for item in topic.knowledge_usage_json.get("selected_bases", [])}
        assert case_base_id in selected


async def test_chat_merges_material_bases_without_rewriting_topic(client, request, monkeypatch):
    user = await register_user(client, _phone(request, "c"))
    headers = {"Authorization": f"Bearer {user['access_token']}"}
    agent_id = user["user"]["id"]
    trend_base_id = await _add_base(agent_id, "聊天趋势库", category="trend")

    async with SessionLocal() as db:
        topic = Topic(
            agent_id=agent_id,
            title="AI岗位机会观察",
            source="daily",
            raw_input="2026年12月8日 趋势型短视频｜让客户看到机会",
            status="draft",
            video_type="趋势型短视频",
            knowledge_base_ids_json=[],
            candidates_json=[],
        )
        db.add(topic)
        await db.flush()
        document = KnowledgeDocument(
            knowledge_base_id=trend_base_id,
            agent_id=agent_id,
            title="岗位趋势",
            content="今年AI训练师与数据标注岗位需求明显上升，适合转行人群。",
            status="ready",
        )
        db.add(document)
        await rebuild_chunks(db, document)
        await db.commit()
        topic_id = topic.id

    response = await client.post(
        f"/api/v1/topics/{topic_id}/chat",
        json={"message": "聊聊AI训练师的机会", "generation_type": "chat"},
        headers=headers,
    )
    assert response.status_code == 200, response.text

    async with SessionLocal() as db:
        topic = await db.get(Topic, topic_id)
        # 不回写用户勾选列表（溯源语义保持）
        assert topic.knowledge_base_ids_json == []
        selected = {item["id"] for item in topic.knowledge_usage_json.get("selected_bases", [])}
        assert trend_base_id in selected
        titles = {
            fragment["document_title"] for fragment in topic.knowledge_usage_json.get("fragments", [])
        }
        assert "岗位趋势" in titles


async def test_manual_topic_without_video_type_unchanged(client, request):
    user = await register_user(client, _phone(request, "m"))
    headers = {"Authorization": f"Bearer {user['access_token']}"}
    await _add_base(user["user"]["id"], "无关认知库", category="cognition")

    created = await client.post(
        "/api/v1/topics",
        json={"raw_input": "介绍人工智能视觉设计职业", "source": "manual"},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    async with SessionLocal() as db:
        topic = await db.get(Topic, created.json()["id"])
        # 手动选题没有 video_type：不应混入任何素材库路由结果
        assert topic.video_type in (None, "")


async def test_material_base_api_guard(client, request):
    phone = _phone(request, "g")
    original = settings.admin_phones
    settings.admin_phones = phone
    try:
        admin = await register_user(client, phone, nickname="素材库管理员")
        headers = {"Authorization": f"Bearer {admin['access_token']}"}

        ok = await client.post(
            "/api/v1/knowledge-bases",
            json={"name": "客户痛点库", "scope": "global", "category": "pain_point"},
            headers=headers,
        )
        assert ok.status_code == 201, ok.text

        default_conflict = await client.post(
            "/api/v1/knowledge-bases",
            json={
                "name": "误设默认的痛点库",
                "scope": "global",
                "category": "pain_point",
                "is_default": True,
            },
            headers=headers,
        )
        assert default_conflict.status_code == 422
        assert "默认继承" in default_conflict.json()["detail"]

        private_conflict = await client.post(
            "/api/v1/knowledge-bases",
            json={"name": "私有痛点库", "scope": "private", "category": "pain_point"},
            headers=headers,
        )
        assert private_conflict.status_code == 422

        base_id = ok.json()["id"]
        patch_bad = await client.patch(
            f"/api/v1/knowledge-bases/{base_id}",
            json={"is_default": True},
            headers=headers,
        )
        assert patch_bad.status_code == 422
    finally:
        settings.admin_phones = original
