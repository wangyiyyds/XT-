from __future__ import annotations

import asyncio

from sqlalchemy import select

from app.config import settings
from app.database import SessionLocal
from app.models import (
    Agent,
    Conversation,
    PublishRecord,
    Script,
    SocialAccount,
    Topic,
    VideoTask,
)
from app.services.browser import collect
from tests.conftest import register_user


async def _setup(
    client,
    phone: str,
    *,
    login_status: str = "valid",
    with_record: bool = True,
) -> tuple[dict, int, int]:
    auth = await register_user(client, phone)
    headers = {"Authorization": f"Bearer {auth['access_token']}"}
    async with SessionLocal() as db:
        agent = await db.scalar(select(Agent).where(Agent.phone == phone))
        assert agent is not None
        topic = Topic(agent_id=agent.id, title="数据回采选题", raw_input="t")
        db.add(topic)
        await db.flush()
        conv = Conversation(topic_id=topic.id, agent_id=agent.id, messages_json=[])
        db.add(conv)
        await db.flush()
        script = Script(
            topic_id=topic.id,
            conversation_id=conv.id,
            agent_id=agent.id,
            title="回采脚本",
            content_json={},
            total_duration=10,
        )
        db.add(script)
        await db.flush()
        video = VideoTask(
            script_id=script.id,
            agent_id=agent.id,
            settings_json={},
            status="completed",
            progress=100,
            video_url="https://media.test/r.mp4",
        )
        db.add(video)
        account = SocialAccount(
            agent_id=agent.id,
            platform="douyin",
            platform_uid="uid_refresh",
            platform_nickname="回采号",
            access_token_encrypted="placeholder",
            scope="browser_session",
            auth_mode="browser",
            login_status=login_status,
            metadata_json={},
        )
        db.add(account)
        await db.flush()
        if with_record:
            db.add(
                PublishRecord(
                    video_task_id=video.id,
                    agent_id=agent.id,
                    social_account_id=account.id,
                    platform="douyin",
                    title="回采脚本",
                    hashtags="",
                    status="published",
                    platform_video_id="vid-9",
                )
            )
        await db.commit()
        return headers, topic.id, account.id


async def _drain() -> None:
    # inline create_task 的采集协程多轮让位跑完（无真实子进程，桩即刻返回）
    for _ in range(10):
        await asyncio.sleep(0.02)


async def test_refresh_browser_disabled_503(client) -> None:
    headers, topic_id, _account_id = await _setup(client, "13800010021")
    resp = await client.post(
        f"/api/v1/topics/{topic_id}/performance/refresh-metrics", headers=headers
    )
    assert resp.status_code == 503


