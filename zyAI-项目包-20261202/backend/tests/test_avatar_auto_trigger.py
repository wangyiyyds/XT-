import pytest
from sqlalchemy import delete, select

from app.config import settings
from app.database import SessionLocal
from app.models import Conversation, Script, Topic, UsageLog, VideoTask
from tests.conftest import register_user

# 本文件用例会写 VideoTask/UsageLog；共享测试库下其他用例对全表计数有断言，
# 每个用例结束后清理本用例代理产生的行
_created_agent_ids: list[int] = []


@pytest.fixture(autouse=True)
async def _cleanup_avatar_rows():
    yield
    if not _created_agent_ids:
        return
    async with SessionLocal() as db:
        script_ids = list(
            await db.scalars(select(Script.id).where(Script.agent_id.in_(_created_agent_ids)))
        )
        if script_ids:
            await db.execute(delete(VideoTask).where(VideoTask.script_id.in_(script_ids)))
        await db.execute(delete(UsageLog).where(UsageLog.agent_id.in_(_created_agent_ids)))
        await db.execute(delete(Script).where(Script.agent_id.in_(_created_agent_ids)))
        await db.commit()
    _created_agent_ids.clear()


PLAN = {
    "title": "数字人自动合成测试",
    "total_duration": 20,
    "target_platform": "douyin",
    "scenes": [
        {
            "index": 1,
            "duration": 10,
            "narration": "第一段口播。",
            "visual_description": "画面一",
            "text_overlay": "字幕",
        },
        {
            "index": 2,
            "duration": 10,
            "narration": "第二段口播。",
            "visual_description": "画面二",
            "text_overlay": "字幕",
        },
    ],
    "bgm_suggestion": "轻音乐",
    "hashtags": [],
}


async def seed_script(client, monkeypatch, phone: str) -> tuple[int, dict, int]:
    monkeypatch.setattr(settings, "admin_phones", "")
    user = await register_user(client, phone, nickname="数字人测试代理")
    headers = {"Authorization": f"Bearer {user['access_token']}"}
    agent_id = user["user"]["id"]
    _created_agent_ids.append(agent_id)
    async with SessionLocal() as db:
        topic = Topic(
            agent_id=agent_id,
            title="测试选题",
            source="manual",
            raw_input="测试选题",
            status="draft",
            candidates_json=[],
            knowledge_base_ids_json=[],
            knowledge_usage_json={},
        )
        db.add(topic)
        await db.flush()
        conversation = Conversation(
            topic_id=topic.id,
            agent_id=agent_id,
            messages_json=[],
        )
        db.add(conversation)
        await db.flush()
        script = Script(
            topic_id=topic.id,
            conversation_id=conversation.id,
            agent_id=agent_id,
            title=PLAN["title"],
            content_json=PLAN,
            total_duration=PLAN["total_duration"],
            version=1,
            status="draft",
        )
        db.add(script)
        await db.commit()
        await db.refresh(script)
        return script.id, headers, agent_id


def enable_avatar(monkeypatch, *, price=0.6, auto=True, configured=True):
    monkeypatch.setattr(settings, "volc_avatar_auto", auto)
    monkeypatch.setattr(settings, "volc_access_key", "AK")
    monkeypatch.setattr(settings, "volc_secret_key", "SK")
    monkeypatch.setattr(settings, "volc_avatar_cny_per_second", price)
    monkeypatch.setattr(
        "app.services.avatar_auto.get_capabilities",
        lambda: {
            "video": {
                "configured": True,
                "providers": [
                    {
                        "id": "volc_avatar",
                        "configured": configured,
                        "model": "realman_avatar:x",
                        "missing": [],
                    }
                ],
            }
        },
    )
    dispatched: list[int] = []
    monkeypatch.setattr(
        "app.services.avatar_auto.dispatch_video",
        lambda task_id: dispatched.append(task_id) or "celery-mock",
    )
    return dispatched


async def confirm_script(client, script_id: int, headers: dict):
    return await client.put(
        f"/api/v1/scripts/{script_id}",
        json={"content": PLAN, "status": "confirmed"},
        headers=headers,
    )


