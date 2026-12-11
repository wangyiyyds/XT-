from datetime import datetime, timedelta, timezone

from app.database import SessionLocal
from app.models import PublishMetricSnapshot, SocialAccount, utc_now
from tests.conftest import register_user
from tests.test_metric_snapshots import _make_publish_record


async def _user(client, request, suffix: str) -> tuple[int, dict]:
    phone = f"13898{abs(hash((request.node.name, suffix))) % 1000000:06d}"
    data = await register_user(client, phone, nickname=f"趋势用户{suffix}")
    return data["user"]["id"], {"Authorization": f"Bearer {data['access_token']}"}


async def _add_snapshot(record_id, agent_id, platform, captured_at, values, source="sync"):
    async with SessionLocal() as db:
        db.add(
            PublishMetricSnapshot(
                publish_record_id=record_id,
                agent_id=agent_id,
                platform=platform,
                captured_at=captured_at,
                created_at=utc_now(),
                source=source,
                **values,
            )
        )
        await db.commit()


async def test_publish_metrics_list_is_agent_scoped(client, request):
    agent_a, headers_a = await _user(client, request, "a")
    agent_b, headers_b = await _user(client, request, "b")
    record_a, _ = await _make_publish_record(agent_a)
    record_b, _ = await _make_publish_record(agent_b)

    now = datetime.now(timezone.utc)
    await _add_snapshot(record_a, agent_a, "douyin", now - timedelta(days=3), {
        "views": 100, "likes": 10, "comments": 4, "shares": 2,
    })
    await _add_snapshot(record_a, agent_a, "douyin", now - timedelta(days=1), {
        "views": 160, "likes": 15, "comments": 4, "shares": 5,
    })
    await _add_snapshot(record_b, agent_b, "douyin", now - timedelta(days=2), {
        "views": 999, "likes": 99, "comments": 9, "shares": 9,
    })

    response = await client.get(
        "/api/v1/dashboard/publish-metrics", params={"range": "30d"}, headers=headers_a
    )
    assert response.status_code == 200, response.text
    body = response.json()
    ids = [item["record_id"] for item in body["items"]]
    assert record_a in ids
    assert record_b not in ids

    item = next(row for row in body["items"] if row["record_id"] == record_a)
    assert item["snapshot_count"] == 2
    assert item["latest"] == {"views": 160, "likes": 15, "comments": 4, "shares": 5}
    assert item["delta"] == {"views": 60, "likes": 5, "comments": 0, "shares": 3}
    assert item["has_error"] is False
    assert body["data_mode"] == "live"

    # B 的列表里看不到 A 的记录
    response_b = await client.get(
        "/api/v1/dashboard/publish-metrics", params={"range": "30d"}, headers=headers_b
    )
    assert record_a not in [row["record_id"] for row in response_b.json()["items"]]


async def test_publish_metrics_single_snapshot_and_empty_latest(client, request):
    agent_id, headers = await _user(client, request, "single")
    record_single, _ = await _make_publish_record(agent_id)
    record_empty, account_id = await _make_publish_record(agent_id)

    now = datetime.now(timezone.utc)
    await _add_snapshot(record_single, agent_id, "douyin", now - timedelta(days=2), {
        "views": 50, "likes": 5, "comments": 1, "shares": 0,
    })
    # 无快照记录：last_synced_at 应回退 metrics_json，latest 全 0，delta 为 null
    async with SessionLocal() as db:
        from sqlalchemy import update

        await db.execute(
            update(SocialAccount)
            .where(SocialAccount.id == account_id)
            .values(metadata_json={"last_sync_error": "token 过期"})
        )
        from app.models import PublishRecord

        await db.execute(
            update(PublishRecord)
            .where(PublishRecord.id == record_empty)
            .values(
                metrics_json={
                    "views": 7,
                    "last_synced_at": "2026-12-01T08:00:00+00:00",
                }
            )
        )
        await db.commit()

    body = (
        await client.get(
            "/api/v1/dashboard/publish-metrics", params={"range": "30d"}, headers=headers
        )
    ).json()
    by_id = {row["record_id"]: row for row in body["items"]}

    single = by_id[record_single]
    assert single["delta"] is None
    assert single["latest"]["views"] == 50

    empty = by_id[record_empty]
    assert empty["snapshot_count"] == 0
    assert empty["latest"] == {"views": 0, "likes": 0, "comments": 0, "shares": 0}
    assert empty["delta"] is None
    assert empty["last_synced_at"].startswith("2026-12-01T08:00:00")
    assert empty["has_error"] is True


