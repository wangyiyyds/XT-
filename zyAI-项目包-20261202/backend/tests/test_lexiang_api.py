from app.config import settings
from app.database import SessionLocal
from app.models import LexiangSource
from tests.conftest import register_user
from tests.test_lexiang_sync import FakeLexiangClient


async def as_admin(client, monkeypatch, phone: str = "13800000631"):
    monkeypatch.setattr(settings, "admin_phones", phone)
    user = await register_user(client, phone, nickname="乐享接口管理员")
    return {"Authorization": f"Bearer {user['access_token']}"}, user["user"]["id"]


async def test_non_admin_forbidden(client, monkeypatch):
    monkeypatch.setattr(settings, "admin_phones", "")
    user = await register_user(client, "13800000632", nickname="普通代理")
    headers = {"Authorization": f"Bearer {user['access_token']}"}
    response = await client.get("/api/v1/lexiang/spaces", headers=headers)
    assert response.status_code == 403


async def test_spaces_unconfigured_returns_503(client, monkeypatch):
    headers, _ = await as_admin(client, monkeypatch, "13800000633")
    monkeypatch.setattr(settings, "lexiang_app_key", "")
    monkeypatch.setattr(settings, "lexiang_app_secret", "")
    response = await client.get("/api/v1/lexiang/spaces", headers=headers)
    assert response.status_code == 503


async def test_spaces_proxy_and_credentials_test(client, monkeypatch):
    headers, _ = await as_admin(client, monkeypatch, "13800000634")
    fake = FakeLexiangClient()
    monkeypatch.setattr(settings, "lexiang_app_key", "k")
    monkeypatch.setattr(settings, "lexiang_app_secret", "s")
    monkeypatch.setattr("app.services.lexiang.get_lexiang_client", lambda: fake)
    monkeypatch.setattr("app.api.routes.lexiang.get_lexiang_client", lambda: fake)

    spaces = await client.get("/api/v1/lexiang/spaces", headers=headers)
    assert spaces.status_code == 200, spaces.text
    assert spaces.json()[0]["space_id"] == "space-1"

    tested = await client.post("/api/v1/lexiang/credentials/test", headers=headers)
    assert tested.status_code == 200, tested.text
    assert tested.json() == {"configured": True, "token_ok": True, "spaces_count": 1}


async def test_binding_create_duplicate_and_sync_trigger(client, monkeypatch):
    headers, agent_id = await as_admin(client, monkeypatch, "13800000635")
    fake = FakeLexiangClient()
    monkeypatch.setattr(settings, "lexiang_app_key", "k")
    monkeypatch.setattr(settings, "lexiang_app_secret", "s")
    monkeypatch.setattr("app.services.lexiang.get_lexiang_client", lambda: fake)
    monkeypatch.setattr("app.services.lexiang_sync.get_lexiang_client", lambda: fake)

    created = await client.post(
        "/api/v1/lexiang/bindings",
        json={"space_id": "space-1", "name": "乐享企业库"},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["sync_state"] == "idle"
    assert body["knowledge_base_id"]

    duplicate = await client.post(
        "/api/v1/lexiang/bindings",
        json={"space_id": "space-1", "name": "重复"},
        headers=headers,
    )
    assert duplicate.status_code == 409

    listed = await client.get("/api/v1/lexiang/bindings", headers=headers)
    assert listed.status_code == 200
    # 测试库跨用例保留，只断言本用例的绑定存在
    assert any(item["space_id"] == "space-1" for item in listed.json()["items"])

    refs: list[str] = []

    def fake_dispatch(binding_id: int, mode: str) -> str:
        refs.append(f"{binding_id}:{mode}")
        return "task-1"

    monkeypatch.setattr("app.api.routes.lexiang.dispatch_lexiang_sync", fake_dispatch)
    triggered = await client.post(
        f"/api/v1/lexiang/bindings/{body['id']}/sync",
        json={"mode": "full"},
        headers=headers,
    )
    assert triggered.status_code == 200, triggered.text
    assert triggered.json()["task_ref"] == "task-1"
    assert refs == [f"{body['id']}:full"]

    missing = await client.post(
        "/api/v1/lexiang/bindings/999999/sync", json={"mode": "incremental"}, headers=headers
    )
    assert missing.status_code == 404

    # running 中的绑定禁止再触发
    async with SessionLocal() as db:
        binding = await db.get(LexiangSource, body["id"])
        binding.sync_state = "running"
        await db.commit()
    busy = await client.post(
        f"/api/v1/lexiang/bindings/{body['id']}/sync",
        json={"mode": "incremental"},
        headers=headers,
    )
    assert busy.status_code == 409

    # 解绑（purge 文档）
    async with SessionLocal() as db:
        binding = await db.get(LexiangSource, body["id"])
        binding.sync_state = "idle"
        await db.commit()
    deleted = await client.delete(f"/api/v1/lexiang/bindings/{body['id']}", headers=headers)
    assert deleted.status_code == 200, deleted.text
    async with SessionLocal() as db:
        assert await db.get(LexiangSource, body["id"]) is None

    # 自动代建的全局知识库随之清理，避免影响共享测试库的隔离断言
    kb_cleanup = await client.delete(
        f"/api/v1/knowledge-bases/{body['knowledge_base_id']}", headers=headers
    )
    assert kb_cleanup.status_code == 200, kb_cleanup.text