async def test_confirm_triggers_single_auto_task(client, monkeypatch):
    script_id, headers, agent_id = await seed_script(client, monkeypatch, "13800000651")
    dispatched = enable_avatar(monkeypatch)

    response = await confirm_script(client, script_id, headers)
    assert response.status_code == 200, response.text

    async with SessionLocal() as db:
        tasks = (
            await db.scalars(select(VideoTask).where(VideoTask.script_id == script_id))
        ).all()
        script = await db.get(Script, script_id)
        logs = (
            await db.scalars(select(UsageLog).where(UsageLog.agent_id == agent_id))
        ).all()
    assert len(tasks) == 1
    settings_json = tasks[0].settings_json
    assert settings_json["video_provider"] == "volc_avatar"
    assert settings_json["auto"] is True
    assert settings_json["trigger"] == "script_confirmed"
    assert settings_json["duration"] == 20
    assert settings_json["quoted_amount_minor"] == 1200  # 0.6 元/秒 × 20 秒
    assert script.status == "generating_video"
    assert dispatched == [tasks[0].id]
    assert any(
        (log.detail or {}).get("action") == "auto_avatar_task" for log in logs
    )

    # 再次确认（幂等）：不重复建任务
    await confirm_script(client, script_id, headers)
    async with SessionLocal() as db:
        tasks = (
            await db.scalars(select(VideoTask).where(VideoTask.script_id == script_id))
        ).all()
    assert len(tasks) == 1


async def test_switch_off_creates_nothing(client, monkeypatch):
    script_id, headers, _ = await seed_script(client, monkeypatch, "13800000652")
    dispatched = enable_avatar(monkeypatch, auto=False)
    response = await confirm_script(client, script_id, headers)
    assert response.status_code == 200
    async with SessionLocal() as db:
        count = len(
            (
                await db.scalars(select(VideoTask).where(VideoTask.script_id == script_id))
            ).all()
        )
        script = await db.get(Script, script_id)
    assert count == 0
    assert script.status == "confirmed"
    assert dispatched == []


async def test_missing_price_creates_nothing(client, monkeypatch):
    script_id, headers, _ = await seed_script(client, monkeypatch, "13800000653")
    enable_avatar(monkeypatch, price=None)
    response = await confirm_script(client, script_id, headers)
    assert response.status_code == 200
    async with SessionLocal() as db:
        count = len(
            (
                await db.scalars(select(VideoTask).where(VideoTask.script_id == script_id))
            ).all()
        )
    assert count == 0


async def test_unconfigured_creds_creates_nothing(client, monkeypatch):
    script_id, headers, _ = await seed_script(client, monkeypatch, "13800000654")
    enable_avatar(monkeypatch, configured=False)
    response = await confirm_script(client, script_id, headers)
    assert response.status_code == 200
    async with SessionLocal() as db:
        count = len(
            (
                await db.scalars(select(VideoTask).where(VideoTask.script_id == script_id))
            ).all()
        )
    assert count == 0


async def test_save_confirmed_creates_script_triggers_avatar(client, monkeypatch):
    monkeypatch.setattr(settings, "admin_phones", "")
    user = await register_user(client, "13800000655", nickname="数字人保存触发")
    headers = {"Authorization": f"Bearer {user['access_token']}"}
    _created_agent_ids.append(user["user"]["id"])
    topic = Topic(
        agent_id=user["user"]["id"],
        title="选题",
        source="manual",
        raw_input="选题",
        status="draft",
        candidates_json=[],
        knowledge_base_ids_json=[],
        knowledge_usage_json={},
    )
    async with SessionLocal() as db:
        db.add(topic)
        await db.commit()
        await db.refresh(topic)
    conversation = Conversation(
        topic_id=topic.id,
        agent_id=user["user"]["id"],
        messages_json=[],
    )
    async with SessionLocal() as db:
        db.add(conversation)
        await db.commit()
        await db.refresh(conversation)
    dispatched = enable_avatar(monkeypatch)

    response = await client.post(
        "/api/v1/scripts",
        json={
            "topic_id": topic.id,
            "conversation_id": conversation.id,
            "content": PLAN,
            "status": "confirmed",
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    script_id = response.json()["id"]
    assert dispatched  # 保存即确认也触发
    async with SessionLocal() as db:
        task = await db.scalar(select(VideoTask).where(VideoTask.script_id == script_id))
    assert task is not None
    assert task.settings_json["trigger"] == "script_created_confirmed"
