import importlib.util
import os
from pathlib import Path
import sys
import types

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient


QA_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = QA_DIR.parents[2]
CANDIDATE_BACKEND = QA_DIR.parent / "backend"
AUTHORITATIVE_TEST = PROJECT_ROOT / "backend/tests/test_content_daily_tasks.py"
TEST_DB = QA_DIR / "runtime/backend/final-candidate.db"

assert CANDIDATE_BACKEND.is_dir()
assert AUTHORITATIVE_TEST.is_file()
assert TEST_DB.resolve().is_relative_to(QA_DIR.resolve())
assert TEST_DB.resolve() != (PROJECT_ROOT / "backend/.local/test.db").resolve()

os.environ.update(
    {
        "ENVIRONMENT": "test",
        "DATABASE_URL": f"sqlite+aiosqlite:///{TEST_DB.as_posix()}",
        "AUTO_CREATE_SCHEMA": "false",
        "TASK_MODE": "inline",
        "REDIS_URL": "redis://127.0.0.1:1/0",
        "CELERY_BROKER_URL": "redis://127.0.0.1:1/0",
        "CELERY_RESULT_BACKEND": "redis://127.0.0.1:1/1",
        "JWT_SECRET": "tkt-ai-104-qa-local-secret-at-least-32-characters",
        "TOKEN_ENCRYPTION_KEY": "tkt-ai-104-qa-local-encryption-key",
        "REFRESH_COOKIE_SECURE": "false",
        "FRONTEND_ORIGINS": "http://127.0.0.1:4173",
        "SMS_PROVIDER": "console",
        "LLM_PROVIDER": "mock",
        "TTS_PROVIDER": "disabled",
        "STOCK_PROVIDER": "disabled",
        "STORAGE_PROVIDER": "local",
        "PUBLIC_BASE_URL": "http://127.0.0.1:18084",
        "VIDEO_WORK_ROOT": str((QA_DIR / "runtime/video-jobs").resolve()),
        "LOCAL_MEDIA_ROOT": str((QA_DIR / "runtime/media").resolve()),
        "WECHAT_PUBLISH_MODE": "manual",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
)
sys.path.insert(0, str(CANDIDATE_BACKEND))

from app.config import settings  # noqa: E402
from app.database import Base, engine  # noqa: E402
from app.main import app  # noqa: E402


async def register_user(
    client: AsyncClient,
    phone: str,
    *,
    password: str = "Password123",
    nickname: str = "合成测试代理",
) -> dict:
    sms = await client.post(
        "/api/v1/auth/sms-code",
        json={"phone": phone, "purpose": "register"},
    )
    assert sms.status_code == 200, sms.text
    response = await client.post(
        "/api/v1/auth/register",
        json={
            "phone": phone,
            "password": password,
            "code": sms.json()["dev_code"],
            "nickname": nickname,
            "privacy_agreed": True,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


tests_package = types.ModuleType("tests")
tests_package.__path__ = []
tests_conftest = types.ModuleType("tests.conftest")
tests_conftest.register_user = register_user
sys.modules["tests"] = tests_package
sys.modules["tests.conftest"] = tests_conftest
owner_spec = importlib.util.spec_from_file_location(
    "qa_owner_content_daily_tasks", AUTHORITATIVE_TEST
)
owner = importlib.util.module_from_spec(owner_spec)
assert owner_spec.loader is not None
owner_spec.loader.exec_module(owner)


@pytest_asyncio.fixture(scope="session", autouse=True)
async def isolated_database():
    TEST_DB.parent.mkdir(parents=True, exist_ok=True)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)
        await connection.run_sync(Base.metadata.create_all)
    yield
    await engine.dispose()


@pytest_asyncio.fixture
async def client():
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://tkt-ai-104.local",
        follow_redirects=True,
    ) as test_client:
        yield test_client


@pytest.mark.asyncio
async def test_isolated_candidate_smoke_and_forbidden_boundaries(client):
    assert Path(str(settings.database_url).split("///", 1)[1]).resolve() == TEST_DB.resolve()
    assert settings.llm_provider == "mock"
    assert settings.sms_provider == "console"
    health = await client.get("/api/v1/health")
    openapi = await client.get("/openapi.json")
    unauthenticated = await client.get("/api/v1/topics")
    assert health.status_code == 200
    assert openapi.status_code == 200
    assert unauthenticated.status_code == 401
    paths = openapi.json()["paths"]
    assert (
        "/api/v1/content-marketing/tasks/{task_id}/packages/{package_id}/script-draft-handoff"
        in paths
    )


@pytest.mark.asyncio
async def test_ab_ownership_and_create_idempotency_reverse_cases(client):
    await owner.test_create_daily_task_is_idempotent_scoped_and_has_no_citations(client)
    await owner.test_invalid_or_cross_agent_resources_leave_no_task_rows(client)


@pytest.mark.asyncio
async def test_compliance_blocking_and_revision_idempotency_reverse_cases(client):
    await owner.test_package_confirm_rejects_invalid_state_and_compliance_without_changes(client)
    await owner.test_revision_result_same_key_different_fingerprint_conflicts_without_changes(
        client
    )


@pytest.mark.asyncio
async def test_script_handoff_ab_and_corrupt_reverse_links_fail_closed(client):
    await owner.test_script_draft_handoff_hides_cross_agent_task_and_package(client)
    await owner.test_script_draft_handoff_rejects_cross_agent_reverse_package_link_without_writes(
        client
    )
    await owner.test_script_draft_handoff_rejects_topic_owned_by_another_agent_without_writes(
        client
    )
