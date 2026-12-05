from tests.conftest import register_user


async def test_register_login_refresh_and_logout(client):
    registered = await register_user(client, "13800000001")
    assert registered["user"]["phone"] == "13800000001"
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