async def test_refresh_collects_then_cooldown(client, monkeypatch) -> None:
    headers, topic_id, account_id = await _setup(client, "13800010022")
    monkeypatch.setattr(settings, "browser_enabled", True)
    calls: list[int] = []

    async def fake_job(account):
        calls.append(account.id)
        return {
            "status": "success",
            "rows": [
                {
                    "platform_video_id": "vid-9",
                    "title": "回采脚本",
                    "views": 888,
                    "likes": 12,
                    "comments": 3,
                    "shares": 1,
                }
            ],
        }

    monkeypatch.setattr(collect, "_run_metrics_job", fake_job)

    resp = await client.post(
        f"/api/v1/topics/{topic_id}/performance/refresh-metrics", headers=headers
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["started"] == 1
    assert data["accounts"][0] == {
        "account_id": account_id,
        "platform": "douyin",
        "login_status": "valid",
        "gate": "queued",
        "minutes_left": 0,
    }
    await _drain()
    assert calls == [account_id]

    got = await client.get(
        f"/api/v1/topics/{topic_id}/performance/platform-metrics", headers=headers
    )
    assert got.status_code == 200, got.text
    rows = got.json()["platforms"]
    assert len(rows) == 1 and rows[0]["platform"] == "douyin"
    assert rows[0]["views"] == 888 and rows[0]["likes"] == 12
    assert rows[0]["last_synced_at"]
    assert rows[0]["items"][0]["record_id"]

    # 10 分钟冷却：再点直接 cooldown，不再起子进程
    resp2 = await client.post(
        f"/api/v1/topics/{topic_id}/performance/refresh-metrics", headers=headers
    )
    assert resp2.status_code == 200, resp2.text
    second = resp2.json()
    assert second["started"] == 0
    assert second["accounts"][0]["gate"] == "cooldown"
    assert second["accounts"][0]["minutes_left"] >= 1
    await _drain()
    assert calls == [account_id]  # 没多跑


async def test_refresh_login_invalid_not_dispatched(client, monkeypatch) -> None:
    headers, topic_id, _account_id = await _setup(
        client, "13800010023", login_status="expired"
    )
    monkeypatch.setattr(settings, "browser_enabled", True)
    called = False

    async def fake_job(account):
        nonlocal called
        called = True
        return {"status": "success", "rows": []}

    monkeypatch.setattr(collect, "_run_metrics_job", fake_job)
    resp = await client.post(
        f"/api/v1/topics/{topic_id}/performance/refresh-metrics", headers=headers
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["started"] == 0
    assert data["accounts"][0]["gate"] == "login_invalid"
    assert data["accounts"][0]["login_status"] == "expired"
    assert data["accounts"][0]["minutes_left"] == 0
    await _drain()
    assert called is False


async def test_platform_metrics_empty_without_records(client) -> None:
    headers, topic_id, _account_id = await _setup(
        client, "13800010024", with_record=False
    )
    resp = await client.get(
        f"/api/v1/topics/{topic_id}/performance/platform-metrics", headers=headers
    )
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"days": 30, "platforms": []}


async def test_platform_metrics_foreign_topic_404(client) -> None:
    headers, _topic_id, _account_id = await _setup(client, "13800010025", with_record=False)
    other, foreign_topic, _ = await _setup(client, "13800010026", with_record=False)
    resp = await client.get(
        f"/api/v1/topics/{foreign_topic}/performance/platform-metrics", headers=headers
    )
    assert resp.status_code == 404


async def test_apply_dm_stores_account_level_stats(client) -> None:
    """私信统计写账号 metadata_json（账号级指标不落作品记录）"""
    from app.services.browser.collect import _apply_dm

    headers, _topic_id, account_id = await _setup(client, "13800010027", with_record=False)
    await _apply_dm(account_id, {"kind": "chats_30d", "value": 5})
    async with SessionLocal() as db:
        account = await db.get(SocialAccount, account_id)
        stats = (account.metadata_json or {}).get("dm_stats")
        assert stats and stats["kind"] == "chats_30d" and stats["value"] == 5
        assert stats["collected_at"]
    await _apply_dm(account_id, None)  # None 不写不炸


async def test_platform_metrics_surfaces_collect_round(client) -> None:
    """空手而归必须可见：collect_at/collect_error 透出最近一轮采集的完成时间与失败原因。

    2026-12-11 实跑：小红书/视频号 collect_metrics 返回 0 行却报 success，
    前端只盯 last_synced_at 是否前进，表现成「点刷新转 60 秒然后超时」无人知晓原因。
    """
    headers, topic_id, account_id = await _setup(client, "13800010029")
    stamp = "2026-12-11T08:00:00+00:00"
    async with SessionLocal() as db:
        account = await db.get(SocialAccount, account_id)
        account.metadata_json = {
            **(account.metadata_json or {}),
            "last_collect_at": stamp,
            "last_collect_error": "小红书内容管理页未识别到任何笔记行（页面结构可能变化）",
        }
        await db.commit()

    rows = (
        await client.get(
            f"/api/v1/topics/{topic_id}/performance/platform-metrics", headers=headers
        )
    ).json()["platforms"]
    assert rows[0]["collect_at"] == stamp
    assert "未识别到任何笔记行" in rows[0]["collect_error"]

    # 下一轮成功：collect.py 会把 last_collect_error 覆写成 None，这里必须跟着变干净
    async with SessionLocal() as db:
        account = await db.get(SocialAccount, account_id)
        account.metadata_json = {
            **(account.metadata_json or {}),
            "last_collect_at": "2026-12-11T09:00:00+00:00",
            "last_collect_error": None,
        }
        await db.commit()
    rows = (
        await client.get(
            f"/api/v1/topics/{topic_id}/performance/platform-metrics", headers=headers
        )
    ).json()["platforms"]
    assert rows[0]["collect_at"] == "2026-12-11T09:00:00+00:00"
    assert rows[0]["collect_error"] is None


async def test_apply_rows_backfills_missing_video_id(client) -> None:
    """采集行带 id 时回写记录：发布落地取不到 id（小红书死路由）后不能永远只靠标题匹配。"""
    from app.services.browser.collect import _apply_rows

    headers, _topic_id, account_id = await _setup(client, "13800010031")
    async with SessionLocal() as db:
        record = await db.scalar(select(PublishRecord).where(PublishRecord.social_account_id == account_id))
        assert record is not None
        record.platform_video_id = None  # 模拟发布落地没拿到 id
        await db.commit()

    added = await _apply_rows(account_id, [
        {"platform_video_id": "note-77", "title": "回采脚本", "views": 30, "likes": 1,
         "comments": 0, "shares": 0},
    ])
    assert added == 1
    async with SessionLocal() as db:
        record = await db.scalar(select(PublishRecord).where(PublishRecord.social_account_id == account_id))
        assert record.platform_video_id == "note-77"
        assert record.metrics_json["views"] == 30

    # 已有 id 不覆盖（平台侧返回值异常时不能把真 id 冲掉）
    await _apply_rows(account_id, [
        {"platform_video_id": "note-99", "title": "回采脚本", "views": 31, "likes": 1,
         "comments": 0, "shares": 0},
    ])
    async with SessionLocal() as db:
        record = await db.scalar(select(PublishRecord).where(PublishRecord.social_account_id == account_id))
        assert record.platform_video_id == "note-77"
        assert record.metrics_json["views"] == 31


async def test_apply_rows_matches_punctuation_drifted_title(client) -> None:
    """平台会改写标题标点（视频号实测逗号变空格、抖音带 #话题），归一化后必须仍能匹配。"""
    from app.services.browser.collect import _apply_rows, norm_title

    assert norm_title("北京，AI 岗") == norm_title("北京 AI 岗")

    headers, _topic_id, account_id = await _setup(client, "13800010032")
    async with SessionLocal() as db:
        record = await db.scalar(
            select(PublishRecord).where(PublishRecord.social_account_id == account_id)
        )
        record.title = "北京东城区招AI岗，要求悄悄变了"
        record.platform_video_id = None  # 视频号落地拿不到 id，只能靠标题
        await db.commit()

    added = await _apply_rows(account_id, [
        # 平台侧回采到的标题：逗号被吃成空格
        {"platform_video_id": "", "title": "北京东城区招AI岗 要求悄悄变了",
         "views": 294, "likes": 1, "comments": 0, "shares": 2},
    ])
    assert added == 1
    async with SessionLocal() as db:
        record = await db.scalar(
            select(PublishRecord).where(PublishRecord.social_account_id == account_id)
        )
        assert record.metrics_json["views"] == 294
        assert record.metrics_json["shares"] == 2

    # 完全不相干的标题仍然不匹配，别把别人的数据糊上来
    await _apply_rows(account_id, [
        {"platform_video_id": "", "title": " unrelated title ", "views": 999,
         "likes": 0, "comments": 0, "shares": 0},
    ])
    async with SessionLocal() as db:
        record = await db.scalar(
            select(PublishRecord).where(PublishRecord.social_account_id == account_id)
        )
        assert record.metrics_json["views"] == 294


async def test_unbind_clears_login_status(client) -> None:
    """解绑要连带作废 login_status：徽标只读这个字段，不过滤 status 的查询会误显「登录有效」。"""
    headers, _topic_id, account_id = await _setup(client, "13800010030")
    resp = await client.delete(f"/api/v1/social-accounts/{account_id}", headers=headers)
    assert resp.status_code == 200, resp.text
    async with SessionLocal() as db:
        account = await db.get(SocialAccount, account_id)
        assert account.status == "disconnected"
        assert account.login_status == "pending_scan"
        assert account.last_login_at is None
        assert "disconnected_at" in (account.metadata_json or {})


async def test_metrics_summary_aggregates_dm_stats(client, monkeypatch) -> None:
    """metrics-summary 私信聚合：同平台同 kind 求和、kind 取最新采集"""
    from datetime import timedelta

    from app.models import utc_now

    headers, _topic_id, account_id = await _setup(client, "13800010028", with_record=False)
    async with SessionLocal() as db:
        first = await db.get(SocialAccount, account_id)
        first.metadata_json = {
            **(first.metadata_json or {}),
            "dm_stats": {"kind": "chats_30d", "value": 3, "collected_at": (utc_now() - timedelta(hours=2)).isoformat()},
        }
        second = SocialAccount(
            agent_id=first.agent_id,
            platform="douyin",
            platform_uid="uid_dm2",
            platform_nickname="私信号2",
            access_token_encrypted="placeholder",
            scope="browser_session",
            auth_mode="browser",
            login_status="valid",
            metadata_json={
                "dm_stats": {"kind": "chats_30d", "value": 4, "collected_at": utc_now().isoformat()},
            },
        )
        db.add(second)
        await db.commit()

    resp = await client.get("/api/v1/publish/metrics-summary", headers=headers)
    assert resp.status_code == 200, resp.text
    dm = resp.json()["platforms"]["douyin"]["dm"]
    assert dm["kind"] == "chats_30d"
    assert dm["value"] == 7  # 3+4
    assert dm["collected_at"]
