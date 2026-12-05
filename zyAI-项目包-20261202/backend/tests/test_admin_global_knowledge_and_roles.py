from types import SimpleNamespace

from app.api.routes.topics import _role_aware_context
from app.config import settings
from tests.conftest import register_user


async def test_admin_global_default_knowledge_is_inherited_and_used(client):
    admin_phone = "13800000891"
    original_admin_phones = settings.admin_phones
    admin_headers = None
    base_id = None
    settings.admin_phones = admin_phone
    try:
        admin = await register_user(client, admin_phone, nickname="本地管理员")
        admin_headers = {"Authorization": f"Bearer {admin['access_token']}"}
        assert admin["user"]["is_admin"] is True
        created = await client.post(
            "/api/v1/knowledge-bases",
            json={
                "name": "企业公共事实",
                "description": "全体代理默认使用",
                "scope": "global",
                "category": "enterprise",
                "is_default": True,
            },
            headers=admin_headers,
        )
        assert created.status_code == 201, created.text
        base_id = created.json()["id"]
        document = await client.post(
            f"/api/v1/knowledge-bases/{base_id}/documents",
            json={"title": "产品事实", "content": "星河引擎支持团队知识协作与内容方案生成。"},
            headers=admin_headers,
        )
        assert document.status_code == 201, document.text

        agent = await register_user(client, "13800000892", nickname="普通代理")
        headers = {"Authorization": f"Bearer {agent['access_token']}"}
        listed = await client.get("/api/v1/knowledge-bases", headers=headers)
        inherited = next(item for item in listed.json()["items"] if item["id"] == base_id)
        assert inherited["inherited"] is True
        topic = await client.post(
            "/api/v1/topics",
            json={"raw_input": "介绍星河引擎的团队知识协作能力", "knowledge_base_ids": []},
            headers=headers,
        )
        assert topic.status_code == 201, topic.text
        usage = topic.json()["knowledge_usage_json"]
        assert usage["selected_base_count"] == 1
        assert usage["used_fragment_count"] >= 1
    finally:
        if admin_headers is not None and base_id is not None:
            deleted = await client.delete(
                f"/api/v1/knowledge-bases/{base_id}", headers=admin_headers
            )
            assert deleted.status_code == 200, deleted.text
        settings.admin_phones = original_admin_phones


async def test_non_admin_cannot_create_global_knowledge_and_role_is_mandatory_context(client):
    agent = await register_user(client, "13800000893", nickname="角色代理")
    headers = {"Authorization": f"Bearer {agent['access_token']}"}
    denied = await client.post(
        "/api/v1/knowledge-bases",
        json={"name": "越权公共库", "scope": "global", "category": "enterprise", "is_default": True},
        headers=headers,
    )
    assert denied.status_code == 403
    legacy_update = await client.patch(
        "/api/v1/auth/me",
        json={
            "role_key": "senior_developer",
            "role_title": "20年资深开发工程师",
            "role_description": "专注系统架构、工程质量、故障治理与长期可维护性。",
        },
        headers=headers,
    )
    assert legacy_update.status_code == 422
    current = await client.get("/api/v1/auth/me", headers=headers)
    context = _role_aware_context(SimpleNamespace(**current.json()), "资料片段")
    assert "测试创作角色" in context
    assert "必须贯穿本次输出" in context
    assert "资料片段" in context
