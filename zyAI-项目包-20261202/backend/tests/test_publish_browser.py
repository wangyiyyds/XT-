from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import select

from app.config import settings
from app.database import SessionLocal
from app.models import (
    Agent,
    BrowserLoginSession,
    Conversation,
    PublishRecord,
    Script,
    SocialAccount,
    Topic,
    VideoTask,
    utc_now,
)
from app.services.browser import login_flow, runtime
from tests.conftest import register_user

PLATFORM_CAPS = {
    "platforms": {
        "douyin": {"auto_publish": True},
        "kuaishou": {"auto_publish": True},
        "wechat": {"auto_publish": True},
        "xiaohongshu": {"auto_publish": True},
    }
}


async def _auth_and_video(client, monkeypatch, phone: str) -> tuple[dict, int, int]:
    auth = await register_user(client, phone)
    headers = {"Authorization": f"Bearer {auth['access_token']}"}
    async with SessionLocal() as db:
        agent = await db.scalar(select(Agent).where(Agent.phone == phone))
        assert agent is not None
        topic = Topic(agent_id=agent.id, title="测试选题", raw_input="t")
        db.add(topic)
        await db.flush()
        conv = Conversation(topic_id=topic.id, agent_id=agent.id, messages_json=[])
        db.add(conv)
        await db.flush()
        script = Script(
            topic_id=topic.id,
            conversation_id=conv.id,
            agent_id=agent.id,
            title="测试脚本",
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
            video_url="https://media.test/v.mp4",
            video_object_key="videos/v.mp4",
            thumbnail_object_key="videos/c.jpg",
        )
        db.add(video)
        await db.commit()
        video_id = video.id
        agent_id = agent.id
    monkeypatch.setattr("app.api.routes.publishing.get_capabilities", lambda: PLATFORM_CAPS)
    return headers, agent_id, video_id


async def _browser_account(
    db, agent_id: int, *, platform: str = "douyin", login_status: str = "valid", nickname: str = "号A"
) -> SocialAccount:
    account = SocialAccount(
        agent_id=agent_id,
        platform=platform,
        platform_uid=f"pending:{nickname}",
        platform_nickname=nickname,
        access_token_encrypted="placeholder",
        scope="browser_session",
        auth_mode="browser",
        login_status=login_status,
        last_login_at=utc_now() if login_status == "valid" else None,
    )
    db.add(account)
    await db.commit()
    await db.refresh(account)
    return account


async def test_browser_disabled_returns_503(client, monkeypatch) -> None:
    auth = await register_user(client, "13800010001")
    headers = {"Authorization": f"Bearer {auth['access_token']}"}
    monkeypatch.setattr(settings, "browser_enabled", False)
    resp = await client.post(
        "/api/v1/browser/accounts", json={"platform": "douyin"}, headers=headers
    )
    assert resp.status_code == 503


