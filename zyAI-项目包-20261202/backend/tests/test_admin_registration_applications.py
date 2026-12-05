from app.config import settings
from tests.conftest import register_user, submit_registration_application


async def test_admin_can_list_review_and_approve_registration_applications(client):
    admin_phone = "13800000921"
    original_admin_phones = settings.admin_phones
    settings.admin_phones = admin_phone
    try:
        admin = await register_user(client, admin_phone, nickname="注册审核管理员")
        admin_headers = {"Authorization": f"Bearer {admin['access_token']}"}

        first = await submit_registration_application(
            client,
            "13800000922",
            nickname="待审核甲",
        )
        second = await submit_registration_application(
            client,
            "13800000923",
            nickname="待审核乙",
        )

        listed = await client.get(
            "/api/v1/admin/applications",
            params={"status": "pending"},
            headers=admin_headers,
        )
        assert listed.status_code == 200, listed.text
        body = listed.json()
        item_ids = [item["id"] for item in body["items"]]
        assert second["application_id"] in item_ids
        assert first["application_id"] in item_ids
        assert item_ids.index(second["application_id"]) < item_ids.index(first["application_id"])
        assert all("password_hash" not in item for item in body["items"])

        detail = await client.get(
            f"/api/v1/admin/applications/{first['application_id']}",
            headers=admin_headers,
        )
        assert detail.status_code == 200
        assert detail.json()["phone"] == "13800000922"
        assert detail.json()["status"] == "pending"
        assert detail.json()["runtime_enabled"] is False

        ordinary = await register_user(client, "13800000924", nickname="普通用户")
        denied = await client.get(
            "/api/v1/admin/applications",
            headers={"Authorization": f"Bearer {ordinary['access_token']}"},
        )
        assert denied.status_code == 403

        anonymous = await client.get("/api/v1/admin/applications")
        assert anonymous.status_code == 401

        approved = await client.patch(
            f"/api/v1/admin/applications/{first['application_id']}/approve",
            headers=admin_headers,
        )
        assert approved.status_code == 200, approved.text
        assert approved.json()["status"] == "active"
        assert approved.json()["runtime_enabled"] is True
        assert approved.json()["runtime_status_changed_by_agent_id"] == admin["user"]["id"]

        login = await client.post(
            "/api/v1/auth/login",
            json={"phone": "13800000922", "password": "Password123"},
        )
        assert login.status_code == 200, login.text
        assert login.json()["user"]["status"] == "active"

        repeated = await client.patch(
            f"/api/v1/admin/applications/{first['application_id']}/approve",
            headers=admin_headers,
        )
        assert repeated.status_code == 200
        assert repeated.json()["status"] == "active"
        assert repeated.json()["runtime_enabled"] is True
    finally:
        settings.admin_phones = original_admin_phones


async def test_admin_can_disable_and_restore_approved_registration_account(client):
    admin_phone = "13800000925"
    user_phone = "13800000926"
    pending_phone = "13800000927"
    original_admin_phones = settings.admin_phones
    settings.admin_phones = admin_phone
    try:
        admin = await register_user(client, admin_phone, nickname="账号运行管理员")
        admin_headers = {"Authorization": f"Bearer {admin['access_token']}"}

        submitted = await submit_registration_application(
            client,
            user_phone,
            nickname="运行状态用户",
        )
        application_id = submitted["application_id"]
        approved = await client.patch(
            f"/api/v1/admin/applications/{application_id}/approve",
            headers=admin_headers,
        )
        assert approved.status_code == 200, approved.text
        assert approved.json()["runtime_enabled"] is True

        login = await client.post(
            "/api/v1/auth/login",
            json={"phone": user_phone, "password": "Password123"},
        )
        assert login.status_code == 200, login.text
        old_access_token = login.json()["access_token"]
        old_refresh_token = client.cookies.get("refresh_token")
        assert old_refresh_token

        disabled = await client.patch(
            f"/api/v1/admin/applications/{application_id}/runtime-status",
            json={"enabled": False},
            headers=admin_headers,
        )
        assert disabled.status_code == 200, disabled.text
        assert disabled.json()["status"] == "active"
        assert disabled.json()["runtime_enabled"] is False
        assert disabled.json()["runtime_status_changed_by_agent_id"] == admin["user"]["id"]
        disabled_changed_at = disabled.json()["runtime_status_changed_at"]
        assert disabled_changed_at

        repeated_approval = await client.patch(
            f"/api/v1/admin/applications/{application_id}/approve",
            headers=admin_headers,
        )
        assert repeated_approval.status_code == 200
        assert repeated_approval.json()["runtime_enabled"] is False

        repeated_disable = await client.patch(
            f"/api/v1/admin/applications/{application_id}/runtime-status",
            json={"enabled": False},
            headers=admin_headers,
        )
        assert repeated_disable.status_code == 200
        assert repeated_disable.json()["runtime_status_changed_at"] == disabled_changed_at

        old_access = await client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {old_access_token}"},
        )
        assert old_access.status_code == 401

        old_refresh = await client.post(
            "/api/v1/auth/refresh",
            headers={"Cookie": f"refresh_token={old_refresh_token}"},
        )
        assert old_refresh.status_code == 401

        disabled_login = await client.post(
            "/api/v1/auth/login",
            json={"phone": user_phone, "password": "Password123"},
        )
        assert disabled_login.status_code == 403
        assert "管理员禁用" in disabled_login.json()["detail"]

        disabled_list = await client.get(
            "/api/v1/admin/applications",
            params={"status": "active", "runtime_enabled": False},
            headers=admin_headers,
        )
        assert disabled_list.status_code == 200
        assert application_id in {item["id"] for item in disabled_list.json()["items"]}

        restored = await client.patch(
            f"/api/v1/admin/applications/{application_id}/runtime-status",
            json={"enabled": True},
            headers=admin_headers,
        )
        assert restored.status_code == 200, restored.text
        assert restored.json()["runtime_enabled"] is True

        stale_access_after_restore = await client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {old_access_token}"},
        )
        assert stale_access_after_restore.status_code == 401

        stale_refresh_after_restore = await client.post(
            "/api/v1/auth/refresh",
            headers={"Cookie": f"refresh_token={old_refresh_token}"},
        )
        assert stale_refresh_after_restore.status_code == 401

        relogin = await client.post(
            "/api/v1/auth/login",
            json={"phone": user_phone, "password": "Password123"},
        )
        assert relogin.status_code == 200, relogin.text
        assert relogin.json()["user"]["runtime_enabled"] is True

        ordinary_denied = await client.patch(
            f"/api/v1/admin/applications/{application_id}/runtime-status",
            json={"enabled": False},
            headers={"Authorization": f"Bearer {relogin.json()['access_token']}"},
        )
        assert ordinary_denied.status_code == 403

        admin_target_denied = await client.patch(
            f"/api/v1/admin/applications/{admin['user']['id']}/runtime-status",
            json={"enabled": False},
            headers=admin_headers,
        )
        assert admin_target_denied.status_code == 404

        pending = await submit_registration_application(client, pending_phone)
        pending_toggle = await client.patch(
            f"/api/v1/admin/applications/{pending['application_id']}/runtime-status",
            json={"enabled": True},
            headers=admin_headers,
        )
        assert pending_toggle.status_code == 409
    finally:
        settings.admin_phones = original_admin_phones
