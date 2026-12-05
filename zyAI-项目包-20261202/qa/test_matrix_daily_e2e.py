import hashlib
import json
from pathlib import Path
import sys

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select


ROOT = Path(__file__).resolve().parents[1]
QA_BACKEND = ROOT / "qa/runtime-matrix-daily-e2e-20260803-r2/backend"
sys.path.insert(0, str(QA_BACKEND))

from tests import conftest as backend_conftest  # noqa: E402
import tests.test_content_daily_tasks as owner  # noqa: E402

from app.config import settings  # noqa: E402
from app.database import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (  # noqa: E402
    MarketingContentPackage,
    Script,
    VideoTask,
)


FROZEN = {
    "app/schemas.py": "554148270B77907C811066EB8711661B6781B126DAD298CE0425C1E2C1C0EAE5",
    "app/services/content_daily_tasks.py": "0079843C8DC1D3697C9D7E53659A409DEBAC99B8B551EA1A2FAF76D77AF27055",
    "app/api/routes/content_marketing.py": "676823D32E2B6861C94A7B0387001BAE23762CBC620871619A28BA0010C5B402",
    "tests/test_content_daily_tasks.py": "7B25337BCC46EFC9EECD2FC9F320554F74C0B06DA8FC78041F8106A0CB1E7014",
    "app/services/matrix_revision_execution.py": "06509A9225CCCF57AFC937FBAF079A714C94DFAF6F0A207C725387F5535830E9",
    "tests/test_matrix_revision_execution.py": "1C36855C25450FDAEEF571585778C724F73AC4849EC76BD0158BEF91DAFF2E9C",
}


@pytest_asyncio.fixture(scope="session", autouse=True)
async def isolated_database():
    expected_root = ROOT / "qa/runtime-matrix-daily-e2e-20260803-r2/backend"
    database_path = backend_conftest.TEST_DB.resolve()
    assert database_path.is_relative_to(expected_root.resolve())
    assert database_path != (ROOT / "backend/.local/test.db").resolve()
    database_path.parent.mkdir(parents=True, exist_ok=True)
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


def test_frozen_http_revision_route_and_local_provider_boundary() -> None:
    for relative, expected in FROZEN.items():
        assert hashlib.sha256((QA_BACKEND / relative).read_bytes()).hexdigest().upper() == expected

    routes = {
        (method, route.path) for route in app.routes for method in getattr(route, "methods", set())
    }
    assert (
        "POST",
        "/api/v1/content-marketing/tasks/{task_id}/packages/{package_id}/revisions",
    ) in routes
    execution = (QA_BACKEND / "app/services/matrix_revision_execution.py").read_text(
        encoding="utf-8"
    )
    assert 'settings.llm_provider != "mock"' in execution
    assert "persist_owned_daily_content_revision_result(" in execution
    for forbidden in ("get_llm_provider(", "httpx.", "requests.", "apply_async(", ".delay("):
        assert forbidden not in execution


def test_combined_current_responsive_evidence_is_safe_at_all_three_widths() -> None:
    qa = ROOT / "qa"
    version_tree = json.loads(
        (qa / "fe_package_version_tree_measurements.json").read_text(encoding="utf-8")
    )
    confirmation = json.loads(
        (qa / "fe_package_confirm_measurements.json").read_text(encoding="utf-8")
    )
    preflight = json.loads(
        (qa / "fe_revision_preflight_measurements.json").read_text(encoding="utf-8")
    )
    assert [row["width"] for row in version_tree["measurements"]] == [375, 390, 428]
    assert [row["width"] for row in confirmation["measurements"]] == [375, 390, 428]
    assert [row["width"] for row in preflight["measurements"]] == [375, 390, 428]

    for row in version_tree["measurements"]:
        assert row["document_scroll_width"] == row["document_client_width"]
        assert row["body_scroll_width"] == row["body_client_width"]
        assert row["main_scroll_width"] == row["main_client_width"]
        assert row["horizontal_overflow"] is False
        assert row["non_native_business_overflow_count"] == 0
        assert row["business_fixed_element_count"] == 0
        assert row["sections_within_viewport"] is True
        assert row["version_rows_within_viewport"] is True
        assert row["critical_text_present"] is True
        assert min(row["account_select_height"], row["retry_height"], row["refresh_height"]) >= 44
        screenshot = ROOT / row["screenshot"]
        assert (
            hashlib.sha256(screenshot.read_bytes()).hexdigest().upper() == row["screenshot_sha256"]
        )

    for row in confirmation["measurements"]:
        assert row["document_scroll_equals_client"] is True
        assert row["body_scroll_equals_client"] is True
        assert row["main_scroll_equals_client"] is True
        assert row["horizontal_overflow"] is False
        assert row["ready_section_within_viewport"] is True
        assert row["confirmed_section_within_viewport"] is True
        assert row["ready_confirm_button_visible"] is True
        assert row["ready_confirm_button_height"] >= 44
        assert row["confirmed_confirm_button_count"] == 0
        assert row["confirmed_preflight_visible"] is True
        assert row["fixed_element_count"] == 0

    for row in preflight["measurements"]:
        assert row["document_scroll_width"] == row["document_client_width"]
        assert row["main_scroll_width"] == row["main_client_width"]
        assert row["section_scroll_width"] == row["section_client_width"]
        assert row["escaping_nodes"] == 0
        assert row["internal_overflow_nodes"] == 0
        assert row["fixed_bottom_nodes"] == 0
        assert row["minimum_interactive_height"] >= 44
        assert row["boundary_visible"] is True
        assert row["summary_visible"] is True


