from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select

from app.database import SessionLocal
from app.models import PublishRecord, VideoTask, utc_now
from tests.test_publish_browser import PLATFORM_CAPS, _auth_and_video, _browser_account


async def test_preferences_default_all_on_and_roundtrip(client, monkeypatch) -> None:
    """无偏好行 = 四平台全开；PUT 往返；非法码 422；路由顺序回归（不被 /{record_id} 吞）"""
    headers, _agent_id, _video_id = await _auth_and_video(client, monkeypatch, "13800010011")

    resp = await client.get("/api/v1/publish/preferences", headers=headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["platforms"] == {
        "douyin": True,
        "kuaishou": True,
        "wechat": True,
        "xiaohongshu": True,
    }

    resp = await client.put(
        "/api/v1/publish/preferences",
        json={"platforms": ["douyin", "kuaishou"]},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["platforms"] == {
        "douyin": True,
        "kuaishou": True,
        "wechat": False,
        "xiaohongshu": False,
    }
    resp = await client.get("/api/v1/publish/preferences", headers=headers)
    assert resp.json()["platforms"]["wechat"] is False

    resp = await client.put(
        "/api/v1/publish/preferences", json={"platforms": ["tiktok"]}, headers=headers
    )
    assert resp.status_code == 422


async def test_one_click_only_enabled_and_bound_platforms(client, monkeypatch) -> None:
    """一键只发「开关开 且 已绑定」的平台；未绑跳过不报错；关掉的平台完全缺席"""
    headers, agent_id, video_id = await _auth_and_video(client, monkeypatch, "13800010012")
    dispatched: list[tuple[int, bool]] = []

    def fake_dispatch(record_id, scheduled_at=None, *, browser=False):
        dispatched.append((record_id, browser))
        return f"fake-{record_id}"

    monkeypatch.setattr("app.api.routes.publishing.dispatch_publish", fake_dispatch)
    async with SessionLocal() as db:
        await _browser_account(db, agent_id, platform="douyin", login_status="valid")

    resp = await client.put(
        "/api/v1/publish/preferences",
        json={"platforms": ["douyin", "kuaishou"]},
        headers=headers,
    )
    assert resp.status_code == 200

    resp = await client.post(
        "/api/v1/publish/one-click",
        json={"video_task_id": video_id, "title": "一键自动化", "hashtags": ["测试"]},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert [i["platform"] for i in data["items"]] == ["douyin"]
    assert data["items"][0]["status"] == "pending"
    # kuaishou 开关开但没绑账号 → skipped；wechat/xiaohongshu 开关关 → 完全缺席
    assert data["skipped"] == [{"platform": "kuaishou", "reason": "unbound"}]
    assert dispatched == [(data["items"][0]["id"], True)]


async def test_one_click_handoff_platform_creates_waiting_manual(client, monkeypatch) -> None:
    """auto_publish=False 的平台：一键发布建 waiting_manual 交接单，不投递、不报错"""
    headers, agent_id, video_id = await _auth_and_video(client, monkeypatch, "13800010013")
    handoff_caps = {
        "platforms": {
            "douyin": {"auto_publish": True},
            "kuaishou": {"auto_publish": True},
            "wechat": {"auto_publish": False},
            "xiaohongshu": {"auto_publish": True},
        }
    }
    monkeypatch.setattr("app.api.routes.publishing.get_capabilities", lambda: handoff_caps)
    dispatched: list[tuple[int, bool]] = []
    monkeypatch.setattr(
        "app.api.routes.publishing.dispatch_publish",
        lambda record_id, scheduled_at=None, *, browser=False: dispatched.append((record_id, browser)),
    )

    resp = await client.post(
        "/api/v1/publish/one-click",
        json={"video_task_id": video_id, "title": "混合能力"},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    by_platform = {i["platform"]: i for i in data["items"]}
    assert "wechat" in by_platform and by_platform["wechat"]["status"] == "waiting_manual"
    assert by_platform["wechat"]["manual_handoff_json"].get("creator_upload_url")
    # 其余 auto 平台未绑定 → skipped，不影响 wechat 建单
    assert {s["platform"] for s in data["skipped"]} == {"douyin", "kuaishou", "xiaohongshu"}
    assert dispatched == []  # waiting_manual 不投递


async def test_one_click_repeat_is_idempotent_no_redispatch(client, monkeypatch) -> None:
    """连点两次：复用同一记录、不新建、不重复投递（账号风控防双发）"""
    headers, agent_id, video_id = await _auth_and_video(client, monkeypatch, "13800010014")
    dispatched: list[tuple[int, bool]] = []
    monkeypatch.setattr(
        "app.api.routes.publishing.dispatch_publish",
        lambda record_id, scheduled_at=None, *, browser=False: dispatched.append((record_id, browser)),
    )
    async with SessionLocal() as db:
        await _browser_account(db, agent_id, platform="douyin", login_status="valid")

    first = await client.post(
        "/api/v1/publish/one-click",
        json={"video_task_id": video_id, "title": "防双发"},
        headers=headers,
    )
    assert first.status_code == 200, first.text
    first_items = first.json()["items"]
    assert len(dispatched) == 1

    second = await client.post(
        "/api/v1/publish/one-click",
        json={"video_task_id": video_id, "title": "防双发"},
        headers=headers,
    )
    assert second.status_code == 200, second.text
    second_items = second.json()["items"]
    assert [i["id"] for i in second_items] == [i["id"] for i in first_items]
    # 复用的 pending 记录不再重投、库里仍只有一条
    assert len(dispatched) == 1
    async with SessionLocal() as db:
        count = await db.scalar(
            select(func.count(PublishRecord.id)).where(PublishRecord.video_task_id == video_id)
        )
    assert count == 1


async def test_one_click_video_not_ready_409(client, monkeypatch) -> None:
    headers, _agent_id, video_id = await _auth_and_video(client, monkeypatch, "13800010015")
    async with SessionLocal() as db:
        video = await db.get(VideoTask, video_id)
        video.status = "processing"
        await db.commit()
    resp = await client.post(
        "/api/v1/publish/one-click",
        json={"video_task_id": video_id, "title": "还没好"},
        headers=headers,
    )
    assert resp.status_code == 409
    # 共享 test.db：必须还原 completed，否则残留 processing 任务会被后续
    # test_task_recovery 的 recover_orphan_tasks 扫到，污染它的全局断言
    async with SessionLocal() as db:
        video = await db.get(VideoTask, video_id)
        video.status = "completed"
        await db.commit()


async def test_metrics_summary_aggregation_and_window(client, monkeypatch) -> None:
    """平台账号页数据块：逐平台汇总+逐账号明细；超30天旧记录排除"""
    headers, agent_id, video_id = await _auth_and_video(client, monkeypatch, "13800010017")
    async with SessionLocal() as db:
        account = await _browser_account(db, agent_id, platform="douyin", login_status="valid")
        now = utc_now()
        db.add(
            PublishRecord(
                video_task_id=video_id,
                agent_id=agent_id,
                social_account_id=account.id,
                platform="douyin",
                title="新鲜数据",
                status="published",
                metrics_json={
                    "views": 1200,
                    "likes": 30,
                    "comments": 5,
                    "shares": 2,
                    "last_synced_at": now.isoformat(),
                },
                created_at=now,
            )
        )
        db.add(
            PublishRecord(
                video_task_id=video_id,
                agent_id=agent_id,
                social_account_id=account.id,
                platform="douyin",
                title="过期旧数据",
                status="published",
                metrics_json={"views": 99999, "likes": 999},
                created_at=now - timedelta(days=45),
            )
        )
        await db.commit()

    resp = await client.get("/api/v1/publish/metrics-summary", headers=headers)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["days"] == 30
    douyin = data["platforms"]["douyin"]
    # 45 天前的记录不进汇总（采集器不回采，计入会误导）
    assert douyin["works"] == 1 and douyin["views"] == 1200
    assert douyin["likes"] == 30 and douyin["comments"] == 5 and douyin["shares"] == 2
    assert douyin["last_synced_at"]
    assert douyin["accounts"][0]["account_id"] == account.id
    assert douyin["accounts"][0]["works"] == 1
    assert len(douyin["items"]) == 1 and douyin["items"][0]["title"] == "新鲜数据"
    # 恒含四平台键
    for empty in ("kuaishou", "wechat", "xiaohongshu"):
        assert data["platforms"][empty]["works"] == 0
        assert data["platforms"][empty]["accounts"] == []

    resp = await client.get("/api/v1/publish/metrics-summary?days=91", headers=headers)
    assert resp.status_code == 422  # 1..90 之外拒绝


async def test_one_click_all_disabled_returns_empty(client, monkeypatch) -> None:
    headers, _agent_id, video_id = await _auth_and_video(client, monkeypatch, "13800010016")
    resp = await client.put(
        "/api/v1/publish/preferences", json={"platforms": []}, headers=headers
    )
    assert resp.status_code == 200, resp.text
    assert all(value is False for value in resp.json()["platforms"].values())

    dispatched: list[tuple[int, bool]] = []
    monkeypatch.setattr(
        "app.api.routes.publishing.dispatch_publish",
        lambda record_id, scheduled_at=None, *, browser=False: dispatched.append((record_id, browser)),
    )
    async with SessionLocal() as db:
        await _browser_account(db, _agent_id, platform="douyin", login_status="valid")
    resp = await client.post(
        "/api/v1/publish/one-click",
        json={"video_task_id": video_id, "title": "全关"},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"items": [], "skipped": []}
    assert dispatched == []
