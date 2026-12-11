from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select

from app.api.routes.publishing import PLATFORM_HANDOFF
from app.database import SessionLocal
from app.models import PublishRecord, VideoTask, utc_now
from tests.test_publish_browser import PLATFORM_CAPS, _auth_and_video, _browser_account


def _capture_dispatch(monkeypatch) -> list[tuple[int, bool]]:
    """手动模式核心不变量：dispatch_publish 必须零调用。"""
    dispatched: list[tuple[int, bool]] = []
    monkeypatch.setattr(
        "app.api.routes.publishing.dispatch_publish",
        lambda record_id, scheduled_at=None, *, browser=False: dispatched.append((record_id, browser)),
    )
    return dispatched


async def test_manual_mode_forces_waiting_manual_despite_auto_caps(client, monkeypatch) -> None:
    """四平台能力全开时 mode="manual" 仍强制交接单：免绑账号、不投递、物料齐全。"""
    headers, _agent_id, video_id = await _auth_and_video(client, monkeypatch, "13800010041")
    assert all(cap["auto_publish"] for cap in PLATFORM_CAPS["platforms"].values())
    dispatched = _capture_dispatch(monkeypatch)

    resp = await client.post(
        "/api/v1/publish",
        json={
            "video_task_id": video_id,
            "platforms": ["douyin", "wechat"],
            "title": "手动发布",
            "hashtags": ["测试"],
            "mode": "manual",
        },
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    items = resp.json()["items"]
    assert {i["platform"] for i in items} == {"douyin", "wechat"}
    for item in items:
        assert item["status"] == "waiting_manual"
        assert item["social_account_id"] is None
        handoff = item["manual_handoff_json"]
        assert handoff["creator_upload_url"] == PLATFORM_HANDOFF[item["platform"]]["creator_upload_url"]
        assert handoff["platform_label"] == PLATFORM_HANDOFF[item["platform"]]["label"]
        assert handoff["instructions"]
        assert handoff["video_url"] == "https://media.test/v.mp4"
        assert handoff["title"] == "手动发布"
        assert handoff["hashtags"] == "#测试"  # _join_hashtags 口径
    assert dispatched == []


async def test_manual_mode_unbound_no_409_auto_semantics_unchanged(client, monkeypatch) -> None:
    """守护旧语义：同条件默认 mode 未绑账号仍整批 409；mode="manual" 不 409。"""
    headers, _agent_id, video_id = await _auth_and_video(client, monkeypatch, "13800010042")
    _capture_dispatch(monkeypatch)

    resp = await client.post(
        "/api/v1/publish",
        json={"video_task_id": video_id, "platforms": ["douyin"], "title": "自动旧语义"},
        headers=headers,
    )
    assert resp.status_code == 409, resp.text  # auto + 未绑账号 → 409 不变

    resp = await client.post(
        "/api/v1/publish",
        json={"video_task_id": video_id, "platforms": ["douyin"], "title": "手动旧语义", "mode": "manual"},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["items"][0]["status"] == "waiting_manual"


async def test_manual_mode_idempotent_repeat(client, monkeypatch) -> None:
    """连点两次手动发布：复用同一记录，不新建、不投递。"""
    headers, _agent_id, video_id = await _auth_and_video(client, monkeypatch, "13800010043")
    dispatched = _capture_dispatch(monkeypatch)
    payload = {"video_task_id": video_id, "platforms": ["douyin"], "title": "防重复", "mode": "manual"}

    first = await client.post("/api/v1/publish", json=payload, headers=headers)
    assert first.status_code == 201, first.text
    second = await client.post("/api/v1/publish", json=payload, headers=headers)
    assert second.status_code == 201, second.text
    assert [i["id"] for i in second.json()["items"]] == [i["id"] for i in first.json()["items"]]

    async with SessionLocal() as db:
        count = await db.scalar(
            select(func.count(PublishRecord.id)).where(PublishRecord.video_task_id == video_id)
        )
    assert count == 1
    assert dispatched == []


async def test_manual_coexists_with_pending_auto_record(client, monkeypatch) -> None:
    """先一键（pending 自动记录）再手动：新建 waiting_manual 并行共存，原记录不动、不重复投递。"""
    headers, agent_id, video_id = await _auth_and_video(client, monkeypatch, "13800010044")
    dispatched = _capture_dispatch(monkeypatch)
    async with SessionLocal() as db:
        account = await _browser_account(db, agent_id, platform="douyin", login_status="valid")

    auto = await client.post(
        "/api/v1/publish",
        json={"video_task_id": video_id, "platforms": ["douyin"], "title": "先自动"},
        headers=headers,
    )
    assert auto.status_code == 201, auto.text
    auto_record = auto.json()["items"][0]
    assert auto_record["status"] == "pending"
    assert dispatched == [(auto_record["id"], True)]

    manual = await client.post(
        "/api/v1/publish",
        json={"video_task_id": video_id, "platforms": ["douyin"], "title": "后手动", "mode": "manual"},
        headers=headers,
    )
    assert manual.status_code == 201, manual.text
    manual_record = manual.json()["items"][0]
    assert manual_record["status"] == "waiting_manual"
    assert manual_record["id"] != auto_record["id"]  # manual scope 不含 pending → 新建共存
    assert len(dispatched) == 1  # waiting_manual 不投递

    async with SessionLocal() as db:
        original = await db.get(PublishRecord, auto_record["id"])
        assert original is not None and original.status == "pending"
        assert original.social_account_id == account.id


async def test_manual_rejects_account_ids_or_scheduled(client, monkeypatch) -> None:
    """mode="manual" 携带 account_ids / scheduled_at → 422（交接单不按账号扇出、不排期）。"""
    headers, _agent_id, video_id = await _auth_and_video(client, monkeypatch, "13800010045")
    _capture_dispatch(monkeypatch)
    base = {"video_task_id": video_id, "platforms": ["douyin"], "title": "防御", "mode": "manual"}

    resp = await client.post("/api/v1/publish", json={**base, "account_ids": [1]}, headers=headers)
    assert resp.status_code == 422, resp.text

    future = (utc_now() + timedelta(hours=2)).isoformat()
    resp = await client.post(
        "/api/v1/publish", json={**base, "scheduled_at": future}, headers=headers
    )
    assert resp.status_code == 422, resp.text


async def test_manual_video_not_ready_409(client, monkeypatch) -> None:
    headers, _agent_id, video_id = await _auth_and_video(client, monkeypatch, "13800010046")
    _capture_dispatch(monkeypatch)
    async with SessionLocal() as db:
        video = await db.get(VideoTask, video_id)
        video.status = "processing"
        await db.commit()
    resp = await client.post(
        "/api/v1/publish",
        json={"video_task_id": video_id, "platforms": ["douyin"], "title": "还没好", "mode": "manual"},
        headers=headers,
    )
    assert resp.status_code == 409
    # 共享 test.db：必须还原 completed，否则残留 processing 任务会被后续
    # test_task_recovery 的 recover_orphan_tasks 扫到，污染它的全局断言
    async with SessionLocal() as db:
        video = await db.get(VideoTask, video_id)
        video.status = "completed"
        await db.commit()


async def test_manual_complete_closed_loop(client, monkeypatch) -> None:
    """waiting_manual → manual-complete → published；再点手动发布复用该行不新建。"""
    headers, _agent_id, video_id = await _auth_and_video(client, monkeypatch, "13800010047")
    _capture_dispatch(monkeypatch)
    created = await client.post(
        "/api/v1/publish",
        json={"video_task_id": video_id, "platforms": ["douyin"], "title": "闭环", "mode": "manual"},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    record_id = created.json()["items"][0]["id"]

    resp = await client.post(f"/api/v1/publish/{record_id}/manual-complete", headers=headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "published"
    assert resp.json()["published_at"]

    again = await client.post(
        "/api/v1/publish",
        json={"video_task_id": video_id, "platforms": ["douyin"], "title": "闭环", "mode": "manual"},
        headers=headers,
    )
    assert again.status_code == 201, again.text
    # manual 幂等 scope 含 published：复用同一行，库里仍只有一条
    assert [i["id"] for i in again.json()["items"]] == [record_id]
    async with SessionLocal() as db:
        count = await db.scalar(
            select(func.count(PublishRecord.id)).where(PublishRecord.video_task_id == video_id)
        )
    assert count == 1


async def test_manual_waiting_manual_not_reusable_by_auto(client, monkeypatch) -> None:
    """反向交叉：先建 waiting_manual 再走默认 auto（未绑账号）→ 手动行不被 auto scope 吞掉，仍 409。"""
    headers, _agent_id, video_id = await _auth_and_video(client, monkeypatch, "13800010048")
    _capture_dispatch(monkeypatch)
    manual = await client.post(
        "/api/v1/publish",
        json={"video_task_id": video_id, "platforms": ["douyin"], "title": "先手动", "mode": "manual"},
        headers=headers,
    )
    assert manual.status_code == 201, manual.text

    resp = await client.post(
        "/api/v1/publish",
        json={"video_task_id": video_id, "platforms": ["douyin"], "title": "再自动"},
        headers=headers,
    )
    assert resp.status_code == 409  # auto 路径要求绑账号，与已有手动单无关