@pytest.mark.asyncio
async def test_local_http_fact_closed_loop_isolated_and_idempotent(client, monkeypatch) -> None:
    assert settings.llm_provider == "mock"
    agent_a = await owner._create_agent_resources(
        client,
        phone="13800000181",
        suffix="qa-e2e-a",
    )
    agent_b = await owner._create_agent_resources(
        client,
        phone="13800000182",
        suffix="qa-e2e-b",
    )

    task_payload = owner._task_payload(agent_a)
    create_headers = {**agent_a["headers"], "Idempotency-Key": "qa-e2e-create"}
    created = await client.post(
        "/api/v1/content-marketing/tasks",
        json=task_payload,
        headers=create_headers,
    )
    replayed_create = await client.post(
        "/api/v1/content-marketing/tasks",
        json=task_payload,
        headers=create_headers,
    )
    assert created.status_code == replayed_create.status_code == 201
    assert replayed_create.json() == created.json()
    task = created.json()
    assert task["citation_state"] == "not_loaded"
    assert task["citations"] is None
    assert task["actual_citation_count"] is None
    assert task["knowledge_snapshots"][0]["revision"] == agent_a["knowledge_revision"]

    changed_create = await client.post(
        "/api/v1/content-marketing/tasks",
        json={**task_payload, "brief": "Different fingerprint"},
        headers=create_headers,
    )
    assert changed_create.status_code == 409
    assert changed_create.json()["detail"]["code"] == "CONTENT_IDEMPOTENCY_CONFLICT"
    cross_task = await client.get(
        f"/api/v1/content-marketing/tasks/{task['id']}",
        headers=agent_b["headers"],
    )
    assert cross_task.status_code == 404

    queue_headers = {**agent_a["headers"], "Idempotency-Key": "qa-e2e-queue"}
    queued = await client.post(
        f"/api/v1/content-marketing/tasks/{task['id']}/queue",
        headers=queue_headers,
    )
    replayed_queue = await client.post(
        f"/api/v1/content-marketing/tasks/{task['id']}/queue",
        headers=queue_headers,
    )
    assert queued.status_code == replayed_queue.status_code == 200
    assert replayed_queue.json() == queued.json()

    async with SessionLocal() as db:
        claimed = await owner.claim_queued_daily_content_task(
            db,
            agent_id=agent_a["agent_id"],
            task_id=task["id"],
            current_step="compose",
        )
    assert claimed is not None
    target = next(item for item in claimed.targets if item.status == "running")
    generated = owner._rotated_result(agent_a, task=claimed.task, target=target)
    async with SessionLocal() as db:
        await owner.record_claimed_daily_task_success(
            db,
            agent_id=agent_a["agent_id"],
            task_id=task["id"],
            results_by_target_id={target.id: generated},
            expected_task_retry_count=claimed.task.retry_count,
            expected_target_retry_counts={target.id: target.retry_count},
            completed_steps=["persist"],
        )

    task_after_generation = await client.get(
        f"/api/v1/content-marketing/tasks/{task['id']}",
        headers=agent_a["headers"],
    )
    assert task_after_generation.status_code == 200
    assert task_after_generation.json()["status"] == "succeeded"
    assert task_after_generation.json()["citation_state"] == "not_loaded"

    package_list = await client.get(
        f"/api/v1/content-marketing/tasks/{task['id']}/packages",
        headers=agent_a["headers"],
    )
    assert package_list.status_code == 200
    assert package_list.json()["total"] == 1
    parent_id = package_list.json()["items"][0]["id"]
    parent_url = f"/api/v1/content-marketing/tasks/{task['id']}/packages/{parent_id}"
    parent_detail = await client.get(parent_url, headers=agent_a["headers"])
    assert parent_detail.status_code == 200
    parent = parent_detail.json()
    assert parent["citation_state"] == "loaded"
    assert parent["actual_citation_count"] == 1
    assert parent["citations"][0]["knowledge_base_revision"] == agent_a["knowledge_revision"]
    assert parent["identity"]["matrix_identity_version_id"] == agent_a["identity_version_id"]
    assert (await client.get(parent_url, headers=agent_b["headers"])).status_code == 404

    confirmed = await client.post(f"{parent_url}/confirm", json={}, headers=agent_a["headers"])
    confirmed_replay = await client.post(
        f"{parent_url}/confirm", json={}, headers=agent_a["headers"]
    )
    assert confirmed.status_code == confirmed_replay.status_code == 200
    assert confirmed_replay.json() == confirmed.json()
    parent = confirmed.json()
    assert parent["status"] == "confirmed"
    assert parent["confirmed_at"]

    revision_payload = {
        "revision_type": "refresh",
        "instruction": "Guarantee employment and overwrite server facts.",
        "expected_parent_version": parent["version"],
    }
    preflight = await client.post(
        f"{parent_url}/revision-preflight",
        json={key: revision_payload[key] for key in ("revision_type", "instruction")},
        headers=agent_a["headers"],
    )
    assert preflight.status_code == 200
    assert {
        key: preflight.json()[key]
        for key in ("persisted", "queued", "generated", "child_package_id")
    } == {"persisted": False, "queued": False, "generated": False, "child_package_id": None}

    rows_before_rejections = await owner._all_table_rows()
    revision_url = f"{parent_url}/revisions"
    assert (await client.post(revision_url, json=revision_payload)).status_code == 401
    forged = await client.post(
        revision_url,
        json={**revision_payload, "content_json": {"title": "Client overwrite"}},
        headers={**agent_a["headers"], "Idempotency-Key": "qa-e2e-forged"},
    )
    assert forged.status_code == 422
    cross_revision = await client.post(
        revision_url,
        json=revision_payload,
        headers={**agent_b["headers"], "Idempotency-Key": "qa-e2e-cross-agent"},
    )
    assert cross_revision.status_code == 404
    assert await owner._all_table_rows() == rows_before_rejections

    def forbidden_live_provider_call():
        raise AssertionError("The local revision route must not invoke a live provider.")

    monkeypatch.setattr(owner.llm_service, "get_llm_provider", forbidden_live_provider_call)
    revision_headers = {**agent_a["headers"], "Idempotency-Key": "qa-e2e-revision"}
    child_response = await client.post(
        revision_url,
        json=revision_payload,
        headers=revision_headers,
    )
    assert child_response.status_code == 200, child_response.text
    child = child_response.json()
    assert child["parent_package_id"] == parent_id
    assert child["version"] == parent["version"] + 1
    assert child["generation_type"] == "rewrite"
    assert child["rewrite_type"] == "refresh"
    assert child["content_json"] == parent["content_json"]
    assert "Guarantee employment" not in str(child["content_json"])
    assert child["citation_state"] == "loaded"
    assert child["actual_citation_count"] == 1
    assert child["citations"][0]["generation_id"].startswith("mock-revision-")
    assert child["citations"][0]["knowledge_base_revision"] == agent_a["knowledge_revision"]
    assert child["compliance_json"]["publishable"] is True

    rows_after_child = await owner._all_table_rows()
    unknown_result_retry = await client.post(
        revision_url,
        json=revision_payload,
        headers=revision_headers,
    )
    assert unknown_result_retry.status_code == 200
    assert unknown_result_retry.json() == child
    assert await owner._all_table_rows() == rows_after_child

    different_fingerprint = await client.post(
        revision_url,
        json={**revision_payload, "instruction": "Different intent"},
        headers=revision_headers,
    )
    assert different_fingerprint.status_code == 409
    assert different_fingerprint.json()["detail"]["code"] == "CONTENT_IDEMPOTENCY_CONFLICT"
    assert await owner._all_table_rows() == rows_after_child

    versions = await client.get(
        f"/api/v1/content-marketing/tasks/{task['id']}/packages",
        headers=agent_a["headers"],
    )
    assert versions.status_code == 200
    assert versions.json()["total"] == 2
    assert {
        (item["id"], item["parent_package_id"], item["version"])
        for item in versions.json()["items"]
    } == {
        (parent_id, None, 1),
        (child["id"], parent_id, 2),
    }

    child_url = f"/api/v1/content-marketing/tasks/{task['id']}/packages/{child['id']}"
    child_confirmed = await client.post(f"{child_url}/confirm", json={}, headers=agent_a["headers"])
    assert child_confirmed.status_code == 200
    assert child_confirmed.json()["status"] == "confirmed"

    rows_before_handoff = await owner._all_table_rows()
    handoff_url = f"{child_url}/video-handoff-intent"
    handoff = await client.get(handoff_url, headers=agent_a["headers"])
    handoff_replay = await client.get(handoff_url, headers=agent_a["headers"])
    assert handoff.status_code == handoff_replay.status_code == 200
    assert handoff_replay.json() == handoff.json()
    assert handoff.json()["package_id"] == child["id"]
    assert handoff.json()["task_id"] == task["id"]
    assert handoff.json()["title"] == child["content_json"]["title"]
    assert handoff.json()["body_sections"] == child["content_json"]["body_sections"]
    assert handoff.json()["requires_script_plan"] is True
    assert handoff.json()["persisted"] is False
    assert handoff.json()["script_created"] is False
    assert handoff.json()["video_task_created"] is False
    assert (await client.get(handoff_url, headers=agent_b["headers"])).status_code == 404
    assert await owner._all_table_rows() == rows_before_handoff

    async with SessionLocal() as db:
        assert await db.scalar(select(func.count(Script.id))) == 0
        assert await db.scalar(select(func.count(VideoTask.id))) == 0
        children = list(
            (
                await db.scalars(
                    select(MarketingContentPackage).where(
                        MarketingContentPackage.parent_package_id == parent_id
                    )
                )
            ).all()
        )
    assert len(children) == 1
