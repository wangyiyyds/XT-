import pytest
from sqlalchemy import delete, select

from app.config import settings
from app.database import SessionLocal
from app.models import Conversation, Script, Topic, VideoTask
from app.tasks import recovery


@pytest.fixture(autouse=True)
def _inline_mode(monkeypatch):
    monkeypatch.setattr(settings, "task_mode", "inline")
    # 恢复逻辑会真实重投存量 pending 发布记录（含其他测试文件遗留数据），
    # 全局 no-op 防后台协程干扰共享 test.db；专项用例自行覆盖捕获调用
    monkeypatch.setattr("app.tasks.dispatch.dispatch_publish", lambda *a, **k: "noop")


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


async def test_pending_publish_records_are_redispatched(monkeypatch):
    """inline 重启丢发的 pending 发布记录（执行器从未启动、零外部副作用）必须自动重投。"""
    from app.models import PublishRecord, SocialAccount

    dispatched: list[tuple[int, bool]] = []

    def fake_dispatch(record_id, scheduled_at=None, *, browser=False):
        dispatched.append((record_id, browser))
        return "fake"

    monkeypatch.setattr("app.tasks.dispatch.dispatch_publish", fake_dispatch)

    async def _noop_video(task_id: int) -> None:
        return None

    monkeypatch.setattr(recovery, "process_video_task", _noop_video)
    async with SessionLocal() as db:
        account = SocialAccount(
            agent_id=1, platform="douyin", platform_uid="u-rec-1", platform_nickname="恢复测试号",
            access_token_encrypted="x", scope="browser_session", auth_mode="browser",
            login_status="valid",
        )
        db.add(account)
        await db.flush()
        record = PublishRecord(
            video_task_id=1, agent_id=1, social_account_id=account.id, platform="douyin",
            title="重启丢发的单子", hashtags="", status="pending",
        )
        db.add(record)
        await db.commit()
        account_id, record_id = account.id, record.id
    try:
        await recovery.recover_orphan_tasks()
        assert (record_id, True) in dispatched
    finally:
        async with SessionLocal() as db:
            await db.execute(delete(PublishRecord).where(PublishRecord.id == record_id))
            await db.execute(delete(SocialAccount).where(SocialAccount.id == account_id))
            await db.commit()
