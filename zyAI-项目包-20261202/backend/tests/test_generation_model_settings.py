from pydantic import SecretStr
from sqlalchemy import delete

from app.config import settings
from app.database import SessionLocal
from app.models import GenerationModelSetting
from app.services.encryption import decrypt_token
from tests.conftest import register_user


CONFIG_PASSWORD = "TestSensitiveConfig123!"


async def test_only_admin_can_select_global_generation_model(client):
    admin_phone = "13800000894"
    original_admin_phones = settings.admin_phones
    settings.admin_phones = admin_phone
    try:
        admin = await register_user(client, admin_phone, nickname="模型管理员")
        admin_headers = {"Authorization": f"Bearer {admin['access_token']}"}
        ordinary = await register_user(client, "13800000895", nickname="普通代理")
        ordinary_headers = {"Authorization": f"Bearer {ordinary['access_token']}"}

        denied = await client.put(
            "/api/v1/system/generation-model",
            json={
                "provider": "qwen",
                "model": "qwen-plus",
                "config_password": CONFIG_PASSWORD,
            },
            headers=ordinary_headers,
        )
        assert denied.status_code == 403

        missing_password = await client.put(
            "/api/v1/system/generation-model",
            json={"provider": "qwen", "model": "qwen-plus"},
            headers=admin_headers,
        )
        assert missing_password.status_code == 422

        wrong_password = await client.put(
            "/api/v1/system/generation-model",
            json={
                "provider": "qwen",
                "model": "qwen-plus",
                "config_password": "wrong-password",
            },
            headers=admin_headers,
        )
        assert wrong_password.status_code == 403
        async with SessionLocal() as db:
            assert await db.get(GenerationModelSetting, 1) is None

        original_config_password = settings.sensitive_config_password
        settings.sensitive_config_password = SecretStr("")
        try:
            unconfigured = await client.put(
                "/api/v1/system/generation-model",
                json={
                    "provider": "qwen",
                    "model": "qwen-plus",
                    "config_password": CONFIG_PASSWORD,
                },
                headers=admin_headers,
            )
            assert unconfigured.status_code == 503
        finally:
            settings.sensitive_config_password = original_config_password

        updated = await client.put(
            "/api/v1/system/generation-model",
            json={
                "provider": "qwen",
                "model": "qwen-plus",
                "config_password": CONFIG_PASSWORD,
            },
            headers=admin_headers,
        )
        assert updated.status_code == 200, updated.text
        assert updated.json()["model"] == "qwen-plus"

        current = await client.get(
            "/api/v1/system/generation-model", headers=admin_headers
        )
        assert current.status_code == 200
        assert current.json()["model"] == "qwen-plus"
        assert "qwen-max" in current.json()["model_catalog"]["qwen"]
        assert "deepseek-v4-flash" in current.json()["model_catalog"]["deepseek"]

        deepseek = await client.put(
            "/api/v1/system/generation-model",
            json={
                "provider": "deepseek",
                "model": "deepseek-v4-flash",
                "api_key": "local-deepseek-test-key",
                "config_password": CONFIG_PASSWORD,
            },
            headers=admin_headers,
        )
        assert deepseek.status_code == 200, deepseek.text
        assert deepseek.json()["provider"] == "deepseek"
        assert deepseek.json()["api_key_configured"] is True
        assert "api_key" not in deepseek.json()
        async with SessionLocal() as db:
            stored = await db.get(GenerationModelSetting, 1)
            assert stored is not None
            assert stored.deepseek_api_key_encrypted != "local-deepseek-test-key"
            assert decrypt_token(stored.deepseek_api_key_encrypted) == "local-deepseek-test-key"

        cleared = await client.put(
            "/api/v1/system/generation-model",
            json={
                "provider": "deepseek",
                "model": "deepseek-v4-flash",
                "clear_api_key": True,
                "config_password": CONFIG_PASSWORD,
            },
            headers=admin_headers,
        )
        assert cleared.status_code == 200, cleared.text
        async with SessionLocal() as db:
            stored = await db.get(GenerationModelSetting, 1)
            assert stored is not None
            assert stored.deepseek_api_key_encrypted is None
    finally:
        async with SessionLocal() as db:
            await db.execute(delete(GenerationModelSetting))
            await db.commit()
        settings.admin_phones = original_admin_phones
