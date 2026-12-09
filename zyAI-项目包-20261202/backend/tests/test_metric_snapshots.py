from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.database import SessionLocal
from app.models import (
    Conversation,
    PublishMetricSnapshot,
    PublishRecord,
    Script,
    SocialAccount,
    Topic,
    VideoTask,
    utc_now,
)
from app.services.processing import (
    process_publish_record,
    record_metric_snapshot,
    sync_interactions,
)
from tests.conftest import register_user


class FakeAdapter:
    def __init__(self, metrics=None, error: Exception | None = None):
        self.metrics = metrics or {}
        self.error = error

    async def get_video_metrics(self, video_id):
        if self.error is not None:
            raise self.error
        return dict(self.metrics)

    async def get_comments(self, video_id):
        return []

    async def get_messages(self):
        return []


async def _make_publish_record(agent_id: int, *, platform: str = "douyin", status: str = "published"):
    uid_suffix = uuid4().hex[:8]  # 同一 agent 可建多条链路，账号唯一约束要求 uid 不同
    async with SessionLocal() as db:
        topic = Topic(
            agent_id=agent_id,
            title="互动快照测试选题",
            raw_input="互动快照测试",
            status="completed",
        )
        db.add(topic)
        await db.flush()
        conversation = Conversation(topic_id=topic.id, agent_id=agent_id, messages_json=[])
        db.add(conversation)
        await db.flush()
        script = Script(
            topic_id=topic.id,
            conversation_id=conversation.id,
            agent_id=agent_id,
            title=topic.title,
            content_json={"title": topic.title, "total_duration": 10, "scenes": []},
            total_duration=10,
        )
        db.add(script)
        await db.flush()
        video = VideoTask(
            script_id=script.id,
            agent_id=agent_id,
            status="completed",
            progress=100,
            video_url="https://media.test/v.mp4",
            video_object_key=f"videos/{agent_id}-v.mp4",
            thumbnail_object_key=f"videos/{agent_id}-cover.jpg",
        )
        db.add(video)
        await db.flush()
        account = SocialAccount(
            agent_id=agent_id,
            platform=platform,
            platform_uid=f"uid-{platform}-{agent_id}-{uid_suffix}",
            platform_nickname="测试账号",
            access_token_encrypted="enc",
            refresh_token_encrypted="enc-refresh",
        )
        db.add(account)
        await db.flush()
        record = PublishRecord(
            video_task_id=video.id,
            agent_id=agent_id,
            social_account_id=account.id,
            platform=platform,
            title=topic.title,
            status=status,
            platform_video_id=f"vid-{agent_id}",
            platform_video_url="https://media.test/published",
        )
        db.add(record)
        await db.commit()
        return record.id, account.id


def _patch_sync(monkeypatch, adapters: dict[str, FakeAdapter]):
    async def fake_token(db, account):
        return "test-access-token"

    monkeypatch.setattr("app.services.processing.ensure_account_access_token", fake_token)
    monkeypatch.setattr(
        "app.services.processing.get_platform_adapter",
        lambda platform, credentials: adapters.get(
            platform, FakeAdapter(error=RuntimeError("未配置该平台"))
        ),
    )


async def _snapshots(record_id: int) -> list[PublishMetricSnapshot]:
    from sqlalchemy import select

    async with SessionLocal() as db:
        rows = list(
            await db.scalars(
                select(PublishMetricSnapshot)
                .where(PublishMetricSnapshot.publish_record_id == record_id)
                .order_by(PublishMetricSnapshot.id)
            )
        )
        return rows


async def _load_record(record_id: int) -> PublishRecord:
    async with SessionLocal() as db:
        return await db.get(PublishRecord, record_id)


@pytest.fixture
async def auth(client, request):
    # 每个用例用独立手机号：注册短信有 60s 频率限制，不能复用
    phone = f"13899{request.node.nodeid.__hash__() % 1000000:06d}"
    data = await register_user(client, phone, nickname="互动快照用户")
    return data


async def test_sync_writes_snapshot_after_metrics_merge(client, monkeypatch, auth):
    agent_id = auth["user"]["id"]
    record_id, _ = await _make_publish_record(agent_id)
    _patch_sync(
        monkeypatch,
        {"douyin": FakeAdapter({"views": 10, "likes": 3, "comments": 2, "shares": 1})},
    )

    await sync_interactions()

    snapshots = await _snapshots(record_id)
    assert len(snapshots) == 1
    point = snapshots[0]
    assert (point.views, point.likes, point.comments, point.shares) == (10, 3, 2, 1)
    assert point.source == "sync"
    record = await _load_record(record_id)
    expected = datetime.fromisoformat(record.metrics_json["last_synced_at"]).replace(tzinfo=None)
    assert point.captured_at.replace(tzinfo=None) == expected


