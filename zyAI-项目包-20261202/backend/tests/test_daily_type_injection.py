from app.config import settings
from app.database import SessionLocal
from app.models import Topic
from app.services.daily_topics import DAILY_MATRIX, spec_for_video_type
from tests.conftest import register_user


def test_every_daily_type_has_goal_and_narrative():
    assert len(DAILY_MATRIX) == 7
    for weekday, spec in DAILY_MATRIX.items():
        assert spec.weekday == weekday
        assert spec.goal and len(spec.goal) >= 4
        # 叙事规范要点明开头钩子与落点，长度足够指导生成
        assert len(spec.narrative) >= 40, f"{spec.name} 缺少叙事规范"


def test_spec_for_video_type_roundtrip_and_unknown():
    for spec in DAILY_MATRIX.values():
        assert spec_for_video_type(spec.name) is spec
    assert spec_for_video_type("不存在的类型") is None
    assert spec_for_video_type("") is None
    assert spec_for_video_type(None) is None


class SpyProvider:
    mode = "mock"

    def __init__(self):
        self.chat_messages: list[str] = []

    async def stream_chat(self, topic_title, message, history, knowledge_context="", compliance_context=""):
        self.chat_messages.append(message)
        yield "成稿内容"

    async def generate_plan(self, topic_title, message, history, knowledge_context="", compliance_context=""):
        raise AssertionError("本测试不应走结构化方案分支")


async def create_topic(client, monkeypatch, phone: str, video_type: str | None) -> tuple[int, dict]:
    monkeypatch.setattr(settings, "admin_phones", "")
    user = await register_user(client, phone, nickname="类型注入测试")
    headers = {"Authorization": f"Bearer {user['access_token']}"}
    async with SessionLocal() as db:
        from app.models import Agent

        agent = await db.get(Agent, user["user"]["id"])
        topic = Topic(
            agent_id=agent.id,
            title="孩子厌学不是懒，是没找到成就感",
            source="daily" if video_type else "manual",
            raw_input="2026-12-07 痛点型短视频｜让客户发现问题" if video_type else "手动选题",
            status="draft",
            video_type=video_type,
            knowledge_base_ids_json=[],
            knowledge_usage_json={},
        )
        db.add(topic)
        await db.commit()
        await db.refresh(topic)
        return topic.id, headers


def install_chat_double(monkeypatch):
    from app.services.knowledge import ComplianceContextResult, RetrievalResult

    captured: dict = {}

    async def fake_retrieve_knowledge(db, *, agent_id, knowledge_base_ids, query):
        captured["query"] = query
        return RetrievalResult(
            context="",
            usage={
                "generation_id": "g-1",
                "status": "completed",
                "retrieval_mode": "keyword_only",
                "used_fragment_count": 0,
                "selected_base_count": 0,
                "selected_bases": [],
                "matched_document_count": 0,
                "matched_fragment_count": 0,
                "used_base_count": 0,
                "used_document_count": 0,
                "fragments": [],
            },
        )

    async def fake_compliance(db):
        return ComplianceContextResult(context="", knowledge_base_count=0, document_count=0)

    async def fake_generation_model(db):
        return "mock", "mock-model", ""

    provider = SpyProvider()
    monkeypatch.setattr("app.api.routes.topics.retrieve_knowledge", fake_retrieve_knowledge)
    monkeypatch.setattr("app.api.routes.topics.retrieve_compliance_context", fake_compliance)
    monkeypatch.setattr("app.api.routes.topics.get_generation_model", fake_generation_model)
    monkeypatch.setattr("app.api.routes.topics.get_llm_provider", lambda *args, **kwargs: provider)
    return provider, captured


async def test_daily_topic_chat_carries_video_type(client, monkeypatch):
    topic_id, headers = await create_topic(client, monkeypatch, "13800000641", "痛点型短视频")
    provider, captured = install_chat_double(monkeypatch)

    response = await client.post(
        f"/api/v1/topics/{topic_id}/chat",
        json={"message": "写一条45秒口播"},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    # ① 检索 query 带上类型词（让 RAG 召回知识库里的类型规范）
    assert "痛点型短视频｜让客户发现问题" in captured["query"]
    assert "写一条45秒口播" in captured["query"]
    # ② 发给模型的 message 显式声明类型 + 叙事要求，用户原文仍在
    sent = provider.chat_messages[0]
    assert "【本条视频类型：痛点型短视频（目标：让客户发现问题）】" in sent
    assert "该类型叙事要求：" in sent
    assert sent.endswith("写一条45秒口播")


async def test_manual_topic_chat_unchanged(client, monkeypatch):
    topic_id, headers = await create_topic(client, monkeypatch, "13800000642", None)
    provider, captured = install_chat_double(monkeypatch)

    response = await client.post(
        f"/api/v1/topics/{topic_id}/chat",
        json={"message": "写一条45秒口播"},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    assert captured["query"] == "孩子厌学不是懒，是没找到成就感\n写一条45秒口播"
    assert provider.chat_messages[0] == "写一条45秒口播"


async def test_stored_history_keeps_original_user_text(client, monkeypatch):
    topic_id, headers = await create_topic(client, monkeypatch, "13800000643", "案例型短视频")
    install_chat_double(monkeypatch)

    response = await client.post(
        f"/api/v1/topics/{topic_id}/chat",
        json={"message": "写一条45秒口播"},
        headers=headers,
    )
    assert response.status_code == 200
    from sqlalchemy import select

    from app.models import Conversation

    async with SessionLocal() as db:
        rows = (await db.scalars(select(Conversation))).all()
    target = [c for c in rows if c.topic_id == topic_id]
    assert target, "会话应已保存"
    user_msgs = [m for m in target[0].messages_json if m.get("role") == "user"]
    assert user_msgs[-1]["content"] == "写一条45秒口播"  # 注入只影响模型调用，不污染历史