async def test_trend_window_filter_and_ordering(client, request):
    agent_id, headers = await _user(client, request, "trend")
    record_id, _ = await _make_publish_record(agent_id)
    now = datetime.now(timezone.utc)
    today_point = now.replace(hour=0, minute=30, second=0, microsecond=0)
    await _add_snapshot(record_id, agent_id, "douyin", today_point, {
        "views": 300, "likes": 30, "comments": 9, "shares": 3,
    })
    await _add_snapshot(record_id, agent_id, "douyin", now - timedelta(days=10), {
        "views": 200, "likes": 20, "comments": 6, "shares": 2,
    })
    await _add_snapshot(record_id, agent_id, "douyin", now - timedelta(days=60), {
        "views": 100, "likes": 10, "comments": 3, "shares": 1,
    })

    weekly = (
        await client.get(
            f"/api/v1/dashboard/publish-metrics/{record_id}/trend",
            params={"range": "7d"},
            headers=headers,
        )
    ).json()
    assert [item["views"] for item in weekly["items"]] == [300]
    assert weekly["snapshot_total"] == 3
    assert weekly["range"] == "7d"

    monthly = (
        await client.get(
            f"/api/v1/dashboard/publish-metrics/{record_id}/trend",
            params={"range": "30d"},
            headers=headers,
        )
    ).json()
    assert [item["views"] for item in monthly["items"]] == [200, 300]  # 升序
    assert monthly["items"][0]["source"] == "sync"

    every = (
        await client.get(
            f"/api/v1/dashboard/publish-metrics/{record_id}/trend",
            params={"range": "all"},
            headers=headers,
        )
    ).json()
    assert [item["views"] for item in every["items"]] == [100, 200, 300]
    assert every["last_synced_at"] is not None


async def test_trend_access_control(client, request):
    agent_a, headers_a = await _user(client, request, "owner")
    _agent_b, headers_b = await _user(client, request, "stranger")
    record_id, _ = await _make_publish_record(agent_a)

    owned = await client.get(
        f"/api/v1/dashboard/publish-metrics/{record_id}/trend", headers=headers_a
    )
    assert owned.status_code == 200

    anonymous = await client.get(f"/api/v1/dashboard/publish-metrics/{record_id}/trend")
    assert anonymous.status_code == 401

    # 登录了但记录属于别人 → 404
    foreign = await client.get(
        f"/api/v1/dashboard/publish-metrics/{record_id}/trend", headers=headers_b
    )
    assert foreign.status_code == 404, foreign.text


async def test_platform_stats_always_lists_four_platforms(client, request):
    """数据看板平台表现恒含四平台行（含小红书），不再硬编码三平台；无记录也显示 0"""
    agent_id, headers = await _user(client, request, "stats")
    await _make_publish_record(agent_id, platform="xiaohongshu")

    resp = await client.get(
        "/api/v1/dashboard/platform-stats", params={"range": "30d"}, headers=headers
    )
    assert resp.status_code == 200, resp.text
    items = resp.json()["items"]
    assert [i["platform"] for i in items] == ["douyin", "kuaishou", "wechat", "xiaohongshu"]
    assert items[3]["publishes"] == 1
    assert items[0]["publishes"] == 0  # 空平台占位行照旧存在
