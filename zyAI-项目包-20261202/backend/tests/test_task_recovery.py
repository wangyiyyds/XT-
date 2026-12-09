import pytest
from sqlalchemy import delete, select

from app.config import settings
from app.database import SessionLocal
from app.models import Conversation, Script, Topic, VideoTask
from app.tasks import recovery


@pytest.fixture(autouse=True)
def _inline_mode(monkeypatch):
    monkeypatch.setattr(settings, "task_mode", "inline")


_created: dict = {"task_ids": [], "script_ids": [], "topic_ids": [], "conv_ids": []}


async def make_task(settings_json: dict, status: str = "processing") -> int:
    async with SessionLocal() as db:
        topic = Topic(
            agent_id=1, title="恢复测试选题", source="manual", raw_input="x",
            status="completed", candidates_json=[], knowledge_base_ids_json=[], knowledge_usage_json={},
        )
        db.add(topic)
        await db.flush()
        conversation = Conversation(topic_id=topic.id, agent_id=1, messages_json=[])
        db.add(conversation)
        await db.flush()
        script = Script(
            topic_id=topic.id, conversation_id=conversation.id, agent_id=1,
            title="恢复测试", content_json={"title": "t", "total_duration": 10, "scenes": []},
            total_duration=10, version=1, status="generating_video",
        )
        db.add(script)
        await db.flush()
        task = VideoTask(
            script_id=script.id, agent_id=1, settings_json=settings_json,
            status=status, progress=30,
        )
        db.add(task)
        await db.commit()
        _created["task_ids"].append(task.id)
        _created["script_ids"].append(script.id)
        _created["conv_ids"].append(conversation.id)
        _created["topic_ids"].append(topic.id)
        return task.id


@pytest.fixture(autouse=True)
async def _cleanup():
    yield
    if not _created["task_ids"]:
        return
    async with SessionLocal() as db:
        await db.execute(delete(VideoTask).where(VideoTask.id.in_(_created["task_ids"])))
        await db.execute(delete(Script).where(Script.id.in_(_created["script_ids"])))
        await db.execute(delete(Conversation).where(Conversation.id.in_(_created["conv_ids"])))
        await db.execute(delete(Topic).where(Topic.id.in_(_created["topic_ids"])))
        await db.commit()
    for v in _created.values():
        v.clear()


async def test_resumable_task_is_redispatched(monkeypatch):
    task_id = await make_task({
        "video_provider": "volc_avatar",
        "provider_state": "provider_task_saved",
        "provider_task_id": "999",
    })
    dispatched: list[int] = []

    async def fake_process(tid: int) -> None:
        dispatched.append(tid)

    monkeypatch.setattr(recovery, "process_video_task", fake_process)
    await recovery.recover_orphan_tasks()
    await asyncio_drain()
    assert task_id in dispatched
    async with SessionLocal() as db:
        task = await db.get(VideoTask, task_id)
        assert task.status == "processing"  # 未被标失败，交给续跑
        assert task.settings_json.get("recovered_at")


async def test_unknown_submission_marked_failed(monkeypatch):
    task_id = await make_task({
        "video_provider": "volc_avatar",
        "provider_state": "create_outcome_unknown",
    })
    dispatched: list[int] = []

    async def fake_process(tid: int) -> None:
        dispatched.append(tid)

    monkeypatch.setattr(recovery, "process_video_task", fake_process)
    await recovery.recover_orphan_tasks()
    await asyncio_drain()
    assert dispatched == []  # 绝不自动重提（防重复扣费）
    async with SessionLocal() as db:
        task = await db.get(VideoTask, task_id)
        assert task.status == "failed"
        assert "重复扣费" in (task.error_msg or "")
        script = await db.get(Script, task.script_id)
        assert script.status == "confirmed"


async def test_celery_mode_skips(monkeypatch):
    monkeypatch.setattr(settings, "task_mode", "celery")
    await make_task({"video_provider": "volc_avatar", "provider_state": "prepared"})
    called: list[int] = []

    async def fake_process(tid: int) -> None:
        called.append(tid)

    monkeypatch.setattr(recovery, "process_video_task", fake_process)
    await recovery.recover_orphan_tasks()
    await asyncio_drain()
    assert called == []


async def asyncio_drain():
    import asyncio

    await asyncio.sleep(0)  # 让 create_task 的协程跑一拍
