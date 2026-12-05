from sqlalchemy import delete, func, select

from app.config import settings
from app.database import SessionLocal
from app.models import (
    Conversation,
    KnowledgeBase,
    KnowledgeChunk,
    KnowledgeDocument,
    SystemParameter,
    Topic,
    TopicPerformance,
)
from tests.conftest import register_user


async def test_topic_performance_calculation_and_idempotent_knowledge_import(client):
    admin_phone = "13800000771"
    original_admin_phones = settings.admin_phones
    topic_id = None
    base_id = None
    settings.admin_phones = admin_phone
    try:
        admin = await register_user(client, admin_phone, nickname="表现数据管理员")
        headers = {"Authorization": f"Bearer {admin['access_token']}"}
        agent_id = admin["user"]["id"]

        async with SessionLocal() as db:
            topic = Topic(
                agent_id=agent_id,
                title="已经发布的测试内容",
                source="manual",
                raw_input="测试内容表现数据",
                status="completed",
                candidates_json=[{"title": "测试标题", "angle": "测试角度"}],
                knowledge_base_ids_json=[],
                knowledge_usage_json={},
            )
            db.add(topic)
            await db.flush()
            conversation = Conversation(
                topic_id=topic.id,
                agent_id=agent_id,
                messages_json=[
                    {"role": "user", "content": "生成一篇文案"},
                    {
                        "role": "assistant",
                        "content": "这是一篇实际发布并取得高播放表现的完整测试文案。",
                        "generation_type": "chat",
                    },
                ],
            )
            db.add(conversation)
            await db.commit()
            await db.refresh(topic)
            await db.refresh(conversation)
            topic_id = topic.id
            conversation_id = conversation.id

        score_only_qualified = await client.put(
            f"/api/v1/topics/{topic_id}/performance",
            json={
                "view_count": 50_000,
                "share_count": 0,
                "like_count": 0,
                "comment_count": 0,
                "private_message_count": 0,
                "conversation_id": conversation_id,
                "message_index": 1,
            },
            headers=headers,
        )
        assert score_only_qualified.status_code == 200, score_only_qualified.text
        assert score_only_qualified.json()["weighted_score"] == 50_000
        assert score_only_qualified.json()["qualified"] is True
        assert score_only_qualified.json()["knowledge_status"] == "imported"

        metrics_only_qualified = await client.put(
            f"/api/v1/topics/{topic_id}/performance",
            json={
                "view_count": 10_000,
                "share_count": 100,
                "like_count": 100,
                "comment_count": 80,
                "private_message_count": 5,
                "conversation_id": conversation_id,
                "message_index": 1,
            },
            headers=headers,
        )
        assert metrics_only_qualified.status_code == 200, metrics_only_qualified.text
        payload = metrics_only_qualified.json()
        assert payload["score_x10"] == 102_850
        assert payload["weighted_score"] == 10_285
        assert payload["qualified"] is True
        assert payload["knowledge_status"] == "imported"
        document_id = payload["knowledge_document_id"]
        base_id = payload["knowledge_base_id"]

        repeated = await client.put(
            f"/api/v1/topics/{topic_id}/performance",
            json={
                "view_count": 12_000,
                "share_count": 120,
                "like_count": 120,
                "comment_count": 90,
                "private_message_count": 6,
                "conversation_id": conversation_id,
                "message_index": 1,
            },
            headers=headers,
        )
        assert repeated.status_code == 200, repeated.text
        assert repeated.json()["knowledge_document_id"] == document_id

        listed = await client.get("/api/v1/topics", headers=headers)
        assert listed.status_code == 200, listed.text
        listed_topic = next(item for item in listed.json()["items"] if item["id"] == topic_id)
        assert listed_topic["performance"]["knowledge_status"] == "imported"

        async with SessionLocal() as db:
            performance = await db.scalar(
                select(TopicPerformance).where(TopicPerformance.topic_id == topic_id)
            )
            knowledge_base = await db.get(KnowledgeBase, base_id)
            document = await db.get(KnowledgeDocument, document_id)
            document_count = await db.scalar(
                select(func.count(KnowledgeDocument.id)).where(
                    KnowledgeDocument.knowledge_base_id == base_id,
                    KnowledgeDocument.title == "[高频文案] 已经发布的测试内容",
                )
            )
            chunk_count = await db.scalar(
                select(func.count(KnowledgeChunk.id)).where(
                    KnowledgeChunk.knowledge_document_id == document_id
                )
            )
            assert performance is not None
            assert knowledge_base is not None
            assert knowledge_base.scope == "global"
            assert knowledge_base.category == "high_frequency_copy"
            assert document is not None
            assert document.content == "这是一篇实际发布并取得高播放表现的完整测试文案。"
            assert document_count == 1
            assert chunk_count and chunk_count >= 1

        demoted = await client.put(
            f"/api/v1/topics/{topic_id}/performance",
            json={
                "view_count": 9_999,
                "share_count": 99,
                "like_count": 99,
                "comment_count": 79,
                "private_message_count": 0,
                "conversation_id": conversation_id,
                "message_index": 1,
            },
            headers=headers,
        )
        assert demoted.status_code == 200, demoted.text
        assert demoted.json()["qualified"] is False
        assert demoted.json()["knowledge_status"] == "not_qualified"
        assert demoted.json()["knowledge_document_id"] is None
        async with SessionLocal() as db:
            assert await db.get(KnowledgeDocument, document_id) is None
            assert (
                await db.scalar(
                    select(func.count(KnowledgeChunk.id)).where(
                        KnowledgeChunk.knowledge_document_id == document_id
                    )
                )
                == 0
            )

        configured_formula = await client.put(
            "/api/v1/system/performance-formula",
            json={
                "weights": {
                    "view": 0,
                    "share": 0,
                    "like": 0,
                    "comment": 0,
                    "private_message": 200,
                },
                "thresholds": {
                    "view": 10_000,
                    "share": 100,
                    "like": 100,
                    "comment": 80,
                    "private_message": 5,
                },
                "total_score_threshold": 50_000,
                "auto_import_enabled": True,
                "config_password": "TestSensitiveConfig123!",
            },
            headers=headers,
        )
        assert configured_formula.status_code == 200, configured_formula.text
        custom_score = await client.put(
            f"/api/v1/topics/{topic_id}/performance",
            json={
                "view_count": 10_000,
                "share_count": 100,
                "like_count": 100,
                "comment_count": 80,
                "private_message_count": 7,
                "conversation_id": conversation_id,
                "message_index": 1,
            },
            headers=headers,
        )
        assert custom_score.status_code == 200, custom_score.text
        assert custom_score.json()["weighted_score"] == 14
        assert custom_score.json()["qualified"] is True
        assert custom_score.json()["knowledge_status"] == "imported"
    finally:
        settings.admin_phones = original_admin_phones
        async with SessionLocal() as db:
            await db.execute(delete(SystemParameter))
            if topic_id is not None:
                await db.execute(
                    delete(TopicPerformance).where(TopicPerformance.topic_id == topic_id)
                )
                await db.execute(delete(Conversation).where(Conversation.topic_id == topic_id))
                await db.execute(delete(Topic).where(Topic.id == topic_id))
            if base_id is not None:
                document_ids = select(KnowledgeDocument.id).where(
                    KnowledgeDocument.knowledge_base_id == base_id
                )
                await db.execute(
                    delete(KnowledgeChunk).where(
                        KnowledgeChunk.knowledge_document_id.in_(document_ids)
                    )
                )
                await db.execute(
                    delete(KnowledgeDocument).where(
                        KnowledgeDocument.knowledge_base_id == base_id
                    )
                )
                await db.execute(delete(KnowledgeBase).where(KnowledgeBase.id == base_id))
            await db.commit()
