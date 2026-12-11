import os
from pathlib import Path

import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select


TEST_DB = Path(__file__).resolve().parents[1] / ".local" / "test.db"
os.environ["ENVIRONMENT"] = "test"
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{TEST_DB.as_posix()}"
os.environ["SMS_PROVIDER"] = "console"
os.environ["LLM_PROVIDER"] = "mock"
os.environ["JWT_SECRET"] = "test-secret-with-at-least-thirty-two-characters"
os.environ["SENSITIVE_CONFIG_PASSWORD"] = "TestSensitiveConfig123!"
# 数字人自动合成会真实计费/外呼，测试进程内一律关闭（专项用例自行 monkeypatch 打开）
os.environ["VOLC_AVATAR_AUTO"] = "false"
os.environ["VOLC_ACCESS_KEY"] = ""
os.environ["VOLC_SECRET_KEY"] = ""
os.environ["VOLC_AVATAR_CNY_PER_SECOND"] = ""
os.environ["VOLC_TTS_API_KEY"] = ""
# 测试进程永远用本地存储，杜绝真实 OSS 写删
os.environ["STORAGE_PROVIDER"] = "local"
# 浏览器自动发布开关不跟随开发者本地 .env（开启会让 wechat/抖音等能力翻成 auto_publish，
# 打爆手动交接类用例的默认预期）；browser 专项用例自行 monkeypatch 打开
os.environ["BROWSER_ENABLED"] = "false"

from app.database import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Agent, utc_now  # noqa: E402


@pytest_asyncio.fixture(scope="session", autouse=True)
async def prepare_database():
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)
        await connection.run_sync(Base.metadata.create_all)
    yield
    await engine.dispose()


@pytest_asyncio.fixture
async def client():
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        follow_redirects=True,
    ) as test_client:
        yield test_client


async def submit_registration_application(
    client: AsyncClient,
    phone: str,
    *,
    password: str = "Password123",
    nickname: str = "测试代理",
) -> dict:
    sms_response = await client.post(
        "/api/v1/auth/sms-code",
        json={"phone": phone, "purpose": "register"},
    )
    assert sms_response.status_code == 200, sms_response.text
    code = sms_response.json()["dev_code"]
    response = await client.post(
        "/api/v1/auth/register",
        json={
            "phone": phone,
            "password": password,
            "code": code,
            "nickname": nickname,
            "privacy_agreed": True,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


async def register_user(
    client: AsyncClient,
    phone: str,
    *,
    password: str = "Password123",
    nickname: str = "测试代理",
) -> dict:
    submitted = await submit_registration_application(
        client,
        phone,
        password=password,
        nickname=nickname,
    )
    if "access_token" in submitted:
        return submitted

    async with SessionLocal() as db:
        agent = await db.scalar(select(Agent).where(Agent.phone == phone))
        assert agent is not None
        assert agent.status == "pending"
        agent.status = "active"
        agent.runtime_enabled = True
        agent.persona_completed_at = utc_now()
        agent.role_title = "测试创作角色"
        agent.role_description = "基于测试账号的真实资料，以清晰、克制的方式生成内容。"
        await db.commit()

    response = await client.post(
        "/api/v1/auth/login",
        json={"phone": phone, "password": password},
    )
    assert response.status_code == 200, response.text
    return response.json()
