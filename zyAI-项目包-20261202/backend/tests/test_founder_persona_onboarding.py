from __future__ import annotations

from sqlalchemy import select

from app.config import settings
from app.database import SessionLocal
from app.models import Agent
from tests.conftest import submit_registration_application


def complete_persona_payload() -> dict:
    return {
        "name": "老周·AI职业规划师",
        "onboarding_step": 1,
        "positioning": {
            "identity_labels": ["资深开发者", "职业规划师"],
            "expertise": "AI应用开发与职业转型",
            "experience_years": 14,
            "audience": "希望进入AI行业的求职者及其家长",
        },
        "local_trust": {"city": "河北省 / 廊坊市 / 三河市"},
    }


async def test_proxy_cannot_generate_until_founder_persona_is_activated(client):
    phone = "13800000971"
    await submit_registration_application(client, phone, nickname="待建角色代理")
    async with SessionLocal() as db:
        agent = await db.scalar(select(Agent).where(Agent.phone == phone))
        assert agent is not None
        agent.status = "active"
        agent.runtime_enabled = True
        await db.commit()

    login = await client.post(
        "/api/v1/auth/login",
        json={"phone": phone, "password": "Password123"},
    )
    assert login.status_code == 200, login.text
    assert login.json()["user"]["role_ready"] is False
    assert login.json()["user"]["role_title"] == ""
    assert login.json()["user"]["role_description"] == ""
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    blocked = await client.post(
        "/api/v1/topics",
        json={"raw_input": "生成一条AI职业教育短视频选题"},
        headers=headers,
    )
    assert blocked.status_code == 409, blocked.text
    assert blocked.json()["detail"]["code"] == "persona_required"
    assert blocked.json()["detail"]["redirect"] == "/profile/role"

    initial = await client.get("/api/v1/personas/me", headers=headers)
    assert initial.status_code == 200, initial.text
    assert initial.json()["status"] == "draft"
    assert initial.json()["version"] == 0
    assert initial.json()["onboarding_step"] == 1

    incomplete = await client.post("/api/v1/personas/me/activate", headers=headers)
    assert incomplete.status_code == 422, incomplete.text

    payload = complete_persona_payload()
    preview = await client.post("/api/v1/personas/me/preview", json=payload, headers=headers)
    assert preview.status_code == 200, preview.text
    assert all(preview.json()["checklist"].values())
    assert "14年从业经验" in preview.json()["compiled_description"]
    assert "河北省 / 廊坊市 / 三河市" in preview.json()["compiled_description"]

    saved = await client.put("/api/v1/personas/me/draft", json=payload, headers=headers)
    assert saved.status_code == 200, saved.text
    assert saved.json()["onboarding_step"] == 1
    activated = await client.post("/api/v1/personas/me/activate", headers=headers)
    assert activated.status_code == 200, activated.text
    assert activated.json()["status"] == "active"
    assert activated.json()["version"] == 1
    assert activated.json()["onboarding_step"] == 7

    me = await client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200, me.text
    assert me.json()["role_ready"] is True
    assert me.json()["role_title"] == payload["name"]
    assert "AI应用开发与职业转型" in me.json()["role_description"]

    generated = await client.post(
        "/api/v1/topics",
        json={"raw_input": "生成一条AI职业教育短视频选题"},
        headers=headers,
    )
    assert generated.status_code == 201, generated.text

    versions = await client.get("/api/v1/personas/me/versions", headers=headers)
    assert versions.status_code == 200, versions.text
    assert [item["version"] for item in versions.json()] == [1]


async def test_legacy_role_fields_cannot_bypass_persona_onboarding(client):
    phone = "13800000972"
    await submit_registration_application(client, phone, nickname="旧接口绕过测试")
    async with SessionLocal() as db:
        agent = await db.scalar(select(Agent).where(Agent.phone == phone))
        assert agent is not None
        agent.status = "active"
        agent.runtime_enabled = True
        await db.commit()

    login = await client.post(
        "/api/v1/auth/login",
        json={"phone": phone, "password": "Password123"},
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    legacy_update = await client.patch(
        "/api/v1/auth/me",
        json={
            "role_key": "senior_developer",
            "role_title": "系统预置开发工程师",
            "role_description": "试图通过旧角色接口绕过创始人IP填写流程。",
        },
        headers=headers,
    )
    assert legacy_update.status_code == 422, legacy_update.text

    me = await client.get("/api/v1/auth/me", headers=headers)
    assert me.json()["role_ready"] is False
    blocked = await client.post(
        "/api/v1/topics",
        json={"raw_input": "这个请求仍然应该被拦截"},
        headers=headers,
    )
    assert blocked.status_code == 409


async def test_admin_without_persona_can_manage_but_cannot_generate(client):
    phone = "13800000973"
    original_admin_phones = settings.admin_phones
    settings.admin_phones = phone
    try:
        registered = await submit_registration_application(
            client,
            phone,
            nickname="未建角色管理员",
        )
        assert registered["user"]["is_admin"] is True
        assert registered["user"]["role_ready"] is False
        headers = {"Authorization": f"Bearer {registered['access_token']}"}

        management = await client.get("/api/v1/admin/applications", headers=headers)
        assert management.status_code == 200, management.text

        blocked = await client.post(
            "/api/v1/topics",
            json={"raw_input": "管理员也不能绕过角色直接生成内容"},
            headers=headers,
        )
        assert blocked.status_code == 409, blocked.text
        assert blocked.json()["detail"]["code"] == "persona_required"
    finally:
        settings.admin_phones = original_admin_phones