async def test_create_browser_account_and_login_session(client, monkeypatch) -> None:
    auth = await register_user(client, "13800010002")
    headers = {"Authorization": f"Bearer {auth['access_token']}"}
    monkeypatch.setattr(settings, "browser_enabled", True)
    monkeypatch.setattr(runtime, "spawn_login", lambda spec_path: 424242)
    resp = await client.post(
        "/api/v1/browser/accounts",
        json={"platform": "xiaohongshu", "platform_nickname": "小号"},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["auth_mode"] == "browser"
    assert data["login_status"] == "pending_scan"
    assert data["platform_uid"].startswith("pending:")
    async with SessionLocal() as db:
        session = await db.scalar(
            select(BrowserLoginSession).where(
                BrowserLoginSession.social_account_id == data["id"]
            )
        )
        assert session is not None
        assert session.status == "waiting_scan"
        assert session.kind == "login"
        assert session.result_json["pid"] == 424242
        assert session.qr_path and Path(session.qr_path).parent.is_dir()
        # 清理 job 目录
        Path(session.qr_path).parent.mkdir(parents=True, exist_ok=True)


async def test_publish_fanout_and_waiting_login_gate(client, monkeypatch) -> None:
    headers, agent_id, video_id = await _auth_and_video(client, monkeypatch, "13800010003")
    dispatched: list[tuple[int, bool]] = []

    def fake_dispatch(record_id, scheduled_at=None, *, browser=False):
        dispatched.append((record_id, browser))
        return f"fake-{record_id}"

    monkeypatch.setattr("app.api.routes.publishing.dispatch_publish", fake_dispatch)
    async with SessionLocal() as db:
        good = await _browser_account(db, agent_id, login_status="valid", nickname="好号")
        stale = await _browser_account(db, agent_id, login_status="expired", nickname="过期号")

    resp = await client.post(
        "/api/v1/publish",
        json={
            "video_task_id": video_id,
            "platforms": ["douyin"],
            "account_ids": [good.id, stale.id],
            "title": "多号分发",
            "hashtags": ["测试"],
        },
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    items = resp.json()["items"]
    assert len(items) == 2, "account_ids 应扇出为两条记录"
    by_account = {i["social_account_id"]: i for i in items}
    assert by_account[good.id]["status"] == "pending"
    assert by_account[stale.id]["status"] == "waiting_login"
    assert by_account[stale.id]["browser_json"]["error_kind"] == "login_expired"
    # 只有登录有效的账号被投递，且走 browser 队列标志
    assert dispatched == [(by_account[good.id]["id"], True)]

    resp2 = await client.post(
        "/api/v1/publish",
        json={"video_task_id": video_id, "platforms": ["kuaishou"], "title": "默认选号"},
        headers=headers,
    )
    # kuaishou 标记 auto_publish 但未绑定任何账号 → 依旧 409（旧行为保持）
    assert resp2.status_code == 409


async def test_publish_unbound_auto_platform_still_409(client, monkeypatch) -> None:
    headers, agent_id, video_id = await _auth_and_video(client, monkeypatch, "13800010004")
    resp = await client.post(
        "/api/v1/publish",
        json={"video_task_id": video_id, "platforms": ["douyin"], "title": "无账号"},
        headers=headers,
    )
    assert resp.status_code == 409
    assert "绑定" in resp.json()["detail"]


async def test_stale_recheck_with_sqlite_naive_last_login(client, monkeypatch) -> None:
    """回归防护：SQLite 读出的 last_login_at 是 naive（时区标记丢失），
    executor 的 stale 判断若直接 utc_now() - naive 会 TypeError 且协程静默死亡。
    2026-12-09 真实事故复现：记录永远停在 pending、只在控制台留 traceback。"""
    import datetime as dt

    headers, agent_id, video_id = await _auth_and_video(client, monkeypatch, "13800010007")
    monkeypatch.setattr(settings, "browser_enabled", True)
    monkeypatch.setattr("app.api.routes.publishing.dispatch_publish", lambda *a, **k: "never")

    # 用桩替换浏览器子进程：验证整条 executor 前置段（含 stale recheck）跑通
    jobs: list[dict] = []

    def fake_run_blocking(spec_path, timeout):
        spec = json.loads(Path(spec_path).read_text(encoding="utf-8"))
        jobs.append(spec)
        if spec["kind"] == "recheck":
            return {"status": "success", "logged_in": True, "profile": {}, "duration_s": 0.1}
        return {
            "status": "success", "video_id": "v1", "video_url": "https://v/test",
            "pending_review": False, "metrics": {}, "duration_s": 0.1,
        }

    # 执行器统一走 to_thread(run_blocking)（与事件循环策略解耦），桩必须同为同步函数
    monkeypatch.setattr(runtime, "run_blocking", fake_run_blocking)

    async def fake_download(key, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_bytes(b"fake-video")

    monkeypatch.setattr("app.services.storage.storage_service.download", fake_download)

    async with SessionLocal() as db:
        account = await _browser_account(db, agent_id, login_status="valid")
        # 模拟 SQLite 真实读出形态：naive（无 tz 标记）；且置于 stale 阈值之外，强制走 recheck 分支
        account.last_login_at = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=2)).replace(
            tzinfo=None
        )
        await db.commit()

    from app.services.browser.executor import process_browser_publish_record

    async with SessionLocal() as db:
        record = PublishRecord(
            video_task_id=video_id,
            agent_id=agent_id,
            social_account_id=account.id,
            platform="douyin",
            title="naive时区回归单",
            hashtags="",
            status="pending",
        )
        db.add(record)
        await db.commit()
        record_id = record.id

    # 旧代码在这里抛 TypeError；修复后应顺利完成 recheck 并进入发布作业
    await process_browser_publish_record(record_id)

    async with SessionLocal() as db:
        rec = await db.get(PublishRecord, record_id)
        # 桩发布返回的是 recheck 形状的结果（无 video_url）→ 落 failed 属预期，
        # 关键是绝不能停留 pending（说明 stale 段已安全通过）、绝不能炸出 TypeError
        assert rec.status in ("publishing", "failed", "published")
        assert rec.status != "pending"
    kinds = [job["kind"] for job in jobs]
    assert "recheck" in kinds  # stale 判定生效，走到了验活


async def test_login_success_converges_and_requeues(client, monkeypatch) -> None:
    headers, agent_id, video_id = await _auth_and_video(client, monkeypatch, "13800010005")
    monkeypatch.setattr(settings, "browser_enabled", True)
    monkeypatch.setattr(runtime, "spawn_login", lambda spec_path: 777)
    dispatched: list[tuple[int, bool]] = []

    def fake_dispatch(record_id, scheduled_at=None, *, browser=False):
        dispatched.append((record_id, browser))
        return f"fake-{record_id}"

    monkeypatch.setattr("app.tasks.dispatch.dispatch_publish", fake_dispatch)
    monkeypatch.setattr(login_flow, "pid_alive", lambda pid: True)

    async with SessionLocal() as db:
        account = await _browser_account(db, agent_id, login_status="pending_scan")
        record = PublishRecord(
            video_task_id=video_id,
            agent_id=agent_id,
            social_account_id=account.id,
            platform="douyin",
            title="待扫码的单子",
            hashtags="",
            status="waiting_login",
            browser_json={"error_kind": "login_expired"},
        )
        db.add(record)
        await db.commit()
        record_id = record.id
        account_id = account.id
        session = await login_flow.start_login_session(db, account, kind="login")
        session_id = session.id
        job_dir = Path(session.qr_path).parent

    # 模拟 runner 产出成功结果
    (job_dir / "result.json").write_text(
        json.dumps(
            {
                "status": "success",
                "profile": {"platform_uid": "real_uid_9", "nickname": "真名字", "avatar": "https://a/1.png"},
            }
        ),
        encoding="utf-8",
    )

    resp = await client.get(f"/api/v1/browser/login-sessions/{session_id}", headers=headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "success"

    async with SessionLocal() as db:
        account = await db.get(SocialAccount, account_id)
        assert account.login_status == "valid"
        assert account.platform_uid == "real_uid_9"
        assert account.platform_nickname == "真名字"
        record = await db.get(PublishRecord, record_id)
        assert record.status == "pending"
    # 自动重投，且 browser 队列标志
    assert dispatched == [(record_id, True)]
    (job_dir / "result.json").unlink(missing_ok=True)


async def test_retry_waiting_login_starts_session(client, monkeypatch) -> None:
    headers, agent_id, video_id = await _auth_and_video(client, monkeypatch, "13800010006")
    monkeypatch.setattr(settings, "browser_enabled", True)
    monkeypatch.setattr(runtime, "spawn_login", lambda spec_path: 555)
    monkeypatch.setattr(login_flow, "pid_alive", lambda pid: True)
    monkeypatch.setattr(
        "app.api.routes.publishing.dispatch_publish",
        lambda *a, **k: "never",
    )
    async with SessionLocal() as db:
        account = await _browser_account(db, agent_id, login_status="expired")
        record = PublishRecord(
            video_task_id=video_id,
            agent_id=agent_id,
            social_account_id=account.id,
            platform="douyin",
            title="过期待救",
            hashtags="",
            status="waiting_login",
        )
        db.add(record)
        await db.commit()
        record_id = record.id

    resp = await client.post(f"/api/v1/publish/{record_id}/retry", headers=headers)
    assert resp.status_code == 200, resp.text
    # 状态保持 waiting_login（等扫码成功回调才续投）
    assert resp.json()["status"] == "waiting_login"
    async with SessionLocal() as db:
        rec = await db.get(PublishRecord, record_id)
        sessions = list(
            await db.scalars(
                select(BrowserLoginSession).where(
                    BrowserLoginSession.social_account_id == rec.social_account_id
                )
            )
        )
        assert len(sessions) == 1
        assert sessions[0].status == "waiting_scan"