async def test_repeated_sync_with_same_values_does_not_duplicate(client, monkeypatch, auth):
    agent_id = auth["user"]["id"]
    record_id, _ = await _make_publish_record(agent_id)
    adapter = FakeAdapter({"views": 10, "likes": 3, "comments": 2, "shares": 1})
    _patch_sync(monkeypatch, {"douyin": adapter})

    await sync_interactions()
    await sync_interactions()
    await sync_interactions()

    snapshots = await _snapshots(record_id)
    assert len(snapshots) == 1


async def test_metric_decrease_still_snapshots(client, monkeypatch, auth):
    agent_id = auth["user"]["id"]
    record_id, _ = await _make_publish_record(agent_id)
    adapter = FakeAdapter({"views": 100, "likes": 10, "comments": 5, "shares": 2})
    _patch_sync(monkeypatch, {"douyin": adapter})

    await sync_interactions()
    adapter.metrics = {"views": 90, "likes": 8, "comments": 5, "shares": 2}
    await sync_interactions()

    snapshots = await _snapshots(record_id)
    assert len(snapshots) == 2
    assert snapshots[1].views == 90


async def test_empty_or_failing_adapter_writes_no_snapshot(client, monkeypatch, auth):
    agent_id = auth["user"]["id"]
    record_id, account_id = await _make_publish_record(agent_id, platform="kuaishou")
    _patch_sync(
        monkeypatch,
        {
            "douyin": FakeAdapter({"views": 5}),
            "kuaishou": FakeAdapter(error=RuntimeError("平台接口不可用")),
        },
    )

    await sync_interactions()

    assert await _snapshots(record_id) == []
    async with SessionLocal() as db:
        account = await db.get(SocialAccount, account_id)
        assert account.metadata_json.get("last_sync_error")


async def test_snapshot_skipped_when_metrics_empty_dict(client, monkeypatch, auth):
    agent_id = auth["user"]["id"]
    record_id, _ = await _make_publish_record(agent_id, platform="wechat")
    _patch_sync(monkeypatch, {"wechat": FakeAdapter({})})

    await sync_interactions()

    assert await _snapshots(record_id) == []


async def test_record_metric_snapshot_coerces_dirty_values(client, auth):
    agent_id = auth["user"]["id"]
    record_id, _ = await _make_publish_record(agent_id)
    record = await _load_record(record_id)
    record.metrics_json = {"views": "42", "likes": None, "comments": True, "shares": "bad"}
    async with SessionLocal() as db:
        merged = await db.get(PublishRecord, record_id)
        merged.metrics_json = dict(record.metrics_json)
        await record_metric_snapshot(
            db, merged, source="sync", captured_at=datetime.now(timezone.utc)
        )
        await db.commit()

    snapshots = await _snapshots(record_id)
    assert len(snapshots) == 1
    point = snapshots[0]
    assert (point.views, point.likes, point.comments, point.shares) == (42, 0, 0, 0)


async def test_publish_success_writes_initial_snapshot(client, monkeypatch, auth):
    agent_id = auth["user"]["id"]
    record_id, _ = await _make_publish_record(agent_id, status="pending")
    adapter = FakeAdapter()

    async def fake_upload(video_path, cover_path, title, hashtags):
        return SimpleNamespace(
            pending_review=False,
            video_id="vid-publish-test",
            video_url="https://media.test/published",
            raw={"video_info": {"view_count": 7, "like_count": 2, "comment_count": 1}},
        )

    adapter.upload_and_publish = fake_upload

    async def fake_token(db, account):
        return "test-access-token"

    async def fake_download(key, path):
        path.write_bytes(b"fake-bytes")

    monkeypatch.setattr("app.services.processing.ensure_account_access_token", fake_token)
    monkeypatch.setattr("app.services.processing.decrypt_token", lambda value: "refresh")
    monkeypatch.setattr("app.services.processing.get_platform_adapter", lambda platform, credentials: adapter)
    monkeypatch.setattr(
        "app.services.processing.storage_service.download", fake_download
    )

    await process_publish_record(record_id)

    snapshots = await _snapshots(record_id)
    assert len(snapshots) == 1
    point = snapshots[0]
    assert point.source == "publish"
    assert (point.views, point.likes, point.comments, point.shares) == (7, 2, 1, 0)
    record = await _load_record(record_id)
    assert record.status == "published"
    assert record.published_at is not None
    assert point.captured_at.replace(tzinfo=None) == record.published_at.replace(tzinfo=None)
