from datetime import datetime, timezone

from sqlalchemy import select, update

from app.database import SessionLocal
from app.models import Comment, DirectMessage, KnowledgeBase, KnowledgeChunk, KnowledgeDocument
from app.services.knowledge import retrieve_knowledge
from tests.conftest import register_user
from tests.test_metric_snapshots import _make_publish_record


def _phone(request, suffix: str) -> str:
    return f"13896{abs(hash((request.node.name, suffix))) % 1000000:06d}"


async def _add_pain_base(owner_agent_id: int, name: str) -> int:
    async with SessionLocal() as db:
        base = KnowledgeBase(
            agent_id=owner_agent_id,
            name=name,
            scope="global",
            category="pain_point",
            status="active",
        )
        db.add(base)
        await db.commit()
        return base.id


async def _add_comment(agent_id: int, record_id: int, content: str) -> int:
    async with SessionLocal() as db:
        comment = Comment(
            publish_record_id=record_id,
            agent_id=agent_id,
            platform="douyin",
            platform_comment_id=f"c-{agent_id}-{content[:6]}",
            platform_user_id="u-1",
            platform_user_name="焦虑的家长",
            content=content,
            sentiment="negative",
            created_at=datetime.now(timezone.utc),
        )
        db.add(comment)
        await db.commit()
        return comment.id


async def _settle_user(client, request, suffix: str):
    user = await register_user(client, _phone(request, suffix))
    headers = {"Authorization": f"Bearer {user['access_token']}"}
    agent_id = user["user"]["id"]
    record_id, account_id = await _make_publish_record(agent_id)
    return agent_id, headers, record_id, account_id


async def test_import_comment_idempotent_and_cross_user_retrieval(client, request):
    admin_agent_id = (await register_user(client, _phone(request, "admin")))["user"]["id"]
    base_id = await _add_pain_base(admin_agent_id, "客户痛点库A")
    agent_id, headers, record_id, _ = await _settle_user(client, request, "a")
    comment_id = await _add_comment(agent_id, record_id, "孩子毕业半年了还没找到工作，天天在家打游戏怎么办？")

    first = await client.post(
        f"/api/v1/comments/{comment_id}/import-pain-point", headers=headers
    )
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["created"] is True
    # 共享测试库可能已有别的 pain_point 全局库：以响应实际选中的库为准
    base_id = body["knowledge_base_id"]
    async with SessionLocal() as db:
        chosen = await db.get(KnowledgeBase, base_id)
        assert chosen.scope == "global" and chosen.category == "pain_point"
        document = await db.get(KnowledgeDocument, body["document_id"])
        # 文档必须归属库主（见 video_materials 注释），而非点按钮的普通用户
        assert document.agent_id == chosen.agent_id
        assert document.knowledge_base_id == base_id
        assert document.external_source == "comment"
        assert document.external_id == str(comment_id)
        assert document.title.startswith("[客户痛点] douyin｜negative")
        assert "打游戏" in document.content
        chunk_texts = list(
            await db.scalars(
                select(KnowledgeChunk.content).where(
                    KnowledgeChunk.knowledge_document_id == document.id
                )
            )
        )
        assert any("打游戏" in text for text in chunk_texts)

    second = await client.post(
        f"/api/v1/comments/{comment_id}/import-pain-point", headers=headers
    )
    assert second.status_code == 200
    assert second.json()["created"] is False
    assert second.json()["document_id"] == body["document_id"]

    # 其他用户的关键词检索能命中这条公共痛点素材
    b_agent_id, _headers_b, _, _ = await _settle_user(client, request, "b")
    async with SessionLocal() as db:
        result = await retrieve_knowledge(
            db, agent_id=b_agent_id, knowledge_base_ids=[base_id], query="毕业 找不到工作 打游戏"
        )
    assert "打游戏" in result.context


async def test_import_comment_foreign_forbidden(client, request):
    admin_agent_id = (await register_user(client, _phone(request, "admin2")))["user"]["id"]
    await _add_pain_base(admin_agent_id, "客户痛点库B")
    owner_id, _h, record_id, _a = await _settle_user(client, request, "owner")
    stranger_id, headers_s, _r2, _a2 = await _settle_user(client, request, "stranger")
    comment_id = await _add_comment(owner_id, record_id, "机构到底管不管住宿？")

    response = await client.post(
        f"/api/v1/comments/{comment_id}/import-pain-point", headers=headers_s
    )
    assert response.status_code == 404


async def test_import_without_pain_base_returns_409(client, request):
    # 临时停用所有 pain_point 全局库，模拟"admin 还没建库"
    async with SessionLocal() as db:
        await db.execute(
            update(KnowledgeBase)
            .where(KnowledgeBase.scope == "global", KnowledgeBase.category == "pain_point")
            .values(status="inactive")
        )
        await db.commit()
    agent_id, headers, record_id, _ = await _settle_user(client, request, "nopain")
    comment_id = await _add_comment(agent_id, record_id, "学费能不能分期？")

    response = await client.post(
        f"/api/v1/comments/{comment_id}/import-pain-point", headers=headers
    )
    assert response.status_code == 409
    assert "客户痛点库" in response.json()["detail"]

    async with SessionLocal() as db:
        await db.execute(
            update(KnowledgeBase)
            .where(KnowledgeBase.scope == "global", KnowledgeBase.category == "pain_point")
            .values(status="active")
        )
        await db.commit()


async def test_import_message_direction_rules(client, request):
    admin_agent_id = (await register_user(client, _phone(request, "admin3")))["user"]["id"]
    await _add_pain_base(admin_agent_id, "客户痛点库C")
    agent_id, headers, _record_id, account_id = await _settle_user(client, request, "dm")

    async with SessionLocal() as db:
        incoming = DirectMessage(
            agent_id=agent_id,
            social_account_id=account_id,
            platform="douyin",
            platform_user_id="u-9",
            platform_user_name="咨询家长",
            platform_message_id="m-in-1",
            direction="incoming",
            content="你们课程学完真能推荐工作吗？",
            created_at=datetime.now(timezone.utc),
        )
        outgoing = DirectMessage(
            agent_id=agent_id,
            social_account_id=account_id,
            platform="douyin",
            platform_user_id="u-9",
            platform_user_name="咨询家长",
            platform_message_id="m-out-1",
            direction="outgoing",
            content="可以的，欢迎来直播间详聊。",
            created_at=datetime.now(timezone.utc),
        )
        db.add_all([incoming, outgoing])
        await db.commit()
        incoming_id, outgoing_id = incoming.id, outgoing.id

    ok = await client.post(f"/api/v1/messages/{incoming_id}/import-pain-point", headers=headers)
    assert ok.status_code == 200, ok.text
    assert ok.json()["created"] is True

    reject = await client.post(f"/api/v1/messages/{outgoing_id}/import-pain-point", headers=headers)
    assert reject.status_code == 422
