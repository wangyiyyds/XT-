from tests.conftest import register_user, submit_registration_application


async def test_register_login_refresh_and_logout(client):
    registered = await register_user(client, "13800000001")
    assert registered["user"]["phone"] == "13800000001"
    assert registered["user"]["monthly_quota"] == 200
    assert registered["access_token"]

    me = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {registered['access_token']}"},
    )
    assert me.status_code == 200
    assert me.json()["nickname"] == "测试代理"

    refreshed = await client.post("/api/v1/auth/refresh")
    assert refreshed.status_code == 200
    assert refreshed.json()["access_token"] != registered["access_token"]

    logged_out = await client.post("/api/v1/auth/logout")
    assert logged_out.status_code == 200
    assert logged_out.json()["message"] == "已退出登录"

    missing_refresh = await client.post("/api/v1/auth/refresh")
    assert missing_refresh.status_code == 401


async def test_registration_requires_password_complexity_and_privacy(client):
    sms = await client.post(
        "/api/v1/auth/sms-code",
        json={"phone": "13800000002", "purpose": "register"},
    )
    code = sms.json()["dev_code"]
    response = await client.post(
        "/api/v1/auth/register",
        json={
            "phone": "13800000002",
            "password": "12345678",
            "code": code,
            "nickname": "未同意用户",
            "privacy_agreed": False,
        },
    )
    assert response.status_code == 422


async def test_registration_stays_pending_until_admin_approval(client):
    submitted = await submit_registration_application(client, "13800000004")

    assert submitted["status"] == "pending"
    assert submitted["application_id"]
    assert "access_token" not in submitted

    login = await client.post(
        "/api/v1/auth/login",
        json={"phone": "13800000004", "password": "Password123"},
    )
    assert login.status_code == 403
    assert "审核中" in login.json()["detail"]


async def test_change_password(client):
    registered = await register_user(client, "13800000003")
    headers = {"Authorization": f"Bearer {registered['access_token']}"}

    wrong = await client.put(
        "/api/v1/auth/password",
        headers=headers,
        json={"current_password": "Wrong123", "new_password": "Updated123"},
    )
    assert wrong.status_code == 400

    changed = await client.put(
        "/api/v1/auth/password",
        headers=headers,
        json={"current_password": "Password123", "new_password": "Updated123"},
    )
    assert changed.status_code == 200

    old_login = await client.post(
        "/api/v1/auth/login",
        json={"phone": "13800000003", "password": "Password123"},
    )
    assert old_login.status_code == 401
    new_login = await client.post(
        "/api/v1/auth/login",
        json={"phone": "13800000003", "password": "Updated123"},
    )
    assert new_login.status_code == 200


async def test_reset_password_revokes_existing_access_and_refresh_sessions(client):
    phone = "13800000005"
    registered = await register_user(client, phone)
    old_access_token = registered["access_token"]
    old_refresh_token = client.cookies.get("refresh_token")
    assert old_refresh_token

    sms = await client.post(
        "/api/v1/auth/sms-code",
        json={"phone": phone, "purpose": "reset_password"},
    )
    assert sms.status_code == 200
    code = sms.json()["dev_code"]
    assert code

    weak_password = await client.post(
        "/api/v1/auth/password/reset",
        json={"phone": phone, "code": code, "new_password": "12345678"},
    )
    assert weak_password.status_code == 422

    reset = await client.post(
        "/api/v1/auth/password/reset",
        json={"phone": phone, "code": code, "new_password": "ResetPassword123"},
    )
    assert reset.status_code == 200
    assert reset.json()["message"] == "密码已重置，请重新登录"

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

    reused_code = await client.post(
        "/api/v1/auth/password/reset",
        json={"phone": phone, "code": code, "new_password": "AnotherPassword123"},
    )
    assert reused_code.status_code == 400

    old_login = await client.post(
        "/api/v1/auth/login",
        json={"phone": phone, "password": "Password123"},
    )
    assert old_login.status_code == 401
    new_login = await client.post(
        "/api/v1/auth/login",
        json={"phone": phone, "password": "ResetPassword123"},
    )
    assert new_login.status_code == 200


async def test_reset_password_code_does_not_disclose_unknown_accounts(client):
    response = await client.post(
        "/api/v1/auth/sms-code",
        json={"phone": "13800000006", "purpose": "reset_password"},
    )

    assert response.status_code == 200
    assert response.json()["message"] == "验证码已发送"
    assert response.json()["dev_code"] is None


async def test_reset_password_code_is_locked_after_five_failures(client):
    phone = "13800000007"
    await register_user(client, phone)
    sms = await client.post(
        "/api/v1/auth/sms-code",
        json={"phone": phone, "purpose": "reset_password"},
    )
    code = sms.json()["dev_code"]
    assert code
    wrong_code = "000000" if code != "000000" else "999999"

    for _ in range(5):
        wrong = await client.post(
            "/api/v1/auth/password/reset",
            json={"phone": phone, "code": wrong_code, "new_password": "ResetPassword123"},
        )
        assert wrong.status_code == 400

    locked = await client.post(
        "/api/v1/auth/password/reset",
        json={"phone": phone, "code": code, "new_password": "ResetPassword123"},
    )
    assert locked.status_code == 400
