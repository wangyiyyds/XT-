import asyncio
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from app.config import settings
import app.services.content_daily_tasks as daily_tasks
import app.services.llm as llm_service
from app.database import Base, SessionLocal
from app.models import (
    Conversation,
    ContentClaimEvidence,
    ContentIdempotencyRecord,
    ContentCitation,
    ContentRotationRecord,
    DailyContentTask,
    DailyContentTaskTarget,
    DailyTaskKnowledgeSnapshot,
    KnowledgeBase,
    KnowledgeChunk,
    MarketingContentPackage,
    MatrixIdentityVersion,
    SocialAccount,
    Script,
    Topic,
    VideoTask,
)
from app.schemas import ScriptPlan
from app.services.content_marketing_contract import GenerationType, RewriteType
from app.services.content_daily_tasks import (
    DailyTaskServiceError,
    claim_queued_daily_content_task,
    record_claimed_daily_task_failure,
    record_claimed_daily_task_success,
)
from app.services.matrix_generation import (
    build_rotated_structured_content_package,
    build_structured_content_package,
)
from app.services.matrix_revisions import (
    build_revision_result_candidate,
    create_revision_intent,
)
from tests.conftest import register_user


RULES = {
    "contract_version": 1,
    "output_fields": ["title", "short_script"],
    "evidence_policy": {"unsupported_claim_action": "block"},
}

PROFILE = {
    "positioning": "Evidence-led AI career education",
    "persona": "A careful career planning teacher",
    "tone": "Clear and restrained",
    "audience": "People considering AI career transitions",
    "columns": ["Role analysis", "Learning roadmap"],
    "ctas": ["Review the source list"],
}


async def _create_agent_resources(client, *, phone: str, suffix: str) -> dict:
    auth = await register_user(client, phone, nickname=f"Agent {suffix}")
    headers = {"Authorization": f"Bearer {auth['access_token']}"}

    playbook_response = await client.post(
        "/api/v1/content-marketing/playbooks",
        json={
            "name": f"Playbook {suffix}",
            "industry_key": "education",
            "rules_json": RULES,
        },
        headers=headers,
    )
    assert playbook_response.status_code == 201, playbook_response.text
    playbook = playbook_response.json()
    activated_playbook = await client.patch(
        f"/api/v1/content-marketing/playbooks/{playbook['id']}/status",
        json={"status": "active"},
        headers=headers,
    )
    assert activated_playbook.status_code == 200, activated_playbook.text

    account_response = await client.post(
        "/api/v1/social-accounts/manual",
        json={
            "platform": "wechat",
            "platform_uid": f"daily-task-{suffix}",
            "platform_nickname": f"Channel {suffix}",
        },
        headers=headers,
    )
    assert account_response.status_code == 200, account_response.text
    account = account_response.json()

    identity_response = await client.post(
        "/api/v1/content-marketing/identities",
        json={
            "name": f"Identity {suffix}",
            "platform": "wechat",
            "social_account_id": account["id"],
            "profile": PROFILE,
        },
        headers=headers,
    )
    assert identity_response.status_code == 201, identity_response.text
    identity = identity_response.json()
    activated_identity = await client.patch(
        f"/api/v1/content-marketing/identities/{identity['id']}/status",
        json={"status": "active"},
        headers=headers,
    )
    assert activated_identity.status_code == 200, activated_identity.text

    knowledge_response = await client.post(
        "/api/v1/knowledge-bases",
        json={"name": f"Knowledge {suffix}", "description": "Owned source material"},
        headers=headers,
    )
    assert knowledge_response.status_code == 201, knowledge_response.text
    knowledge_base = knowledge_response.json()
    document_response = await client.post(
        f"/api/v1/knowledge-bases/{knowledge_base['id']}/documents",
        json={
            "title": f"Source {suffix}",
            "content": "This test source has enough content to produce one selectable chunk.",
            "source_type": "text",
            "source_label": f"User source {suffix}",
        },
        headers=headers,
    )
    assert document_response.status_code == 201, document_response.text
    current_knowledge = await client.get(
        f"/api/v1/knowledge-bases/{knowledge_base['id']}",
        headers=headers,
    )
    assert current_knowledge.status_code == 200, current_knowledge.text
    assert current_knowledge.json()["is_selectable"] is True
    document_id = document_response.json()["id"]

    async with SessionLocal() as db:
        chunk = await db.scalar(
            select(KnowledgeChunk).where(
                KnowledgeChunk.agent_id == auth["user"]["id"],
                KnowledgeChunk.knowledge_document_id == document_id,
            )
        )
        assert chunk is not None
        chunk_id = chunk.id
        topic = Topic(
            agent_id=auth["user"]["id"],
            title=f"Topic {suffix}",
            source="manual",
            raw_input=f"Daily topic {suffix}",
            status="completed",
            candidates_json=[],
            knowledge_base_ids_json=[],
            knowledge_usage_json={},
        )
        db.add(topic)
        await db.commit()
        await db.refresh(topic)

    return {
        "agent_id": auth["user"]["id"],
        "headers": headers,
        "playbook_id": playbook["id"],
        "playbook_version_id": playbook["latest_version"]["id"],
        "account_id": account["id"],
        "identity_id": identity["id"],
        "identity_version_id": identity["latest_version"]["id"],
        "knowledge_base_id": knowledge_base["id"],
        "knowledge_revision": current_knowledge.json()["revision"],
        "knowledge_document_id": document_id,
        "knowledge_chunk_id": chunk_id,
        "knowledge_source_label": f"User source {suffix}",
        "topic_id": topic.id,
    }


async def _create_second_identity(client, resources: dict, *, suffix: str) -> int:
    account_response = await client.post(
        "/api/v1/social-accounts/manual",
        json={
            "platform": "wechat",
            "platform_uid": f"daily-task-second-{suffix}",
            "platform_nickname": f"Second channel {suffix}",
        },
        headers=resources["headers"],
    )
    assert account_response.status_code == 200, account_response.text
    identity_response = await client.post(
        "/api/v1/content-marketing/identities",
        json={
            "name": f"Second identity {suffix}",
            "platform": "wechat",
            "social_account_id": account_response.json()["id"],
            "profile": PROFILE,
        },
        headers=resources["headers"],
    )
    assert identity_response.status_code == 201, identity_response.text
    identity = identity_response.json()
    activation = await client.patch(
        f"/api/v1/content-marketing/identities/{identity['id']}/status",
        json={"status": "active"},
        headers=resources["headers"],
    )
    assert activation.status_code == 200, activation.text
    return identity["latest_version"]["id"]


def _task_payload(resources: dict) -> dict:
    return {
        "task_date": "2026-07-30",
        "brief": "Create a factual daily matrix content draft.",
        "playbook_version_id": resources["playbook_version_id"],
        "matrix_identity_version_ids": [resources["identity_version_id"]],
        "knowledge_selections": [
            {
                "knowledge_base_id": resources["knowledge_base_id"],
                "revision": resources["knowledge_revision"],
            }
        ],
        "topic_id": resources["topic_id"],
        "input_json": {"goal": "education", "constraints": ["no promises"]},
        "generation_params_json": {"language": "zh-CN"},
    }


def _actual_citation(
    resources: dict,
    *,
    generation_id: str = "fake-generation-1",
    **overrides,
) -> dict:
    citation = {
        "generation_id": generation_id,
        "knowledge_base_id": resources["knowledge_base_id"],
        "knowledge_base_revision": resources["knowledge_revision"],
        "document_id": resources["knowledge_document_id"],
        "chunk_id": resources["knowledge_chunk_id"],
        "source_label": resources["knowledge_source_label"],
        "excerpt": "A retrieved fragment that the fake structured result actually used.",
        "matched_fragment_count": 2,
        "used_fragment_count": 1,
    }
    citation.update(overrides)
    return citation


def _structured_result(
    resources: dict,
    *,
    title: str = "A factual daily content draft",
    citations: list[dict] | None = None,
):
    return build_structured_content_package(
        title=title,
        body_sections=["A platform-neutral section grounded in the explicit fake facts."],
        retrieval_fragments=([_actual_citation(resources)] if citations is None else citations),
    )


def _rotated_result(
    resources: dict,
    *,
    task: DailyContentTask,
    target: DailyContentTaskTarget,
    title: str = "A factual daily content draft",
    citations: list[dict] | None = None,
    claims: list[dict] | None = None,
    generation_id: str | None = None,
):
    generation_id = generation_id or f"fake-generation-{target.id}"
    return build_rotated_structured_content_package(
        authenticated_agent_id=resources["agent_id"],
        task_id=task.id,
        matrix_identity_version_id=target.matrix_identity_version_id,
        task_date=task.task_date,
        content_generation_id=generation_id,
        rotation_candidates=[
            {
                "generation_id": generation_id,
                "agent_id": resources["agent_id"],
                "task_id": task.id,
                "matrix_identity_version_id": target.matrix_identity_version_id,
                "topic": f"Daily topic {target.id}",
                "angle_key": f"angle-{target.id}",
                "hook_key": f"hook-{target.id}",
                "cta_key": f"cta-{target.id}",
                "column_key": f"column-{target.id}",
                "case_archetype": f"case-{target.id}",
                "title_structure": f"structure-{target.id}",
            }
        ],
        recent_rotation_records=[],
        title=title,
        body_sections=["A platform-neutral section grounded in the explicit fake facts."],
        claims=[] if claims is None else claims,
        retrieval_fragments=(
            [_actual_citation(resources, generation_id=generation_id)]
            if citations is None
            else citations
        ),
    )


def _attach_trusted_rotation(
    result,
    *,
    resources: dict,
    task: DailyContentTask,
    target: DailyContentTaskTarget,
):
    trusted = _rotated_result(resources, task=task, target=target, citations=[])
    return replace(
        result,
        rotation=trusted.rotation,
        rotation_attempts=trusted.rotation_attempts,
    )


async def _create_claimed_task(
    client,
    resources: dict,
    *,
    key: str,
    identity_version_ids: list[int] | None = None,
):
    payload = _task_payload(resources)
    if identity_version_ids is not None:
        payload["matrix_identity_version_ids"] = identity_version_ids
    created = await client.post(
        "/api/v1/content-marketing/tasks",
        json=payload,
        headers={**resources["headers"], "Idempotency-Key": f"{key}-create"},
    )
    assert created.status_code == 201, created.text
    task_id = created.json()["id"]
    queued = await client.post(
        f"/api/v1/content-marketing/tasks/{task_id}/queue",
        headers={**resources["headers"], "Idempotency-Key": f"{key}-queue"},
    )
    assert queued.status_code == 200, queued.text
    async with SessionLocal() as db:
        claimed = await claim_queued_daily_content_task(
            db,
            agent_id=resources["agent_id"],
            task_id=task_id,
            current_step="compose",
        )
    assert claimed is not None
    return claimed


async def _create_task_only(client, resources: dict, *, key: str) -> dict:
    created = await client.post(
        "/api/v1/content-marketing/tasks",
        json=_task_payload(resources),
        headers={**resources["headers"], "Idempotency-Key": f"{key}-create"},
    )
    assert created.status_code == 201, created.text
    return created.json()


async def _create_revision_preflight_parent(
    client,
    resources: dict,
    *,
    key: str,
    package_status: str = "confirmed",
    confirmed: bool = True,
) -> tuple[dict, int]:
    task = await _create_task_only(client, resources, key=key)
    async with SessionLocal() as db:
        persisted_task = await db.get(DailyContentTask, task["id"])
        target = await db.scalar(
            select(DailyContentTaskTarget).where(
                DailyContentTaskTarget.task_id == task["id"],
                DailyContentTaskTarget.agent_id == resources["agent_id"],
            )
        )
        assert persisted_task is not None
        assert target is not None
        persisted_task.status = "succeeded"
        target.status = "succeeded"
        package = _package_row(
            resources=resources,
            task_id=task["id"],
            identity_version_id=target.matrix_identity_version_id,
            version=1,
            status=("ready_for_review" if package_status == "confirmed" else package_status),
        )
        package.status = package_status
        package.confirmed_at = datetime.now(timezone.utc) if confirmed else None
        db.add(package)
        await db.commit()
        await db.refresh(package)
        package_id = package.id
    return task, package_id


async def _all_table_row_counts() -> dict[str, int]:
    async with SessionLocal() as db:
        return {
            table.name: int(await db.scalar(select(func.count()).select_from(table)) or 0)
            for table in Base.metadata.sorted_tables
        }


async def _all_table_rows() -> dict[str, list[tuple]]:
    async with SessionLocal() as db:
        return {
            table.name: deepcopy(
                [
                    tuple(row)
                    for row in (
                        await db.execute(select(table).order_by(*table.primary_key.columns))
                    ).all()
                ]
            )
            for table in Base.metadata.sorted_tables
        }


def _package_row(
    *,
    resources: dict,
    task_id: int,
    identity_version_id: int,
    version: int,
    parent_package_id: int | None = None,
    status: str = "ready_for_review",
) -> MarketingContentPackage:
    return MarketingContentPackage(
        agent_id=resources["agent_id"],
        task_id=task_id,
        matrix_identity_version_id=identity_version_id,
        playbook_version_id=resources["playbook_version_id"],
        parent_package_id=parent_package_id,
        script_id=None,
        version=version,
        generation_type="original" if version == 1 else "rewrite",
        rewrite_type=None if version == 1 else "refresh",
        status=status,
        content_json={
            "title": f"Package version {version}",
            "body_sections": [f"Persisted body version {version}."],
        },
        generation_params_json={"language": "zh-CN"},
        compliance_json={
            "publishable": status == "ready_for_review",
            "status": status,
            "blocked_claims": [],
            "actual_citations": [],
        },
        similarity_json={},
    )


async def _create_additional_knowledge_source(
    client,
    resources: dict,
    *,
    key: str,
    knowledge_base_id: int | None = None,
) -> dict:
    base_id = knowledge_base_id
    if base_id is None:
        created_base = await client.post(
            "/api/v1/knowledge-bases",
            json={"name": f"Additional base {key}", "description": "Isolation test"},
            headers=resources["headers"],
        )
        assert created_base.status_code == 201, created_base.text
        base_id = created_base.json()["id"]
    created_document = await client.post(
        f"/api/v1/knowledge-bases/{base_id}/documents",
        json={
            "title": f"Additional source {key}",
            "content": "A second source with enough text to create a separate owned chunk.",
            "source_type": "text",
            "source_label": f"Additional label {key}",
        },
        headers=resources["headers"],
    )
    assert created_document.status_code == 201, created_document.text
    document_id = created_document.json()["id"]
    current_base = await client.get(
        f"/api/v1/knowledge-bases/{base_id}",
        headers=resources["headers"],
    )
    assert current_base.status_code == 200, current_base.text
    async with SessionLocal() as db:
        chunk = await db.scalar(
            select(KnowledgeChunk).where(
                KnowledgeChunk.agent_id == resources["agent_id"],
                KnowledgeChunk.knowledge_document_id == document_id,
            )
        )
        assert chunk is not None
        chunk_id = chunk.id
    return {
        "knowledge_base_id": base_id,
        "knowledge_revision": current_base.json()["revision"],
        "document_id": document_id,
        "chunk_id": chunk_id,
        "source_label": f"Additional label {key}",
    }


async def _owned_row_counts(agent_id: int) -> tuple[int, int, int, int, int]:
    async with SessionLocal() as db:
        return (
            await db.scalar(
                select(func.count(DailyContentTask.id)).where(DailyContentTask.agent_id == agent_id)
            )
            or 0,
            await db.scalar(
                select(func.count(DailyContentTaskTarget.id)).where(
                    DailyContentTaskTarget.agent_id == agent_id
                )
            )
            or 0,
            await db.scalar(
                select(func.count(DailyTaskKnowledgeSnapshot.id)).where(
                    DailyTaskKnowledgeSnapshot.agent_id == agent_id
                )
            )
            or 0,
            await db.scalar(
                select(func.count(ContentIdempotencyRecord.id)).where(
                    ContentIdempotencyRecord.agent_id == agent_id,
                    ContentIdempotencyRecord.action == "create_task",
                )
            )
            or 0,
            await db.scalar(
                select(func.count(ContentCitation.id)).where(ContentCitation.agent_id == agent_id)
            )
            or 0,
        )


async def _idempotency_count(agent_id: int, action: str) -> int:
    async with SessionLocal() as db:
        return (
            await db.scalar(
                select(func.count(ContentIdempotencyRecord.id)).where(
                    ContentIdempotencyRecord.agent_id == agent_id,
                    ContentIdempotencyRecord.action == action,
                )
            )
            or 0
        )


async def _generation_row_counts(agent_id: int) -> tuple[int, int]:
    async with SessionLocal() as db:
        return (
            await db.scalar(
                select(func.count(MarketingContentPackage.id)).where(
                    MarketingContentPackage.agent_id == agent_id
                )
            )
            or 0,
            await db.scalar(
                select(func.count(ContentCitation.id)).where(ContentCitation.agent_id == agent_id)
            )
            or 0,
        )


async def _rotation_row_count(agent_id: int) -> int:
    async with SessionLocal() as db:
        return (
            await db.scalar(
                select(func.count(ContentRotationRecord.id)).where(
                    ContentRotationRecord.agent_id == agent_id
                )
            )
            or 0
        )


async def test_create_daily_task_is_idempotent_scoped_and_has_no_citations(client):
    first = await _create_agent_resources(
        client,
        phone="13800000071",
        suffix="daily-a",
    )
    second = await _create_agent_resources(
        client,
        phone="13800000072",
        suffix="daily-b",
    )
    body = _task_payload(first)
    request_headers = {**first["headers"], "Idempotency-Key": "daily-create-shared-key"}

    created = await client.post(
        "/api/v1/content-marketing/tasks",
        json=body,
        headers=request_headers,
    )
    assert created.status_code == 201, created.text
    task = created.json()
    assert task["status"] == "draft"
    assert task["checkpoint_json"] == {"stage": "draft", "completed_steps": []}
    assert task["citation_state"] == "not_loaded"
    assert task["citations"] is None
    assert task["actual_citation_count"] is None
    assert "agent_id" not in task
    assert [target["matrix_identity_version_id"] for target in task["targets"]] == [
        first["identity_version_id"]
    ]
    assert task["targets"][0]["status"] == "draft"
    assert task["knowledge_snapshots"] == [
        {
            "id": task["knowledge_snapshots"][0]["id"],
            "knowledge_base_id": first["knowledge_base_id"],
            "knowledge_base_name": "Knowledge daily-a",
            "revision": first["knowledge_revision"],
            "selected_at": task["knowledge_snapshots"][0]["selected_at"],
        }
    ]

    replay = await client.post(
        "/api/v1/content-marketing/tasks",
        json=body,
        headers=request_headers,
    )
    assert replay.status_code == 201, replay.text
    assert replay.json() == task
    assert await _owned_row_counts(first["agent_id"]) == (1, 1, 1, 1, 0)

    changed_body = {**body, "brief": "A different request fingerprint."}
    conflict = await client.post(
        "/api/v1/content-marketing/tasks",
        json=changed_body,
        headers=request_headers,
    )
    assert conflict.status_code == 409
    assert conflict.json()["detail"]["code"] == "CONTENT_IDEMPOTENCY_CONFLICT"
    assert await _owned_row_counts(first["agent_id"]) == (1, 1, 1, 1, 0)

    other_agent_get = await client.get(
        f"/api/v1/content-marketing/tasks/{task['id']}",
        headers=second["headers"],
    )
    assert other_agent_get.status_code == 404
    assert other_agent_get.json()["detail"]["code"] == "CONTENT_DAILY_TASK_NOT_FOUND"

    second_created = await client.post(
        "/api/v1/content-marketing/tasks",
        json=_task_payload(second),
        headers={**second["headers"], "Idempotency-Key": "daily-create-shared-key"},
    )
    assert second_created.status_code == 201, second_created.text
    assert second_created.json()["id"] != task["id"]
    assert await _owned_row_counts(second["agent_id"]) == (1, 1, 1, 1, 0)


async def test_invalid_or_cross_agent_resources_leave_no_task_rows(client):
    first = await _create_agent_resources(
        client,
        phone="13800000073",
        suffix="reject-a",
    )
    second = await _create_agent_resources(
        client,
        phone="13800000074",
        suffix="reject-b",
    )
    base_body = _task_payload(first)
    before = await _owned_row_counts(first["agent_id"])
    assert before == (0, 0, 0, 0, 0)

    forged_owner = await client.post(
        "/api/v1/content-marketing/tasks",
        json={**base_body, "agent_id": second["agent_id"]},
        headers={**first["headers"], "Idempotency-Key": "reject-forged-owner"},
    )
    assert forged_owner.status_code == 422
    assert await _owned_row_counts(first["agent_id"]) == before

    empty_knowledge_response = await client.post(
        "/api/v1/knowledge-bases",
        json={"name": "Empty knowledge reject-a", "description": ""},
        headers=first["headers"],
    )
    assert empty_knowledge_response.status_code == 201
    empty_knowledge = empty_knowledge_response.json()

    invalid_requests = [
        (
            {
                **base_body,
                "playbook_version_id": second["playbook_version_id"],
            },
            "reject-cross-playbook",
            404,
            "CONTENT_PLAYBOOK_VERSION_UNAVAILABLE",
        ),
        (
            {
                **base_body,
                "matrix_identity_version_ids": [second["identity_version_id"]],
            },
            "reject-cross-identity",
            404,
            "CONTENT_MATRIX_IDENTITY_VERSION_UNAVAILABLE",
        ),
        (
            {
                **base_body,
                "knowledge_selections": [
                    {
                        "knowledge_base_id": second["knowledge_base_id"],
                        "revision": second["knowledge_revision"],
                    }
                ],
            },
            "reject-cross-knowledge",
            404,
            "CONTENT_KNOWLEDGE_BASE_UNAVAILABLE",
        ),
        (
            {**base_body, "topic_id": second["topic_id"]},
            "reject-cross-topic",
            404,
            "CONTENT_TOPIC_UNAVAILABLE",
        ),
        (
            {
                **base_body,
                "knowledge_selections": [
                    {
                        "knowledge_base_id": first["knowledge_base_id"],
                        "revision": first["knowledge_revision"] - 1,
                    }
                ],
            },
            "reject-stale-knowledge",
            409,
            "CONTENT_KNOWLEDGE_REVISION_UNAVAILABLE",
        ),
        (
            {
                **base_body,
                "knowledge_selections": [
                    {
                        "knowledge_base_id": empty_knowledge["id"],
                        "revision": empty_knowledge["revision"],
                    }
                ],
            },
            "reject-empty-knowledge",
            404,
            "CONTENT_KNOWLEDGE_BASE_UNAVAILABLE",
        ),
        (
            {
                **base_body,
                "generation_params_json": {
                    "layers": [[{"delivery": {"auto_publish": True}}]],
                },
            },
            "reject-real-publish",
            422,
            "CONTENT_REAL_PUBLISH_FIELD_FORBIDDEN",
        ),
    ]
    for body, key, expected_status, expected_code in invalid_requests:
        response = await client.post(
            "/api/v1/content-marketing/tasks",
            json=body,
            headers={**first["headers"], "Idempotency-Key": key},
        )
        assert response.status_code == expected_status, response.text
        assert response.json()["detail"]["code"] == expected_code
        assert await _owned_row_counts(first["agent_id"]) == before

    deactivated_playbook = await client.patch(
        f"/api/v1/content-marketing/playbooks/{first['playbook_id']}/status",
        json={"status": "inactive"},
        headers=first["headers"],
    )
    assert deactivated_playbook.status_code == 200
    inactive_playbook = await client.post(
        "/api/v1/content-marketing/tasks",
        json=base_body,
        headers={**first["headers"], "Idempotency-Key": "reject-inactive-playbook"},
    )
    assert inactive_playbook.status_code == 404
    assert inactive_playbook.json()["detail"]["code"] == "CONTENT_PLAYBOOK_VERSION_UNAVAILABLE"
    assert await _owned_row_counts(first["agent_id"]) == before
    reactivated_playbook = await client.patch(
        f"/api/v1/content-marketing/playbooks/{first['playbook_id']}/status",
        json={"status": "active"},
        headers=first["headers"],
    )
    assert reactivated_playbook.status_code == 200

    deactivated_identity = await client.patch(
        f"/api/v1/content-marketing/identities/{first['identity_id']}/status",
        json={"status": "inactive"},
        headers=first["headers"],
    )
    assert deactivated_identity.status_code == 200
    inactive_identity = await client.post(
        "/api/v1/content-marketing/tasks",
        json=base_body,
        headers={**first["headers"], "Idempotency-Key": "reject-inactive-identity"},
    )
    assert inactive_identity.status_code == 404
    assert (
        inactive_identity.json()["detail"]["code"] == "CONTENT_MATRIX_IDENTITY_VERSION_UNAVAILABLE"
    )
    assert await _owned_row_counts(first["agent_id"]) == before
    reactivated_identity = await client.patch(
        f"/api/v1/content-marketing/identities/{first['identity_id']}/status",
        json={"status": "active"},
        headers=first["headers"],
    )
    assert reactivated_identity.status_code == 200

    async with SessionLocal() as db:
        account = await db.get(SocialAccount, first["account_id"])
        assert account is not None
        account.status = "inactive"
        await db.commit()
    inactive_account = await client.post(
        "/api/v1/content-marketing/tasks",
        json=base_body,
        headers={**first["headers"], "Idempotency-Key": "reject-inactive-account"},
    )
    assert inactive_account.status_code == 404
    assert inactive_account.json()["detail"]["code"] == "CONTENT_SOCIAL_ACCOUNT_UNAVAILABLE"
    assert await _owned_row_counts(first["agent_id"]) == before
    async with SessionLocal() as db:
        account = await db.get(SocialAccount, first["account_id"])
        assert account is not None
        account.status = "active"
        await db.commit()

    async with SessionLocal() as db:
        knowledge_base = await db.get(KnowledgeBase, first["knowledge_base_id"])
        assert knowledge_base is not None
        knowledge_base.status = "inactive"
        await db.commit()
    inactive_knowledge = await client.post(
        "/api/v1/content-marketing/tasks",
        json=base_body,
        headers={**first["headers"], "Idempotency-Key": "reject-inactive-knowledge"},
    )
    assert inactive_knowledge.status_code == 404
    assert inactive_knowledge.json()["detail"]["code"] == "CONTENT_KNOWLEDGE_BASE_UNAVAILABLE"
    assert await _owned_row_counts(first["agent_id"]) == before
    async with SessionLocal() as db:
        knowledge_base = await db.get(KnowledgeBase, first["knowledge_base_id"])
        assert knowledge_base is not None
        knowledge_base.status = "active"
        await db.commit()

    missing_key = await client.post(
        "/api/v1/content-marketing/tasks",
        json=base_body,
        headers=first["headers"],
    )
    assert missing_key.status_code == 422
    assert missing_key.json()["detail"]["code"] == "CONTENT_IDEMPOTENCY_KEY_REQUIRED"
    assert await _owned_row_counts(first["agent_id"]) == before


async def test_queue_daily_task_is_owned_and_idempotent(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000075",
        suffix="queue-a",
    )
    other = await register_user(client, "13800000076", nickname="Queue Other")
    created_response = await client.post(
        "/api/v1/content-marketing/tasks",
        json=_task_payload(resources),
        headers={**resources["headers"], "Idempotency-Key": "queue-create"},
    )
    assert created_response.status_code == 201, created_response.text
    task = created_response.json()
    queue_headers = {**resources["headers"], "Idempotency-Key": "queue-once"}

    unauthenticated = await client.post(
        f"/api/v1/content-marketing/tasks/{task['id']}/queue",
        headers={"Idempotency-Key": "queue-unauthenticated"},
    )
    assert unauthenticated.status_code == 401

    queued_response = await client.post(
        f"/api/v1/content-marketing/tasks/{task['id']}/queue",
        headers=queue_headers,
    )
    assert queued_response.status_code == 200, queued_response.text
    queued = queued_response.json()
    assert queued["status"] == "queued"
    assert queued["checkpoint_json"] == {"stage": "queued", "completed_steps": []}
    assert [target["status"] for target in queued["targets"]] == ["queued"]
    assert queued["retry_count"] == 0

    replay = await client.post(
        f"/api/v1/content-marketing/tasks/{task['id']}/queue",
        headers=queue_headers,
    )
    assert replay.status_code == 200, replay.text
    assert replay.json() == queued
    assert await _idempotency_count(resources["agent_id"], "execute_task") == 1
    assert await _generation_row_counts(resources["agent_id"]) == (0, 0)

    second_task_response = await client.post(
        "/api/v1/content-marketing/tasks",
        json=_task_payload(resources),
        headers={**resources["headers"], "Idempotency-Key": "queue-create-second"},
    )
    assert second_task_response.status_code == 201, second_task_response.text
    second_task = second_task_response.json()
    conflicting_reuse = await client.post(
        f"/api/v1/content-marketing/tasks/{second_task['id']}/queue",
        headers=queue_headers,
    )
    assert conflicting_reuse.status_code == 409
    assert conflicting_reuse.json()["detail"]["code"] == "CONTENT_IDEMPOTENCY_CONFLICT"
    unchanged_second_task = await client.get(
        f"/api/v1/content-marketing/tasks/{second_task['id']}",
        headers=resources["headers"],
    )
    assert unchanged_second_task.status_code == 200
    assert unchanged_second_task.json()["status"] == "draft"
    assert await _idempotency_count(resources["agent_id"], "execute_task") == 1

    other_response = await client.post(
        f"/api/v1/content-marketing/tasks/{task['id']}/queue",
        headers={
            "Authorization": f"Bearer {other['access_token']}",
            "Idempotency-Key": "queue-other-agent",
        },
    )
    assert other_response.status_code == 404
    assert other_response.json()["detail"]["code"] == "CONTENT_DAILY_TASK_NOT_FOUND"
    assert await _idempotency_count(other["user"]["id"], "execute_task") == 0

    invalid_transition = await client.post(
        f"/api/v1/content-marketing/tasks/{task['id']}/queue",
        headers={**resources["headers"], "Idempotency-Key": "queue-again-new-key"},
    )
    assert invalid_transition.status_code == 422
    assert invalid_transition.json()["detail"]["code"] == "CONTENT_TASK_INVALID_TRANSITION"
    assert await _idempotency_count(resources["agent_id"], "execute_task") == 1

    missing_key = await client.post(
        f"/api/v1/content-marketing/tasks/{task['id']}/queue",
        headers=resources["headers"],
    )
    assert missing_key.status_code == 422
    assert missing_key.json()["detail"]["code"] == "CONTENT_IDEMPOTENCY_KEY_REQUIRED"


async def test_failed_and_partial_retry_preserve_checkpoint_without_duplicate_work(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000077",
        suffix="retry-a",
    )
    second_identity_version_id = await _create_second_identity(
        client,
        resources,
        suffix="retry",
    )

    for status in ("failed", "partial"):
        payload = _task_payload(resources)
        payload["matrix_identity_version_ids"].append(second_identity_version_id)
        created_response = await client.post(
            "/api/v1/content-marketing/tasks",
            json=payload,
            headers={
                **resources["headers"],
                "Idempotency-Key": f"retry-create-{status}",
            },
        )
        assert created_response.status_code == 201, created_response.text
        task_id = created_response.json()["id"]
        checkpoint = {
            "stage": status,
            "completed_steps": ["retrieve", "outline"],
            "partial_results": {"preserved_package_ids": [101]},
        }
        async with SessionLocal() as db:
            task = await db.get(DailyContentTask, task_id)
            assert task is not None
            targets = list(
                (
                    await db.scalars(
                        select(DailyContentTaskTarget)
                        .where(
                            DailyContentTaskTarget.task_id == task_id,
                            DailyContentTaskTarget.agent_id == resources["agent_id"],
                        )
                        .order_by(DailyContentTaskTarget.ordinal.asc())
                    )
                ).all()
            )
            assert len(targets) == 2
            retry_target, completed_target = targets
            task.status = status
            task.checkpoint_json = checkpoint
            task.current_step = "compose"
            task.error_step = "compose"
            task.error_summary = "provider timeout"
            task.retry_count = 2
            retry_target.status = status
            retry_target.current_step = "compose"
            retry_target.error_summary = "provider timeout"
            retry_target.retry_count = 4
            completed_target.status = "succeeded"
            completed_target.current_step = "done"
            completed_target.retry_count = 7
            await db.commit()

        retry_headers = {
            **resources["headers"],
            "Idempotency-Key": f"retry-once-{status}",
        }
        retried_response = await client.post(
            f"/api/v1/content-marketing/tasks/{task_id}/retry",
            headers=retry_headers,
        )
        assert retried_response.status_code == 200, retried_response.text
        retried = retried_response.json()
        assert retried["status"] == "queued"
        assert retried["checkpoint_json"] == {**checkpoint, "stage": "queued"}
        assert retried["current_step"] == "compose"
        assert retried["error_step"] == "compose"
        assert retried["error_summary"] == "provider timeout"
        assert retried["retry_count"] == 3
        assert [target["status"] for target in retried["targets"]] == ["queued", "succeeded"]
        assert [target["retry_count"] for target in retried["targets"]] == [5, 7]

        replay = await client.post(
            f"/api/v1/content-marketing/tasks/{task_id}/retry",
            headers=retry_headers,
        )
        assert replay.status_code == 200, replay.text
        assert replay.json() == retried

        invalid_transition = await client.post(
            f"/api/v1/content-marketing/tasks/{task_id}/retry",
            headers={
                **resources["headers"],
                "Idempotency-Key": f"retry-new-key-{status}",
            },
        )
        assert invalid_transition.status_code == 422
        assert invalid_transition.json()["detail"]["code"] == "CONTENT_TASK_INVALID_TRANSITION"

    assert await _idempotency_count(resources["agent_id"], "retry_task") == 2
    assert await _generation_row_counts(resources["agent_id"]) == (0, 0)


async def test_concurrent_workers_claim_one_task_once_without_duplicate_charge(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000078",
        suffix="claim-a",
    )
    other = await register_user(client, "13800000079", nickname="Claim Other")
    created = await client.post(
        "/api/v1/content-marketing/tasks",
        json=_task_payload(resources),
        headers={**resources["headers"], "Idempotency-Key": "claim-create"},
    )
    assert created.status_code == 201, created.text
    task_id = created.json()["id"]
    queued = await client.post(
        f"/api/v1/content-marketing/tasks/{task_id}/queue",
        headers={**resources["headers"], "Idempotency-Key": "claim-queue"},
    )
    assert queued.status_code == 200, queued.text

    async def claim(agent_id: int):
        async with SessionLocal() as db:
            return await claim_queued_daily_content_task(
                db,
                agent_id=agent_id,
                task_id=task_id,
                current_step="compose",
            )

    claims = await asyncio.gather(
        claim(resources["agent_id"]),
        claim(resources["agent_id"]),
    )
    winners = [item for item in claims if item is not None]
    assert len(winners) == 1
    winner = winners[0]
    assert winner.task.status == "running"
    assert winner.task.current_step == "compose"
    assert winner.task.started_at is not None
    assert winner.task.checkpoint_json == {"stage": "running", "completed_steps": []}
    assert winner.task.retry_count == 0
    claimed_targets = [target for target in winner.targets if target.status == "running"]
    assert len(claimed_targets) == 1
    assert claimed_targets[0].retry_count == 0
    assert claimed_targets[0].current_step == "compose"

    fake_execution_count: dict[int, int] = {}
    fake_charge_count: dict[int, int] = {}
    for claimed in winners:
        for target in claimed.targets:
            if target.status != "running":
                continue
            fake_execution_count[target.id] = fake_execution_count.get(target.id, 0) + 1
            fake_charge_count[target.id] = fake_charge_count.get(target.id, 0) + 1
    assert fake_execution_count == {claimed_targets[0].id: 1}
    assert fake_charge_count == {claimed_targets[0].id: 1}

    before_replay = await client.get(
        f"/api/v1/content-marketing/tasks/{task_id}",
        headers=resources["headers"],
    )
    assert before_replay.status_code == 200
    async with SessionLocal() as db:
        with pytest.raises(DailyTaskServiceError) as other_agent_write:
            await record_claimed_daily_task_failure(
                db,
                agent_id=other["user"]["id"],
                task_id=task_id,
                succeeded_target_ids=[],
                failed_target_ids=[claimed_targets[0].id],
                expected_task_retry_count=winner.task.retry_count,
                expected_target_retry_counts={
                    claimed_targets[0].id: claimed_targets[0].retry_count
                },
                completed_steps=[],
                error_step="compose",
                error_summary="cross-agent fake failure",
            )
    assert other_agent_write.value.code.value == "CONTENT_DAILY_TASK_NOT_FOUND"
    assert await claim(resources["agent_id"]) is None
    assert await claim(other["user"]["id"]) is None
    after_replay = await client.get(
        f"/api/v1/content-marketing/tasks/{task_id}",
        headers=resources["headers"],
    )
    assert after_replay.json() == before_replay.json()
    assert fake_execution_count == {claimed_targets[0].id: 1}
    assert fake_charge_count == {claimed_targets[0].id: 1}
    assert await _generation_row_counts(resources["agent_id"]) == (0, 0)


async def test_stale_worker_cannot_overwrite_new_retry_attempt(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000080",
        suffix="stale-a",
    )
    created = await client.post(
        "/api/v1/content-marketing/tasks",
        json=_task_payload(resources),
        headers={**resources["headers"], "Idempotency-Key": "stale-create"},
    )
    assert created.status_code == 201, created.text
    task_id = created.json()["id"]
    queued = await client.post(
        f"/api/v1/content-marketing/tasks/{task_id}/queue",
        headers={**resources["headers"], "Idempotency-Key": "stale-queue"},
    )
    assert queued.status_code == 200, queued.text

    async with SessionLocal() as db:
        attempt_zero = await claim_queued_daily_content_task(
            db,
            agent_id=resources["agent_id"],
            task_id=task_id,
            current_step="compose",
        )
    assert attempt_zero is not None
    attempt_zero_targets = {
        target.id: target.retry_count
        for target in attempt_zero.targets
        if target.status == "running"
    }
    assert attempt_zero.task.retry_count == 0
    assert len(attempt_zero_targets) == 1

    async with SessionLocal() as db:
        failed = await record_claimed_daily_task_failure(
            db,
            agent_id=resources["agent_id"],
            task_id=task_id,
            succeeded_target_ids=[],
            failed_target_ids=list(attempt_zero_targets),
            expected_task_retry_count=attempt_zero.task.retry_count,
            expected_target_retry_counts=attempt_zero_targets,
            completed_steps=["retrieve", "outline"],
            error_step="compose",
            error_summary="fake provider timeout",
            partial_results={"outline": "preserved fake outline"},
        )
    assert failed.task.status == "failed"
    assert failed.task.current_step == "compose"
    assert failed.task.error_step == "compose"
    assert failed.task.error_summary == "fake provider timeout"
    assert failed.task.checkpoint_json == {
        "stage": "failed",
        "completed_steps": ["retrieve", "outline"],
        "partial_results": {"outline": "preserved fake outline"},
    }
    assert [target.status for target in failed.targets] == ["failed"]

    failed_snapshot = await client.get(
        f"/api/v1/content-marketing/tasks/{task_id}",
        headers=resources["headers"],
    )
    async with SessionLocal() as db:
        with pytest.raises(DailyTaskServiceError) as duplicate:
            await record_claimed_daily_task_failure(
                db,
                agent_id=resources["agent_id"],
                task_id=task_id,
                succeeded_target_ids=[],
                failed_target_ids=list(attempt_zero_targets),
                expected_task_retry_count=0,
                expected_target_retry_counts=attempt_zero_targets,
                completed_steps=["retrieve", "outline"],
                error_step="compose",
                error_summary="duplicate completion",
            )
    assert duplicate.value.code.value == "CONTENT_TASK_INVALID_TRANSITION"
    failed_after_duplicate = await client.get(
        f"/api/v1/content-marketing/tasks/{task_id}",
        headers=resources["headers"],
    )
    assert failed_after_duplicate.json() == failed_snapshot.json()

    retried = await client.post(
        f"/api/v1/content-marketing/tasks/{task_id}/retry",
        headers={**resources["headers"], "Idempotency-Key": "stale-retry"},
    )
    assert retried.status_code == 200, retried.text
    assert retried.json()["retry_count"] == 1
    async with SessionLocal() as db:
        attempt_one = await claim_queued_daily_content_task(
            db,
            agent_id=resources["agent_id"],
            task_id=task_id,
            current_step="compose_retry",
        )
    assert attempt_one is not None
    assert attempt_one.task.retry_count == 1
    attempt_one_targets = {
        target.id: target.retry_count
        for target in attempt_one.targets
        if target.status == "running"
    }
    assert list(attempt_one_targets.values()) == [1]
    attempt_one_snapshot = await client.get(
        f"/api/v1/content-marketing/tasks/{task_id}",
        headers=resources["headers"],
    )

    async with SessionLocal() as db:
        with pytest.raises(DailyTaskServiceError) as stale:
            await record_claimed_daily_task_failure(
                db,
                agent_id=resources["agent_id"],
                task_id=task_id,
                succeeded_target_ids=[],
                failed_target_ids=list(attempt_zero_targets),
                expected_task_retry_count=0,
                expected_target_retry_counts=attempt_zero_targets,
                completed_steps=["retrieve", "outline"],
                error_step="compose",
                error_summary="late attempt zero timeout",
            )
    assert stale.value.code.value == "CONTENT_TASK_INVALID_TRANSITION"
    after_stale = await client.get(
        f"/api/v1/content-marketing/tasks/{task_id}",
        headers=resources["headers"],
    )
    assert after_stale.json() == attempt_one_snapshot.json()
    assert await _generation_row_counts(resources["agent_id"]) == (0, 0)


async def test_partial_failure_preserves_succeeded_target_across_retry_claim(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000081",
        suffix="partial-a",
    )
    second_identity_version_id = await _create_second_identity(
        client,
        resources,
        suffix="partial",
    )
    payload = _task_payload(resources)
    payload["matrix_identity_version_ids"].append(second_identity_version_id)
    created = await client.post(
        "/api/v1/content-marketing/tasks",
        json=payload,
        headers={**resources["headers"], "Idempotency-Key": "partial-create"},
    )
    assert created.status_code == 201, created.text
    task_id = created.json()["id"]
    queued = await client.post(
        f"/api/v1/content-marketing/tasks/{task_id}/queue",
        headers={**resources["headers"], "Idempotency-Key": "partial-queue"},
    )
    assert queued.status_code == 200, queued.text
    async with SessionLocal() as db:
        first_claim = await claim_queued_daily_content_task(
            db,
            agent_id=resources["agent_id"],
            task_id=task_id,
            current_step="compose",
        )
    assert first_claim is not None
    first_running = [target for target in first_claim.targets if target.status == "running"]
    assert len(first_running) == 2
    succeeded_target, failed_target = first_running
    first_attempts = {target.id: target.retry_count for target in first_running}

    fake_execution_count = {target.id: 1 for target in first_running}
    fake_charge_count = {target.id: 1 for target in first_running}
    async with SessionLocal() as db:
        partial = await record_claimed_daily_task_failure(
            db,
            agent_id=resources["agent_id"],
            task_id=task_id,
            succeeded_target_ids=[succeeded_target.id],
            failed_target_ids=[failed_target.id],
            expected_task_retry_count=first_claim.task.retry_count,
            expected_target_retry_counts=first_attempts,
            completed_steps=["retrieve", "compose"],
            error_step="compliance",
            error_summary="fake compliance interruption",
            partial_results={"completed_target_ids": [succeeded_target.id]},
        )
    assert partial.task.status == "partial"
    assert partial.task.checkpoint_json == {
        "stage": "partial",
        "completed_steps": ["retrieve", "compose"],
        "partial_results": {"completed_target_ids": [succeeded_target.id]},
    }
    assert [target.status for target in partial.targets] == ["succeeded", "failed"]

    retried = await client.post(
        f"/api/v1/content-marketing/tasks/{task_id}/retry",
        headers={**resources["headers"], "Idempotency-Key": "partial-retry"},
    )
    assert retried.status_code == 200, retried.text
    assert [target["status"] for target in retried.json()["targets"]] == [
        "succeeded",
        "queued",
    ]
    async with SessionLocal() as db:
        second_claim = await claim_queued_daily_content_task(
            db,
            agent_id=resources["agent_id"],
            task_id=task_id,
            current_step="compliance_retry",
        )
    assert second_claim is not None
    second_running = [target for target in second_claim.targets if target.status == "running"]
    assert [target.id for target in second_running] == [failed_target.id]
    assert (
        next(target for target in second_claim.targets if target.id == succeeded_target.id).status
        == "succeeded"
    )
    fake_execution_count[failed_target.id] += 1
    fake_charge_count[failed_target.id] += 1
    assert fake_execution_count == {succeeded_target.id: 1, failed_target.id: 2}
    assert fake_charge_count == {succeeded_target.id: 1, failed_target.id: 2}

    before_stale_target = await client.get(
        f"/api/v1/content-marketing/tasks/{task_id}",
        headers=resources["headers"],
    )
    current_target_attempts = {target.id: target.retry_count for target in second_running}
    stale_target_attempts = {
        target_id: retry_count - 1 for target_id, retry_count in current_target_attempts.items()
    }
    async with SessionLocal() as db:
        with pytest.raises(DailyTaskServiceError):
            await record_claimed_daily_task_failure(
                db,
                agent_id=resources["agent_id"],
                task_id=task_id,
                succeeded_target_ids=[],
                failed_target_ids=[failed_target.id],
                expected_task_retry_count=second_claim.task.retry_count,
                expected_target_retry_counts=stale_target_attempts,
                completed_steps=["retrieve", "compose"],
                error_step="compliance_retry",
                error_summary="stale target attempt",
            )
    after_stale_target = await client.get(
        f"/api/v1/content-marketing/tasks/{task_id}",
        headers=resources["headers"],
    )
    assert after_stale_target.json() == before_stale_target.json()
    assert await _generation_row_counts(resources["agent_id"]) == (0, 0)


async def test_success_persists_one_package_and_only_actual_citations_per_target(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000082",
        suffix="success-a",
    )
    second_identity_id = await _create_second_identity(
        client,
        resources,
        suffix="success",
    )
    claimed = await _create_claimed_task(
        client,
        resources,
        key="success",
        identity_version_ids=[resources["identity_version_id"], second_identity_id],
    )
    running_targets = [target for target in claimed.targets if target.status == "running"]
    assert len(running_targets) == 2
    ready_result = _rotated_result(
        resources,
        task=claimed.task,
        target=running_targets[0],
        title="Ready factual draft",
    )
    blocked_result = _rotated_result(
        resources,
        task=claimed.task,
        target=running_targets[1],
        title="Review-required factual draft",
        claims=[
            {
                "claim_key": "risk-1",
                "claim_text": "An unsupported outcome statement.",
                "risk_level": "high",
            }
        ],
    )
    assert blocked_result.status == "compliance_blocked"
    results = {
        running_targets[0].id: ready_result,
        running_targets[1].id: blocked_result,
    }
    attempts = {target.id: target.retry_count for target in running_targets}

    async with SessionLocal() as db:
        completed = await record_claimed_daily_task_success(
            db,
            agent_id=resources["agent_id"],
            task_id=claimed.task.id,
            results_by_target_id=results,
            expected_task_retry_count=claimed.task.retry_count,
            expected_target_retry_counts=attempts,
            completed_steps=["retrieve", "compose", "persist"],
        )
    assert completed.task.status == "succeeded"
    assert completed.task.current_step == "persist"
    assert completed.task.completed_at is not None
    assert completed.task.checkpoint_json == {
        "stage": "succeeded",
        "completed_steps": ["retrieve", "compose", "persist"],
    }
    assert [target.status for target in completed.targets] == ["succeeded", "succeeded"]

    async with SessionLocal() as db:
        packages = list(
            (
                await db.scalars(
                    select(MarketingContentPackage)
                    .where(
                        MarketingContentPackage.agent_id == resources["agent_id"],
                        MarketingContentPackage.task_id == claimed.task.id,
                    )
                    .order_by(MarketingContentPackage.id.asc())
                )
            ).all()
        )
        citations = list(
            (
                await db.scalars(
                    select(ContentCitation)
                    .where(ContentCitation.agent_id == resources["agent_id"])
                    .order_by(ContentCitation.id.asc())
                )
            ).all()
        )
        rotations = list(
            (
                await db.scalars(
                    select(ContentRotationRecord)
                    .where(ContentRotationRecord.agent_id == resources["agent_id"])
                    .order_by(ContentRotationRecord.id.asc())
                )
            ).all()
        )
        assert len(packages) == 2
        assert {package.matrix_identity_version_id for package in packages} == {
            target.matrix_identity_version_id for target in running_targets
        }
        assert {package.version for package in packages} == {1}
        assert {package.generation_type for package in packages} == {"original"}
        assert all(package.parent_package_id is None for package in packages)
        assert all(package.rewrite_type is None for package in packages)
        assert {package.status for package in packages} == {
            "ready_for_review",
            "compliance_blocked",
        }
        assert all(package.generation_params_json == {"language": "zh-CN"} for package in packages)
        assert all(package.similarity_json == {} for package in packages)
        assert len(citations) == 2
        assert len(rotations) == 2
        assert {citation.package_id for citation in citations} == {
            package.id for package in packages
        }
        assert {rotation.package_id for rotation in rotations} == {
            package.id for package in packages
        }
        result_by_identity = {
            target.matrix_identity_version_id: results[target.id] for target in running_targets
        }
        package_by_id = {package.id: package for package in packages}
        for rotation in rotations:
            expected = result_by_identity[
                package_by_id[rotation.package_id].matrix_identity_version_id
            ].rotation.persistence_facts
            assert {field: getattr(rotation, field) for field in expected} == expected
        assert all(
            citation.knowledge_chunk_id == resources["knowledge_chunk_id"] for citation in citations
        )
        assert sum(len(package.compliance_json["actual_citations"]) for package in packages) == 2
        ready_package = next(
            package for package in packages if package.status == "ready_for_review"
        )
        blocked_package = next(
            package for package in packages if package.status == "compliance_blocked"
        )
        assert ready_package.content_json == ready_result.platform_neutral_ir
        assert ready_package.compliance_json["publishable"] is True
        assert blocked_package.compliance_json["publishable"] is False
        assert blocked_package.compliance_json["status"] == "compliance_blocked"
        assert blocked_package.compliance_json["blocked_claims"] == [
            {
                "claim_key": "risk-1",
                "claim_text": "An unsupported outcome statement.",
                "claim_type": "unclassified",
                "reason_code": "EVIDENCE_REQUIRED",
            }
        ]


async def test_success_rejects_missing_or_mismatched_rotation_facts_without_writes(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000111",
        suffix="rotation-guard",
    )
    other = await register_user(client, "13800000112", nickname="Rotation Other")
    claimed = await _create_claimed_task(client, resources, key="rotation-guard")
    target = next(target for target in claimed.targets if target.status == "running")
    trusted = _rotated_result(resources, task=claimed.task, target=target)
    assert trusted.rotation is not None

    def with_rotation(**changes):
        rotation = replace(trusted.rotation, **changes)
        return replace(trusted, rotation=rotation, rotation_attempts=(rotation,))

    selected_not_in_attempts = replace(
        trusted,
        rotation=replace(trusted.rotation, generation_id="unlinked-generation"),
    )
    invalid_results = [
        _structured_result(resources),
        with_rotation(agent_id=other["user"]["id"]),
        with_rotation(task_id=claimed.task.id + 1),
        with_rotation(matrix_identity_version_id=target.matrix_identity_version_id + 1),
        with_rotation(task_date=claimed.task.task_date + timedelta(days=1)),
        selected_not_in_attempts,
        with_rotation(requires_manual_review=True),
    ]
    before_response = await client.get(
        f"/api/v1/content-marketing/tasks/{claimed.task.id}",
        headers=resources["headers"],
    )
    before_counts = await _all_table_row_counts()

    for result in invalid_results:
        async with SessionLocal() as db:
            with pytest.raises(DailyTaskServiceError) as rejected:
                await record_claimed_daily_task_success(
                    db,
                    agent_id=resources["agent_id"],
                    task_id=claimed.task.id,
                    results_by_target_id={target.id: result},
                    expected_task_retry_count=claimed.task.retry_count,
                    expected_target_retry_counts={target.id: target.retry_count},
                    completed_steps=["persist"],
                )
        assert rejected.value.code.value == "CONTENT_TASK_INVALID_TRANSITION"
        after_response = await client.get(
            f"/api/v1/content-marketing/tasks/{claimed.task.id}",
            headers=resources["headers"],
        )
        assert after_response.json() == before_response.json()
        assert await _all_table_row_counts() == before_counts


async def test_success_persists_rotation_facts_without_recomputing_them(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000113",
        suffix="rotation-authority",
    )
    claimed = await _create_claimed_task(client, resources, key="rotation-authority")
    target = next(target for target in claimed.targets if target.status == "running")
    result = _rotated_result(resources, task=claimed.task, target=target)
    assert result.rotation is not None
    authoritative_rotation = replace(
        result.rotation,
        topic="Do not derive facts from this text",
        topic_fingerprint="f" * 64,
        similarity_score_minor=1234,
    )
    result = replace(
        result,
        rotation=authoritative_rotation,
        rotation_attempts=(authoritative_rotation,),
    )

    async with SessionLocal() as db:
        await record_claimed_daily_task_success(
            db,
            agent_id=resources["agent_id"],
            task_id=claimed.task.id,
            results_by_target_id={target.id: result},
            expected_task_retry_count=claimed.task.retry_count,
            expected_target_retry_counts={target.id: target.retry_count},
            completed_steps=["persist"],
        )

    async with SessionLocal() as db:
        rotation = await db.scalar(
            select(ContentRotationRecord).where(
                ContentRotationRecord.agent_id == resources["agent_id"]
            )
        )
        assert rotation is not None
        assert rotation.topic_fingerprint == "f" * 64
        assert rotation.similarity_score_minor == 1234


async def test_rotation_constraint_failure_rolls_back_task_package_and_citation(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000114",
        suffix="rotation-rollback",
    )
    claimed = await _create_claimed_task(client, resources, key="rotation-rollback")
    target = next(target for target in claimed.targets if target.status == "running")
    result = _rotated_result(resources, task=claimed.task, target=target)
    assert result.rotation is not None
    invalid_rotation = replace(result.rotation, similarity_score_minor=10_001)
    result = replace(
        result,
        rotation=invalid_rotation,
        rotation_attempts=(invalid_rotation,),
    )
    before_response = await client.get(
        f"/api/v1/content-marketing/tasks/{claimed.task.id}",
        headers=resources["headers"],
    )
    before_counts = await _all_table_row_counts()

    async with SessionLocal() as db:
        with pytest.raises(IntegrityError):
            await record_claimed_daily_task_success(
                db,
                agent_id=resources["agent_id"],
                task_id=claimed.task.id,
                results_by_target_id={target.id: result},
                expected_task_retry_count=claimed.task.retry_count,
                expected_target_retry_counts={target.id: target.retry_count},
                completed_steps=["persist"],
            )

    after_response = await client.get(
        f"/api/v1/content-marketing/tasks/{claimed.task.id}",
        headers=resources["headers"],
    )
    assert after_response.json() == before_response.json()
    assert await _all_table_row_counts() == before_counts


async def test_concurrent_and_duplicate_success_completion_persist_once(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000083",
        suffix="complete-race",
    )
    claimed = await _create_claimed_task(client, resources, key="complete-race")
    target = next(target for target in claimed.targets if target.status == "running")
    result = _rotated_result(resources, task=claimed.task, target=target)

    async def complete_once():
        async with SessionLocal() as db:
            return await record_claimed_daily_task_success(
                db,
                agent_id=resources["agent_id"],
                task_id=claimed.task.id,
                results_by_target_id={target.id: result},
                expected_task_retry_count=claimed.task.retry_count,
                expected_target_retry_counts={target.id: target.retry_count},
                completed_steps=["persist"],
            )

    outcomes = await asyncio.gather(complete_once(), complete_once(), return_exceptions=True)
    successes = [outcome for outcome in outcomes if not isinstance(outcome, Exception)]
    failures = [outcome for outcome in outcomes if isinstance(outcome, Exception)]
    fake_execution_count = len(successes)
    fake_charge_count = len(successes)
    assert len(successes) == 1
    assert len(failures) == 1
    assert isinstance(failures[0], DailyTaskServiceError)
    assert fake_execution_count == 1
    assert fake_charge_count == 1
    assert await _generation_row_counts(resources["agent_id"]) == (1, 1)
    assert await _rotation_row_count(resources["agent_id"]) == 1

    before_replay = await client.get(
        f"/api/v1/content-marketing/tasks/{claimed.task.id}",
        headers=resources["headers"],
    )
    with pytest.raises(DailyTaskServiceError):
        await complete_once()
    after_replay = await client.get(
        f"/api/v1/content-marketing/tasks/{claimed.task.id}",
        headers=resources["headers"],
    )
    assert after_replay.json() == before_replay.json()
    assert await _generation_row_counts(resources["agent_id"]) == (1, 1)
    assert await _rotation_row_count(resources["agent_id"]) == 1


async def test_success_rejects_stale_ownership_and_result_set_without_writes(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000084",
        suffix="success-guard",
    )
    other = await register_user(client, "13800000085", nickname="Success Other")
    second_identity_id = await _create_second_identity(
        client,
        resources,
        suffix="success-guard",
    )
    claimed = await _create_claimed_task(
        client,
        resources,
        key="success-guard",
        identity_version_ids=[resources["identity_version_id"], second_identity_id],
    )
    targets = [target for target in claimed.targets if target.status == "running"]
    results = {
        target.id: _rotated_result(resources, task=claimed.task, target=target)
        for target in targets
    }
    attempts = {target.id: target.retry_count for target in targets}

    invalid_calls = [
        {
            "agent_id": resources["agent_id"],
            "results": results,
            "task_attempt": claimed.task.retry_count + 1,
            "target_attempts": attempts,
        },
        {
            "agent_id": resources["agent_id"],
            "results": results,
            "task_attempt": claimed.task.retry_count,
            "target_attempts": {**attempts, targets[0].id: targets[0].retry_count + 1},
        },
        {
            "agent_id": other["user"]["id"],
            "results": results,
            "task_attempt": claimed.task.retry_count,
            "target_attempts": attempts,
        },
        {
            "agent_id": resources["agent_id"],
            "results": {targets[0].id: results[targets[0].id]},
            "task_attempt": claimed.task.retry_count,
            "target_attempts": attempts,
        },
        {
            "agent_id": resources["agent_id"],
            "results": {
                **results,
                999_999: _rotated_result(
                    resources,
                    task=claimed.task,
                    target=targets[0],
                ),
            },
            "task_attempt": claimed.task.retry_count,
            "target_attempts": attempts,
        },
    ]
    before = await client.get(
        f"/api/v1/content-marketing/tasks/{claimed.task.id}",
        headers=resources["headers"],
    )
    for invalid in invalid_calls:
        async with SessionLocal() as db:
            with pytest.raises(DailyTaskServiceError):
                await record_claimed_daily_task_success(
                    db,
                    agent_id=invalid["agent_id"],
                    task_id=claimed.task.id,
                    results_by_target_id=invalid["results"],
                    expected_task_retry_count=invalid["task_attempt"],
                    expected_target_retry_counts=invalid["target_attempts"],
                    completed_steps=["persist"],
                )
        after = await client.get(
            f"/api/v1/content-marketing/tasks/{claimed.task.id}",
            headers=resources["headers"],
        )
        assert after.json() == before.json()
        assert await _generation_row_counts(resources["agent_id"]) == (0, 0)


async def test_success_rejects_illegal_task_or_other_target_state(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000086",
        suffix="success-state",
    )
    illegal_task = await _create_claimed_task(
        client,
        resources,
        key="illegal-task",
    )
    illegal_target = next(target for target in illegal_task.targets if target.status == "running")
    async with SessionLocal() as db:
        task = await db.get(DailyContentTask, illegal_task.task.id)
        assert task is not None
        task.status = "failed"
        await db.commit()
    async with SessionLocal() as db:
        with pytest.raises(DailyTaskServiceError):
            await record_claimed_daily_task_success(
                db,
                agent_id=resources["agent_id"],
                task_id=illegal_task.task.id,
                results_by_target_id={illegal_target.id: _structured_result(resources)},
                expected_task_retry_count=illegal_task.task.retry_count,
                expected_target_retry_counts={illegal_target.id: illegal_target.retry_count},
                completed_steps=["persist"],
            )

    second_identity_id = await _create_second_identity(
        client,
        resources,
        suffix="invalid-other-target",
    )
    mixed = await _create_claimed_task(
        client,
        resources,
        key="invalid-other-target",
        identity_version_ids=[resources["identity_version_id"], second_identity_id],
    )
    mixed_targets = [target for target in mixed.targets if target.status == "running"]
    async with SessionLocal() as db:
        target = await db.get(DailyContentTaskTarget, mixed_targets[1].id)
        assert target is not None
        target.status = "failed"
        await db.commit()
    async with SessionLocal() as db:
        with pytest.raises(DailyTaskServiceError):
            await record_claimed_daily_task_success(
                db,
                agent_id=resources["agent_id"],
                task_id=mixed.task.id,
                results_by_target_id={mixed_targets[0].id: _structured_result(resources)},
                expected_task_retry_count=mixed.task.retry_count,
                expected_target_retry_counts={mixed_targets[0].id: mixed_targets[0].retry_count},
                completed_steps=["persist"],
            )
    assert await _generation_row_counts(resources["agent_id"]) == (0, 0)


async def test_historical_succeeded_target_package_is_preserved_on_retry_completion(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000087",
        suffix="history-success",
    )
    second_identity_id = await _create_second_identity(
        client,
        resources,
        suffix="history-success",
    )
    claimed = await _create_claimed_task(
        client,
        resources,
        key="history-success",
        identity_version_ids=[resources["identity_version_id"], second_identity_id],
    )
    historical_target, current_target = [
        target for target in claimed.targets if target.status == "running"
    ]
    historical_result = _structured_result(
        resources,
        title="Previously completed package",
        citations=[],
    )
    async with SessionLocal() as db:
        package = MarketingContentPackage(
            agent_id=resources["agent_id"],
            task_id=claimed.task.id,
            matrix_identity_version_id=historical_target.matrix_identity_version_id,
            playbook_version_id=claimed.task.playbook_version_id,
            parent_package_id=None,
            script_id=None,
            version=1,
            generation_type="original",
            rewrite_type=None,
            status=historical_result.status.value,
            content_json=deepcopy(historical_result.platform_neutral_ir),
            generation_params_json=deepcopy(claimed.task.generation_params_json),
            compliance_json={
                "publishable": True,
                "status": "ready_for_review",
                "blocked_claims": [],
                "actual_citations": [],
            },
            similarity_json={},
        )
        db.add(package)
        historical = await db.get(DailyContentTaskTarget, historical_target.id)
        assert historical is not None
        historical.status = "succeeded"
        historical.current_step = "persist"
        await db.commit()
        await db.refresh(package)
        historical_package_id = package.id
        historical_bytes = json.dumps(
            {
                "status": package.status,
                "content_json": package.content_json,
                "generation_params_json": package.generation_params_json,
                "compliance_json": package.compliance_json,
                "similarity_json": package.similarity_json,
                "version": package.version,
                "generation_type": package.generation_type,
            },
            sort_keys=True,
        )

    async with SessionLocal() as db:
        completed = await record_claimed_daily_task_success(
            db,
            agent_id=resources["agent_id"],
            task_id=claimed.task.id,
            results_by_target_id={
                current_target.id: _rotated_result(
                    resources,
                    task=claimed.task,
                    target=current_target,
                )
            },
            expected_task_retry_count=claimed.task.retry_count,
            expected_target_retry_counts={current_target.id: current_target.retry_count},
            completed_steps=["persist"],
        )
    assert completed.task.status == "succeeded"
    assert [target.status for target in completed.targets] == ["succeeded", "succeeded"]
    fake_execution_count = {historical_target.id: 0, current_target.id: 1}
    fake_charge_count = {historical_target.id: 0, current_target.id: 1}
    assert fake_execution_count[historical_target.id] == 0
    assert fake_charge_count[historical_target.id] == 0

    async with SessionLocal() as db:
        historical_after = await db.get(MarketingContentPackage, historical_package_id)
        assert historical_after is not None
        historical_after_bytes = json.dumps(
            {
                "status": historical_after.status,
                "content_json": historical_after.content_json,
                "generation_params_json": historical_after.generation_params_json,
                "compliance_json": historical_after.compliance_json,
                "similarity_json": historical_after.similarity_json,
                "version": historical_after.version,
                "generation_type": historical_after.generation_type,
            },
            sort_keys=True,
        )
        assert historical_after_bytes == historical_bytes
    assert await _generation_row_counts(resources["agent_id"]) == (2, 1)
    assert await _rotation_row_count(resources["agent_id"]) == 1


async def test_running_target_with_existing_package_fails_closed(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000088",
        suffix="existing-package",
    )
    claimed = await _create_claimed_task(client, resources, key="existing-package")
    target = next(target for target in claimed.targets if target.status == "running")
    result = _structured_result(resources, citations=[])
    async with SessionLocal() as db:
        db.add(
            MarketingContentPackage(
                agent_id=resources["agent_id"],
                task_id=claimed.task.id,
                matrix_identity_version_id=target.matrix_identity_version_id,
                playbook_version_id=claimed.task.playbook_version_id,
                parent_package_id=None,
                script_id=None,
                version=1,
                generation_type="original",
                rewrite_type=None,
                status=result.status.value,
                content_json=result.platform_neutral_ir,
                generation_params_json=claimed.task.generation_params_json,
                compliance_json={
                    "publishable": True,
                    "status": "ready_for_review",
                    "blocked_claims": [],
                    "actual_citations": [],
                },
                similarity_json={},
            )
        )
        await db.commit()

    before = await client.get(
        f"/api/v1/content-marketing/tasks/{claimed.task.id}",
        headers=resources["headers"],
    )
    async with SessionLocal() as db:
        with pytest.raises(DailyTaskServiceError):
            await record_claimed_daily_task_success(
                db,
                agent_id=resources["agent_id"],
                task_id=claimed.task.id,
                results_by_target_id={target.id: result},
                expected_task_retry_count=claimed.task.retry_count,
                expected_target_retry_counts={target.id: target.retry_count},
                completed_steps=["persist"],
            )
    after = await client.get(
        f"/api/v1/content-marketing/tasks/{claimed.task.id}",
        headers=resources["headers"],
    )
    assert after.json() == before.json()
    assert await _generation_row_counts(resources["agent_id"]) == (1, 0)


async def test_invalid_actual_citations_leave_task_targets_and_packages_unchanged(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000089",
        suffix="citation-guard",
    )
    second_source = await _create_additional_knowledge_source(
        client,
        resources,
        key="same-base",
        knowledge_base_id=resources["knowledge_base_id"],
    )
    resources["knowledge_revision"] = second_source["knowledge_revision"]
    cross_base_source = await _create_additional_knowledge_source(
        client,
        resources,
        key="cross-base",
    )
    other = await _create_agent_resources(
        client,
        phone="13800000090",
        suffix="citation-other",
    )
    claimed = await _create_claimed_task(client, resources, key="citation-guard")
    target = next(target for target in claimed.targets if target.status == "running")
    attempts = {target.id: target.retry_count}
    invalid_citation_sets = [
        [_actual_citation(resources, generation_id=["not-a-string"])],
        [_actual_citation(resources, source_label="x" * 501)],
        [
            _actual_citation(resources, generation_id="generation-a"),
            _actual_citation(
                resources,
                generation_id="generation-b",
                document_id=second_source["document_id"],
                chunk_id=second_source["chunk_id"],
                source_label=second_source["source_label"],
            ),
        ],
        [
            _actual_citation(
                resources,
                knowledge_base_revision=resources["knowledge_revision"] + 1,
            )
        ],
        [
            _actual_citation(
                resources,
                document_id=other["knowledge_document_id"],
                chunk_id=other["knowledge_chunk_id"],
                source_label=other["knowledge_source_label"],
            )
        ],
        [
            _actual_citation(
                resources,
                document_id=cross_base_source["document_id"],
                chunk_id=cross_base_source["chunk_id"],
                source_label=cross_base_source["source_label"],
            )
        ],
        [
            _actual_citation(
                resources,
                document_id=resources["knowledge_document_id"],
                chunk_id=second_source["chunk_id"],
                source_label=second_source["source_label"],
            )
        ],
    ]
    before = await client.get(
        f"/api/v1/content-marketing/tasks/{claimed.task.id}",
        headers=resources["headers"],
    )
    for index, citations in enumerate(invalid_citation_sets):
        invalid_result = _attach_trusted_rotation(
            _structured_result(
                resources,
                title=f"Invalid citation result {index}",
                citations=citations,
            ),
            resources=resources,
            task=claimed.task,
            target=target,
        )
        async with SessionLocal() as db:
            with pytest.raises(DailyTaskServiceError) as rejected:
                await record_claimed_daily_task_success(
                    db,
                    agent_id=resources["agent_id"],
                    task_id=claimed.task.id,
                    results_by_target_id={target.id: invalid_result},
                    expected_task_retry_count=claimed.task.retry_count,
                    expected_target_retry_counts=attempts,
                    completed_steps=["persist"],
                )
        assert rejected.value.code.value == "CONTENT_INVALID_CITATION"
        after = await client.get(
            f"/api/v1/content-marketing/tasks/{claimed.task.id}",
            headers=resources["headers"],
        )
        assert after.json() == before.json()
        assert await _generation_row_counts(resources["agent_id"]) == (0, 0)


async def test_historical_snapshot_citation_survives_current_base_revision_change(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000091",
        suffix="snapshot-history",
    )
    claimed = await _create_claimed_task(client, resources, key="snapshot-history")
    target = next(target for target in claimed.targets if target.status == "running")
    async with SessionLocal() as db:
        knowledge_base = await db.get(KnowledgeBase, resources["knowledge_base_id"])
        assert knowledge_base is not None
        knowledge_base.revision += 1
        await db.commit()

    async with SessionLocal() as db:
        completed = await record_claimed_daily_task_success(
            db,
            agent_id=resources["agent_id"],
            task_id=claimed.task.id,
            results_by_target_id={
                target.id: _rotated_result(
                    resources,
                    task=claimed.task,
                    target=target,
                )
            },
            expected_task_retry_count=claimed.task.retry_count,
            expected_target_retry_counts={target.id: target.retry_count},
            completed_steps=["persist"],
        )
    assert completed.task.status == "succeeded"
    assert await _generation_row_counts(resources["agent_id"]) == (1, 1)
    assert await _rotation_row_count(resources["agent_id"]) == 1


async def test_package_read_empty_auth_scope_and_task_citations_are_honest(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000092",
        suffix="package-empty",
    )
    other = await register_user(client, "13800000093", nickname="Package Empty Other")
    task = await _create_task_only(client, resources, key="package-empty")

    task_response = await client.get(
        f"/api/v1/content-marketing/tasks/{task['id']}",
        headers=resources["headers"],
    )
    assert task_response.status_code == 200
    assert task_response.json()["citation_state"] == "not_loaded"
    assert task_response.json()["citations"] is None
    assert task_response.json()["actual_citation_count"] is None

    empty = await client.get(
        f"/api/v1/content-marketing/tasks/{task['id']}/packages?page=2&page_size=5",
        headers=resources["headers"],
    )
    assert empty.status_code == 200, empty.text
    assert empty.json() == {"items": [], "total": 0, "page": 2, "page_size": 5}

    unauthenticated = await client.get(f"/api/v1/content-marketing/tasks/{task['id']}/packages")
    assert unauthenticated.status_code == 401
    cross_agent = await client.get(
        f"/api/v1/content-marketing/tasks/{task['id']}/packages",
        headers={"Authorization": f"Bearer {other['access_token']}"},
    )
    assert cross_agent.status_code == 404
    missing_task = await client.get(
        "/api/v1/content-marketing/tasks/999999/packages",
        headers=resources["headers"],
    )
    assert missing_task.status_code == 404
    missing_package = await client.get(
        f"/api/v1/content-marketing/tasks/{task['id']}/packages/999999",
        headers=resources["headers"],
    )
    assert missing_package.status_code == 404
    invalid_page = await client.get(
        f"/api/v1/content-marketing/tasks/{task['id']}/packages?page=0",
        headers=resources["headers"],
    )
    assert invalid_page.status_code == 422
    invalid_page_size = await client.get(
        f"/api/v1/content-marketing/tasks/{task['id']}/packages?page_size=101",
        headers=resources["headers"],
    )
    assert invalid_page_size.status_code == 422
    assert await _generation_row_counts(resources["agent_id"]) == (0, 0)


async def test_package_read_stable_pages_identity_whitelist_and_scoped_citations(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000094",
        suffix="package-read",
    )
    other = await register_user(client, "13800000095", nickname="Package Read Other")
    second_identity_id = await _create_second_identity(
        client,
        resources,
        suffix="package-read",
    )
    claimed = await _create_claimed_task(
        client,
        resources,
        key="package-read",
        identity_version_ids=[resources["identity_version_id"], second_identity_id],
    )
    first_target, second_target = [
        target for target in claimed.targets if target.status == "running"
    ]
    ready_result = _rotated_result(
        resources,
        task=claimed.task,
        target=first_target,
        title="First account package",
        generation_id="fake-generation-1",
    )
    blocked_result = _rotated_result(
        resources,
        task=claimed.task,
        target=second_target,
        title="Second account blocked package",
        generation_id="second-generation",
        claims=[
            {
                "claim_key": "blocked-1",
                "claim_text": "Unsupported business outcome.",
                "risk_level": "high",
            }
        ],
    )
    async with SessionLocal() as db:
        await record_claimed_daily_task_success(
            db,
            agent_id=resources["agent_id"],
            task_id=claimed.task.id,
            results_by_target_id={
                first_target.id: ready_result,
                second_target.id: blocked_result,
            },
            expected_task_retry_count=claimed.task.retry_count,
            expected_target_retry_counts={
                first_target.id: first_target.retry_count,
                second_target.id: second_target.retry_count,
            },
            completed_steps=["persist"],
        )

    async with SessionLocal() as db:
        originals = list(
            (
                await db.scalars(
                    select(MarketingContentPackage)
                    .where(MarketingContentPackage.task_id == claimed.task.id)
                    .order_by(MarketingContentPackage.matrix_identity_version_id.asc())
                )
            ).all()
        )
        original_by_identity = {
            package.matrix_identity_version_id: package for package in originals
        }
        first_original = original_by_identity[first_target.matrix_identity_version_id]
        second_original = original_by_identity[second_target.matrix_identity_version_id]
        child = _package_row(
            resources=resources,
            task_id=claimed.task.id,
            identity_version_id=first_target.matrix_identity_version_id,
            version=2,
            parent_package_id=first_original.id,
        )
        db.add(child)
        sensitive_snapshot = {
            "social_account_id": resources["account_id"],
            "platform": "wechat",
            "platform_uid": "must-not-leak",
            "platform_nickname": "Historical Safe Nickname",
            "platform_avatar": "https://example.invalid/avatar.png",
            "status": "active",
            "access_token": "must-not-leak",
            "refresh_token": "must-not-leak",
        }
        await db.execute(
            text(
                "UPDATE matrix_identity_versions "
                "SET account_snapshot_json = :snapshot WHERE id = :version_id"
            ),
            {
                "snapshot": json.dumps(sensitive_snapshot),
                "version_id": first_target.matrix_identity_version_id,
            },
        )
        await db.commit()
        await db.refresh(child)
        child_id = child.id
        task_before = await db.get(DailyContentTask, claimed.task.id)
        identity_before = await db.get(
            MatrixIdentityVersion,
            first_target.matrix_identity_version_id,
        )
        assert task_before is not None
        assert identity_before is not None
        task_updated_at_before = task_before.updated_at
        snapshot_before = deepcopy(identity_before.account_snapshot_json)
        counts_before = await _generation_row_counts(resources["agent_id"])

    pages = []
    for page_number in (1, 2, 3):
        response = await client.get(
            f"/api/v1/content-marketing/tasks/{claimed.task.id}/packages"
            f"?page={page_number}&page_size=1",
            headers=resources["headers"],
        )
        assert response.status_code == 200, response.text
        assert response.json()["total"] == 3
        pages.append(response.json()["items"][0])
    assert [item["target_ordinal"] for item in pages] == [0, 0, 1]
    assert [item["version"] for item in pages] == [1, 2, 1]
    assert pages[1]["id"] == child_id
    assert pages[1]["parent_package_id"] == pages[0]["id"]
    assert "citations" not in pages[0]
    assert "actual_citation_count" not in pages[0]
    assert "content_json" not in pages[0]
    assert pages[0]["generated_dimensions_state"] == "not_loaded"
    assert pages[0]["content_angle"] is None
    assert pages[0]["opening_hook"] is None
    assert pages[0]["tone"] is None
    assert pages[0]["cta"] is None
    assert pages[0]["identity"]["profile"]["tone"] == PROFILE["tone"]
    assert pages[0]["identity"]["account"] == {
        "platform_nickname": "Historical Safe Nickname",
        "platform_avatar": "https://example.invalid/avatar.png",
        "status": "active",
    }
    assert "must-not-leak" not in json.dumps(pages, ensure_ascii=False)
    assert "access_token" not in json.dumps(pages, ensure_ascii=False)

    first_detail = await client.get(
        f"/api/v1/content-marketing/tasks/{claimed.task.id}/packages/{first_original.id}",
        headers=resources["headers"],
    )
    assert first_detail.status_code == 200, first_detail.text
    first_body = first_detail.json()
    assert first_body["citation_state"] == "loaded"
    assert first_body["actual_citation_count"] == 1
    assert first_body["content_json"] == ready_result.platform_neutral_ir
    assert first_body["similarity_json"] == {}
    assert len(first_body["citations"]) == 1
    citation = first_body["citations"][0]
    assert citation["generation_id"] == "fake-generation-1"
    assert citation["knowledge_base_revision"] == resources["knowledge_revision"]
    assert citation["knowledge_document_id"] == resources["knowledge_document_id"]
    assert citation["knowledge_chunk_id"] == resources["knowledge_chunk_id"]
    assert citation["source_label"] == resources["knowledge_source_label"]
    assert citation["matched_fragment_count"] == 2
    assert citation["used_fragment_count"] == 1
    assert "knowledge_revision" not in citation
    assert "document_id" not in citation
    assert "chunk_id" not in citation
    assert "source" not in citation

    blocked_detail = await client.get(
        f"/api/v1/content-marketing/tasks/{claimed.task.id}/packages/{second_original.id}",
        headers=resources["headers"],
    )
    assert blocked_detail.status_code == 200
    assert blocked_detail.json()["status"] == "compliance_blocked"
    assert blocked_detail.json()["compliance_json"]["status"] == "compliance_blocked"
    assert blocked_detail.json()["citations"][0]["generation_id"] == "second-generation"
    assert blocked_detail.json()["citations"][0]["id"] != citation["id"]

    child_detail = await client.get(
        f"/api/v1/content-marketing/tasks/{claimed.task.id}/packages/{child_id}",
        headers=resources["headers"],
    )
    assert child_detail.status_code == 200
    assert child_detail.json()["citation_state"] == "loaded"
    assert child_detail.json()["citations"] == []
    assert child_detail.json()["actual_citation_count"] == 0

    cross_agent = await client.get(
        f"/api/v1/content-marketing/tasks/{claimed.task.id}/packages/{first_original.id}",
        headers={"Authorization": f"Bearer {other['access_token']}"},
    )
    assert cross_agent.status_code == 404
    other_task = await _create_task_only(client, resources, key="package-cross-task")
    cross_task = await client.get(
        f"/api/v1/content-marketing/tasks/{other_task['id']}/packages/{first_original.id}",
        headers=resources["headers"],
    )
    assert cross_task.status_code == 404

    task_after_generation = await client.get(
        f"/api/v1/content-marketing/tasks/{claimed.task.id}",
        headers=resources["headers"],
    )
    assert task_after_generation.json()["citation_state"] == "not_loaded"
    assert task_after_generation.json()["citations"] is None
    assert task_after_generation.json()["actual_citation_count"] is None

    async with SessionLocal() as db:
        task_after = await db.get(DailyContentTask, claimed.task.id)
        identity_after = await db.get(
            MatrixIdentityVersion,
            first_target.matrix_identity_version_id,
        )
        assert task_after is not None
        assert identity_after is not None
        assert task_after.updated_at == task_updated_at_before
        assert identity_after.account_snapshot_json == snapshot_before
    assert await _generation_row_counts(resources["agent_id"]) == counts_before


async def test_partial_task_package_read_returns_only_real_rows(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000096",
        suffix="package-partial",
    )
    second_identity_id = await _create_second_identity(
        client,
        resources,
        suffix="package-partial",
    )
    claimed = await _create_claimed_task(
        client,
        resources,
        key="package-partial",
        identity_version_ids=[resources["identity_version_id"], second_identity_id],
    )
    first_target, package_less_target = [
        target for target in claimed.targets if target.status == "running"
    ]
    async with SessionLocal() as db:
        db.add(
            _package_row(
                resources=resources,
                task_id=claimed.task.id,
                identity_version_id=first_target.matrix_identity_version_id,
                version=1,
                status="evidence_required",
            )
        )
        task = await db.get(DailyContentTask, claimed.task.id)
        persisted_target = await db.get(DailyContentTaskTarget, first_target.id)
        missing_target = await db.get(DailyContentTaskTarget, package_less_target.id)
        assert task is not None
        assert persisted_target is not None
        assert missing_target is not None
        task.status = "partial"
        persisted_target.status = "succeeded"
        missing_target.status = "succeeded"
        await db.commit()

    response = await client.get(
        f"/api/v1/content-marketing/tasks/{claimed.task.id}/packages",
        headers=resources["headers"],
    )
    assert response.status_code == 200, response.text
    assert response.json()["total"] == 1
    assert len(response.json()["items"]) == 1
    assert response.json()["items"][0]["target_id"] == first_target.id
    assert response.json()["items"][0]["status"] == "evidence_required"
    assert response.json()["items"][0]["matrix_identity_version_id"] != (
        package_less_target.matrix_identity_version_id
    )


async def test_corrupt_package_parent_relationships_fail_closed(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000097",
        suffix="package-tree",
    )
    cross_child_task = await _create_task_only(client, resources, key="tree-cross-child")
    cross_parent_task = await _create_task_only(client, resources, key="tree-cross-parent")
    self_task = await _create_task_only(client, resources, key="tree-self")
    reverse_task = await _create_task_only(client, resources, key="tree-reverse")
    second_identity_id = await _create_second_identity(
        client,
        resources,
        suffix="package-tree",
    )
    cross_identity_payload = _task_payload(resources)
    cross_identity_payload["matrix_identity_version_ids"] = [
        resources["identity_version_id"],
        second_identity_id,
    ]
    cross_identity_response = await client.post(
        "/api/v1/content-marketing/tasks",
        json=cross_identity_payload,
        headers={**resources["headers"], "Idempotency-Key": "tree-cross-identity"},
    )
    assert cross_identity_response.status_code == 201
    cross_identity_task = cross_identity_response.json()

    async with SessionLocal() as db:
        cross_parent = _package_row(
            resources=resources,
            task_id=cross_parent_task["id"],
            identity_version_id=resources["identity_version_id"],
            version=1,
        )
        db.add(cross_parent)
        await db.flush()
        cross_child = _package_row(
            resources=resources,
            task_id=cross_child_task["id"],
            identity_version_id=resources["identity_version_id"],
            version=2,
            parent_package_id=cross_parent.id,
        )
        self_parent = _package_row(
            resources=resources,
            task_id=self_task["id"],
            identity_version_id=resources["identity_version_id"],
            version=1,
        )
        reverse_parent = _package_row(
            resources=resources,
            task_id=reverse_task["id"],
            identity_version_id=resources["identity_version_id"],
            version=2,
        )
        db.add_all([cross_child, self_parent, reverse_parent])
        await db.flush()
        self_parent.parent_package_id = self_parent.id
        reverse_child = _package_row(
            resources=resources,
            task_id=reverse_task["id"],
            identity_version_id=resources["identity_version_id"],
            version=1,
            parent_package_id=reverse_parent.id,
        )
        cross_identity_parent = _package_row(
            resources=resources,
            task_id=cross_identity_task["id"],
            identity_version_id=resources["identity_version_id"],
            version=1,
        )
        db.add_all([reverse_child, cross_identity_parent])
        await db.flush()
        cross_identity_child = _package_row(
            resources=resources,
            task_id=cross_identity_task["id"],
            identity_version_id=second_identity_id,
            version=2,
            parent_package_id=cross_identity_parent.id,
        )
        db.add(cross_identity_child)
        await db.commit()
        corrupt_package_ids = {
            cross_child_task["id"]: cross_child.id,
            self_task["id"]: self_parent.id,
            reverse_task["id"]: reverse_child.id,
            cross_identity_task["id"]: cross_identity_child.id,
        }

    for task_id, package_id in corrupt_package_ids.items():
        list_response = await client.get(
            f"/api/v1/content-marketing/tasks/{task_id}/packages",
            headers=resources["headers"],
        )
        assert list_response.status_code == 409
        assert list_response.json()["detail"]["code"] == "CONTENT_TASK_INVALID_TRANSITION"
        detail_response = await client.get(
            f"/api/v1/content-marketing/tasks/{task_id}/packages/{package_id}",
            headers=resources["headers"],
        )
        assert detail_response.status_code == 409
        assert detail_response.json()["detail"]["code"] == "CONTENT_TASK_INVALID_TRANSITION"


@pytest.mark.parametrize(
    ("task_status", "phone", "suffix"),
    [
        ("succeeded", "13800000121", "confirm-succeeded"),
        ("partial", "13800000122", "confirm-partial"),
    ],
)
async def test_package_confirm_is_concurrent_idempotent_and_preserves_package_facts(
    client,
    task_status,
    phone,
    suffix,
):
    resources = await _create_agent_resources(client, phone=phone, suffix=suffix)
    claimed = await _create_claimed_task(client, resources, key=suffix)
    target = next(target for target in claimed.targets if target.status == "running")
    result = _rotated_result(resources, task=claimed.task, target=target)
    async with SessionLocal() as db:
        await record_claimed_daily_task_success(
            db,
            agent_id=resources["agent_id"],
            task_id=claimed.task.id,
            results_by_target_id={target.id: result},
            expected_task_retry_count=claimed.task.retry_count,
            expected_target_retry_counts={target.id: target.retry_count},
            completed_steps=["persist"],
        )
    async with SessionLocal() as db:
        task = await db.get(DailyContentTask, claimed.task.id)
        package = await db.scalar(
            select(MarketingContentPackage).where(
                MarketingContentPackage.task_id == claimed.task.id,
                MarketingContentPackage.agent_id == resources["agent_id"],
            )
        )
        assert task is not None
        assert package is not None
        task.status = task_status
        await db.commit()
        await db.refresh(task)
        package_id = package.id
        task_updated_at = task.updated_at

    endpoint = f"/api/v1/content-marketing/tasks/{claimed.task.id}/packages/{package_id}/confirm"
    before = await client.get(
        f"/api/v1/content-marketing/tasks/{claimed.task.id}/packages/{package_id}",
        headers=resources["headers"],
    )
    assert before.status_code == 200
    assert before.json()["status"] == "ready_for_review"
    assert before.json()["confirmed_at"] is None
    before_counts = await _all_table_row_counts()
    async with SessionLocal() as db:
        rotation = await db.scalar(
            select(ContentRotationRecord).where(
                ContentRotationRecord.package_id == package_id,
                ContentRotationRecord.agent_id == resources["agent_id"],
            )
        )
        assert rotation is not None
        rotation_before = tuple(
            getattr(rotation, column.name) for column in ContentRotationRecord.__table__.columns
        )

    concurrent = await asyncio.gather(
        client.post(endpoint, json={}, headers=resources["headers"]),
        client.post(endpoint, json={}, headers=resources["headers"]),
    )
    replay = await client.post(endpoint, json={}, headers=resources["headers"])
    responses = [*concurrent, replay]
    assert [response.status_code for response in responses] == [200, 200, 200]
    assert responses[0].json() == responses[1].json() == replay.json()
    confirmed = replay.json()
    assert confirmed["status"] == "confirmed"
    assert confirmed["confirmed_at"] is not None
    for field in (
        "content_json",
        "generation_params_json",
        "compliance_json",
        "similarity_json",
        "citations",
        "actual_citation_count",
    ):
        assert confirmed[field] == before.json()[field]
    assert await _all_table_row_counts() == before_counts

    async with SessionLocal() as db:
        task_after = await db.get(DailyContentTask, claimed.task.id)
        package_after = await db.get(MarketingContentPackage, package_id)
        rotation_after = await db.scalar(
            select(ContentRotationRecord).where(
                ContentRotationRecord.package_id == package_id,
                ContentRotationRecord.agent_id == resources["agent_id"],
            )
        )
        assert task_after is not None
        assert package_after is not None
        assert rotation_after is not None
        assert task_after.status == task_status
        assert task_after.updated_at == task_updated_at
        assert package_after.confirmed_at.isoformat() == confirmed["confirmed_at"]
        assert (
            tuple(
                getattr(rotation_after, column.name)
                for column in ContentRotationRecord.__table__.columns
            )
            == rotation_before
        )


async def test_package_confirm_requires_empty_body_and_hides_foreign_packages(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000123",
        suffix="confirm-scope",
    )
    other = await register_user(client, "13800000124", nickname="Confirm Other")
    task, package_id = await _create_revision_preflight_parent(
        client,
        resources,
        key="confirm-scope",
        package_status="ready_for_review",
        confirmed=False,
    )
    other_task = await _create_task_only(client, resources, key="confirm-other-task")
    endpoint = f"/api/v1/content-marketing/tasks/{task['id']}/packages/{package_id}/confirm"
    before = await client.get(endpoint.removesuffix("/confirm"), headers=resources["headers"])
    before_counts = await _all_table_row_counts()

    missing_body = await client.post(endpoint, headers=resources["headers"])
    client_owned = await client.post(
        endpoint,
        json={
            "agent_id": resources["agent_id"],
            "status": "confirmed",
            "confirmed_at": datetime.now(timezone.utc).isoformat(),
        },
        headers=resources["headers"],
    )
    unauthenticated = await client.post(endpoint, json={})
    cross_agent = await client.post(
        endpoint,
        json={},
        headers={"Authorization": f"Bearer {other['access_token']}"},
    )
    cross_task = await client.post(
        f"/api/v1/content-marketing/tasks/{other_task['id']}/packages/{package_id}/confirm",
        json={},
        headers=resources["headers"],
    )
    missing_package = await client.post(
        f"/api/v1/content-marketing/tasks/{task['id']}/packages/999999/confirm",
        json={},
        headers=resources["headers"],
    )
    assert missing_body.status_code == 422
    assert client_owned.status_code == 422
    assert unauthenticated.status_code == 401
    assert cross_agent.status_code == 404
    assert cross_task.status_code == 404
    assert missing_package.status_code == 404
    after = await client.get(endpoint.removesuffix("/confirm"), headers=resources["headers"])
    assert after.json() == before.json()
    assert await _all_table_row_counts() == before_counts


async def test_package_confirm_rejects_invalid_state_and_compliance_without_changes(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000125",
        suffix="confirm-invalid",
    )
    cases: list[tuple[int, int]] = []
    for status_value in ("draft", "evidence_required", "compliance_blocked"):
        task, package_id = await _create_revision_preflight_parent(
            client,
            resources,
            key=f"confirm-{status_value}",
            package_status=status_value,
            confirmed=False,
        )
        cases.append((task["id"], package_id))
    ready_with_time_task, ready_with_time_id = await _create_revision_preflight_parent(
        client,
        resources,
        key="confirm-ready-with-time",
        package_status="ready_for_review",
        confirmed=True,
    )
    cases.append((ready_with_time_task["id"], ready_with_time_id))
    (
        confirmed_without_time_task,
        confirmed_without_time_id,
    ) = await _create_revision_preflight_parent(
        client,
        resources,
        key="confirm-confirmed-without-time",
        package_status="confirmed",
        confirmed=False,
    )
    cases.append((confirmed_without_time_task["id"], confirmed_without_time_id))
    invalid_compliance_task, invalid_compliance_id = await _create_revision_preflight_parent(
        client,
        resources,
        key="confirm-invalid-compliance",
        package_status="ready_for_review",
        confirmed=False,
    )
    cases.append((invalid_compliance_task["id"], invalid_compliance_id))
    invalid_task, invalid_task_package_id = await _create_revision_preflight_parent(
        client,
        resources,
        key="confirm-invalid-task",
        package_status="ready_for_review",
        confirmed=False,
    )
    cases.append((invalid_task["id"], invalid_task_package_id))
    invalid_target, invalid_target_package_id = await _create_revision_preflight_parent(
        client,
        resources,
        key="confirm-invalid-target",
        package_status="ready_for_review",
        confirmed=False,
    )
    cases.append((invalid_target["id"], invalid_target_package_id))

    async with SessionLocal() as db:
        compliance_package = await db.get(MarketingContentPackage, invalid_compliance_id)
        invalid_task_row = await db.get(DailyContentTask, invalid_task["id"])
        invalid_target_row = await db.scalar(
            select(DailyContentTaskTarget).where(
                DailyContentTaskTarget.task_id == invalid_target["id"],
                DailyContentTaskTarget.agent_id == resources["agent_id"],
            )
        )
        assert compliance_package is not None
        assert invalid_task_row is not None
        assert invalid_target_row is not None
        compliance_package.compliance_json = {
            **compliance_package.compliance_json,
            "publishable": False,
            "status": "compliance_blocked",
        }
        invalid_task_row.status = "draft"
        invalid_target_row.status = "failed"
        await db.commit()

    package_ids = [package_id for _, package_id in cases]
    async with SessionLocal() as db:
        packages_before = list(
            (
                await db.scalars(
                    select(MarketingContentPackage)
                    .where(MarketingContentPackage.id.in_(package_ids))
                    .order_by(MarketingContentPackage.id.asc())
                )
            ).all()
        )
        frozen_before = {
            package.id: (
                package.status,
                package.confirmed_at,
                deepcopy(package.content_json),
                deepcopy(package.compliance_json),
            )
            for package in packages_before
        }
    before_counts = await _all_table_row_counts()

    for task_id, package_id in cases:
        response = await client.post(
            f"/api/v1/content-marketing/tasks/{task_id}/packages/{package_id}/confirm",
            json={},
            headers=resources["headers"],
        )
        assert response.status_code == 409
        assert response.json()["detail"]["code"] == "CONTENT_PACKAGE_INVALID_TRANSITION"

    async with SessionLocal() as db:
        packages_after = list(
            (
                await db.scalars(
                    select(MarketingContentPackage)
                    .where(MarketingContentPackage.id.in_(package_ids))
                    .order_by(MarketingContentPackage.id.asc())
                )
            ).all()
        )
        assert {
            package.id: (
                package.status,
                package.confirmed_at,
                package.content_json,
                package.compliance_json,
            )
            for package in packages_after
        } == frozen_before
    assert await _all_table_row_counts() == before_counts


async def test_package_confirm_fails_closed_on_corrupt_parent_tree(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000126",
        suffix="confirm-tree",
    )
    task, package_id = await _create_revision_preflight_parent(
        client,
        resources,
        key="confirm-tree-child",
        package_status="ready_for_review",
        confirmed=False,
    )
    _, foreign_parent_id = await _create_revision_preflight_parent(
        client,
        resources,
        key="confirm-tree-parent",
        package_status="ready_for_review",
        confirmed=False,
    )
    async with SessionLocal() as db:
        package = await db.get(MarketingContentPackage, package_id)
        assert package is not None
        package.parent_package_id = foreign_parent_id
        await db.commit()
    before_counts = await _all_table_row_counts()

    response = await client.post(
        f"/api/v1/content-marketing/tasks/{task['id']}/packages/{package_id}/confirm",
        json={},
        headers=resources["headers"],
    )
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "CONTENT_TASK_INVALID_TRANSITION"
    async with SessionLocal() as db:
        package_after = await db.get(MarketingContentPackage, package_id)
        assert package_after is not None
        assert package_after.status == "ready_for_review"
        assert package_after.confirmed_at is None
        assert package_after.parent_package_id == foreign_parent_id
    assert await _all_table_row_counts() == before_counts


async def test_revision_preflight_is_repeatable_and_has_zero_database_side_effects(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000101",
        suffix="revision-preflight",
    )
    task, package_id = await _create_revision_preflight_parent(
        client,
        resources,
        key="revision-preflight",
    )
    payload = {
        "revision_type": "stronger_hook",
        "instruction": "  Lead with the verified fact.  ",
    }
    before_counts = await _all_table_row_counts()
    async with SessionLocal() as db:
        package_before = await db.get(MarketingContentPackage, package_id)
        task_before = await db.get(DailyContentTask, task["id"])
        assert package_before is not None
        assert task_before is not None
        frozen_before = (
            deepcopy(package_before.content_json),
            deepcopy(package_before.generation_params_json),
            deepcopy(package_before.compliance_json),
            deepcopy(package_before.similarity_json),
            package_before.status,
            package_before.confirmed_at,
            task_before.updated_at,
        )

    responses = [
        await client.post(
            f"/api/v1/content-marketing/tasks/{task['id']}/packages/{package_id}"
            "/revision-preflight",
            json=payload,
            headers=resources["headers"],
        )
        for _ in range(2)
    ]
    assert [response.status_code for response in responses] == [200, 200]
    expected = {
        "validation_state": "preflight_passed",
        "persisted": False,
        "queued": False,
        "generated": False,
        "child_package_id": None,
        "parent_package_id": package_id,
        "task_id": task["id"],
        "matrix_identity_version_id": resources["identity_version_id"],
        "playbook_version_id": resources["playbook_version_id"],
        "revision_type": "stronger_hook",
        "instruction": "Lead with the verified fact.",
        "generation_type": "rewrite",
        "proposed_status": "draft",
    }
    assert responses[0].json() == expected
    assert responses[1].json() == expected
    assert await _all_table_row_counts() == before_counts

    async with SessionLocal() as db:
        package_after = await db.get(MarketingContentPackage, package_id)
        task_after = await db.get(DailyContentTask, task["id"])
        assert package_after is not None
        assert task_after is not None
        assert (
            package_after.content_json,
            package_after.generation_params_json,
            package_after.compliance_json,
            package_after.similarity_json,
            package_after.status,
            package_after.confirmed_at,
            task_after.updated_at,
        ) == frozen_before


async def test_revision_preflight_hides_cross_agent_and_cross_task_packages(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000102",
        suffix="revision-scope",
    )
    other = await register_user(client, "13800000103", nickname="Revision Scope Other")
    task, package_id = await _create_revision_preflight_parent(
        client,
        resources,
        key="revision-scope",
    )
    other_task = await _create_task_only(client, resources, key="revision-other-task")
    payload = {"revision_type": "refresh", "instruction": "Use a new angle."}

    unauthenticated = await client.post(
        f"/api/v1/content-marketing/tasks/{task['id']}/packages/{package_id}/revision-preflight",
        json=payload,
    )
    cross_agent = await client.post(
        f"/api/v1/content-marketing/tasks/{task['id']}/packages/{package_id}/revision-preflight",
        json=payload,
        headers={"Authorization": f"Bearer {other['access_token']}"},
    )
    cross_task = await client.post(
        f"/api/v1/content-marketing/tasks/{other_task['id']}/packages/{package_id}"
        "/revision-preflight",
        json=payload,
        headers=resources["headers"],
    )
    missing_package = await client.post(
        f"/api/v1/content-marketing/tasks/{task['id']}/packages/999999/revision-preflight",
        json=payload,
        headers=resources["headers"],
    )
    assert unauthenticated.status_code == 401
    assert cross_agent.status_code == 404
    assert cross_task.status_code == 404
    assert missing_package.status_code == 404


async def test_revision_preflight_rejects_unconfirmed_invalid_or_client_owned_input(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000104",
        suffix="revision-invalid",
    )
    task, unconfirmed_id = await _create_revision_preflight_parent(
        client,
        resources,
        key="revision-unconfirmed",
        package_status="ready_for_review",
        confirmed=False,
    )
    missing_confirmation_task, missing_confirmation_id = await _create_revision_preflight_parent(
        client,
        resources,
        key="revision-missing-confirmation",
        package_status="confirmed",
        confirmed=False,
    )
    valid_task, valid_id = await _create_revision_preflight_parent(
        client,
        resources,
        key="revision-invalid-type",
    )
    invalid_task, invalid_task_package_id = await _create_revision_preflight_parent(
        client,
        resources,
        key="revision-invalid-task-state",
    )
    async with SessionLocal() as db:
        invalid_task_row = await db.get(DailyContentTask, invalid_task["id"])
        assert invalid_task_row is not None
        invalid_task_row.status = "draft"
        await db.commit()
    payload = {"revision_type": "condense", "instruction": "Shorten it."}

    unconfirmed = await client.post(
        f"/api/v1/content-marketing/tasks/{task['id']}/packages/{unconfirmed_id}"
        "/revision-preflight",
        json=payload,
        headers=resources["headers"],
    )
    missing_confirmation = await client.post(
        f"/api/v1/content-marketing/tasks/{missing_confirmation_task['id']}"
        f"/packages/{missing_confirmation_id}"
        "/revision-preflight",
        json=payload,
        headers=resources["headers"],
    )
    invalid_type = await client.post(
        f"/api/v1/content-marketing/tasks/{valid_task['id']}/packages/{valid_id}"
        "/revision-preflight",
        json={"revision_type": "rewrite_everything", "instruction": "Replace it."},
        headers=resources["headers"],
    )
    client_owned = await client.post(
        f"/api/v1/content-marketing/tasks/{valid_task['id']}/packages/{valid_id}"
        "/revision-preflight",
        json={**payload, "agent_id": resources["agent_id"]},
        headers=resources["headers"],
    )
    invalid_task_state = await client.post(
        f"/api/v1/content-marketing/tasks/{invalid_task['id']}"
        f"/packages/{invalid_task_package_id}/revision-preflight",
        json=payload,
        headers=resources["headers"],
    )
    assert unconfirmed.status_code == 409
    assert unconfirmed.json()["detail"]["code"] == "CONTENT_PACKAGE_INVALID_TRANSITION"
    assert missing_confirmation.status_code == 409
    assert missing_confirmation.json()["detail"]["code"] == ("CONTENT_PACKAGE_INVALID_TRANSITION")
    assert invalid_type.status_code == 422
    assert client_owned.status_code == 422
    assert invalid_task_state.status_code == 409
    assert invalid_task_state.json()["detail"]["code"] == ("CONTENT_PACKAGE_INVALID_TRANSITION")


async def test_revision_preflight_fails_closed_on_corrupt_parent_tree(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000105",
        suffix="revision-tree",
    )
    task, package_id = await _create_revision_preflight_parent(
        client,
        resources,
        key="revision-tree-child",
    )
    _, foreign_parent_id = await _create_revision_preflight_parent(
        client,
        resources,
        key="revision-tree-parent",
    )
    async with SessionLocal() as db:
        package = await db.get(MarketingContentPackage, package_id)
        assert package is not None
        package.parent_package_id = foreign_parent_id
        await db.commit()

    response = await client.post(
        f"/api/v1/content-marketing/tasks/{task['id']}/packages/{package_id}/revision-preflight",
        json={"revision_type": "audience_resonance", "instruction": "Clarify the audience."},
        headers=resources["headers"],
    )
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "CONTENT_TASK_INVALID_TRANSITION"


async def test_video_handoff_intent_is_repeatable_and_has_zero_database_side_effects(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000131",
        suffix="video-handoff",
    )
    task, package_id = await _create_revision_preflight_parent(
        client,
        resources,
        key="video-handoff",
    )
    endpoint = (
        f"/api/v1/content-marketing/tasks/{task['id']}/packages/{package_id}/video-handoff-intent"
    )
    database_before = await _all_table_rows()

    responses = [await client.get(endpoint, headers=resources["headers"]) for _ in range(2)]

    assert [response.status_code for response in responses] == [200, 200]
    expected = {
        "handoff_state": "intent_ready",
        "persisted": False,
        "script_created": False,
        "video_task_created": False,
        "queued": False,
        "generated": False,
        "package_id": package_id,
        "task_id": task["id"],
        "topic_id": task["topic_id"],
        "matrix_identity_version_id": resources["identity_version_id"],
        "title": "Package version 1",
        "body_sections": ["Persisted body version 1."],
        "requires_script_plan": True,
    }
    assert responses[0].json() == expected
    assert responses[1].json() == expected
    assert await _all_table_rows() == database_before


async def test_video_handoff_intent_requires_auth_and_hides_foreign_packages(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000132",
        suffix="video-handoff-scope",
    )
    other = await register_user(client, "13800000133", nickname="Video Handoff Other")
    task, package_id = await _create_revision_preflight_parent(
        client,
        resources,
        key="video-handoff-scope",
    )
    other_task = await _create_task_only(client, resources, key="video-handoff-other-task")
    endpoint = (
        f"/api/v1/content-marketing/tasks/{task['id']}/packages/{package_id}/video-handoff-intent"
    )
    database_before = await _all_table_rows()

    unauthenticated = await client.get(endpoint)
    cross_agent = await client.get(
        endpoint,
        headers={"Authorization": f"Bearer {other['access_token']}"},
    )
    cross_task = await client.get(
        f"/api/v1/content-marketing/tasks/{other_task['id']}/packages/{package_id}"
        "/video-handoff-intent",
        headers=resources["headers"],
    )
    missing_package = await client.get(
        f"/api/v1/content-marketing/tasks/{task['id']}/packages/999999/video-handoff-intent",
        headers=resources["headers"],
    )

    assert unauthenticated.status_code == 401
    assert cross_agent.status_code == 404
    assert cross_task.status_code == 404
    assert missing_package.status_code == 404
    assert await _all_table_rows() == database_before


async def test_video_handoff_intent_rejects_unconfirmed_or_incomplete_server_facts(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000134",
        suffix="video-handoff-invalid",
    )
    unconfirmed_task, unconfirmed_id = await _create_revision_preflight_parent(
        client,
        resources,
        key="video-handoff-unconfirmed",
        package_status="ready_for_review",
        confirmed=False,
    )
    missing_time_task, missing_time_id = await _create_revision_preflight_parent(
        client,
        resources,
        key="video-handoff-missing-time",
        package_status="confirmed",
        confirmed=False,
    )
    incomplete_target_task, incomplete_target_id = await _create_revision_preflight_parent(
        client,
        resources,
        key="video-handoff-incomplete-target",
    )
    invalid_identity_task, invalid_identity_id = await _create_revision_preflight_parent(
        client,
        resources,
        key="video-handoff-invalid-identity",
    )
    foreign_identity_version_id = await _create_second_identity(
        client,
        resources,
        suffix="video-handoff-invalid-identity",
    )
    async with SessionLocal() as db:
        incomplete_target = await db.scalar(
            select(DailyContentTaskTarget).where(
                DailyContentTaskTarget.task_id == incomplete_target_task["id"],
                DailyContentTaskTarget.agent_id == resources["agent_id"],
            )
        )
        invalid_identity_package = await db.get(MarketingContentPackage, invalid_identity_id)
        assert incomplete_target is not None
        assert invalid_identity_package is not None
        incomplete_target.status = "failed"
        invalid_identity_package.matrix_identity_version_id = foreign_identity_version_id
        await db.commit()
    database_before = await _all_table_rows()

    cases = [
        (unconfirmed_task["id"], unconfirmed_id, "CONTENT_PACKAGE_INVALID_TRANSITION"),
        (missing_time_task["id"], missing_time_id, "CONTENT_PACKAGE_INVALID_TRANSITION"),
        (
            incomplete_target_task["id"],
            incomplete_target_id,
            "CONTENT_PACKAGE_INVALID_TRANSITION",
        ),
        (invalid_identity_task["id"], invalid_identity_id, "CONTENT_TASK_INVALID_TRANSITION"),
    ]
    for task_id, package_id, error_code in cases:
        response = await client.get(
            f"/api/v1/content-marketing/tasks/{task_id}/packages/{package_id}/video-handoff-intent",
            headers=resources["headers"],
        )
        assert response.status_code == 409
        assert response.json()["detail"]["code"] == error_code
    assert await _all_table_rows() == database_before


async def test_video_handoff_intent_fails_closed_on_corrupt_parent_tree(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000135",
        suffix="video-handoff-tree",
    )
    task, package_id = await _create_revision_preflight_parent(
        client,
        resources,
        key="video-handoff-tree-child",
    )
    _, foreign_parent_id = await _create_revision_preflight_parent(
        client,
        resources,
        key="video-handoff-tree-parent",
    )
    async with SessionLocal() as db:
        package = await db.get(MarketingContentPackage, package_id)
        assert package is not None
        package.parent_package_id = foreign_parent_id
        await db.commit()
    database_before = await _all_table_rows()

    response = await client.get(
        f"/api/v1/content-marketing/tasks/{task['id']}/packages/{package_id}/video-handoff-intent",
        headers=resources["headers"],
    )

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "CONTENT_TASK_INVALID_TRANSITION"
    assert await _all_table_rows() == database_before


def _revision_parent_facts(package: MarketingContentPackage) -> dict:
    return {
        "id": package.id,
        "agent_id": package.agent_id,
        "task_id": package.task_id,
        "matrix_identity_version_id": package.matrix_identity_version_id,
        "playbook_version_id": package.playbook_version_id,
        "parent_package_id": package.parent_package_id,
        "version": package.version,
        "generation_type": package.generation_type,
        "status": package.status,
    }


def _trusted_revision_candidate(resources: dict, parent_facts: dict, *, title: str = "Child"):
    intent = create_revision_intent(
        parent_package=parent_facts,
        rewrite_type=RewriteType.REFRESH,
        request={"instruction": "Refresh the confirmed package without changing its facts."},
    )
    generation_id = f"revision-generation-{parent_facts['id']}"
    return build_revision_result_candidate(
        intent=intent,
        parent_package=parent_facts,
        authenticated_agent_id=resources["agent_id"],
        content_generation_id=generation_id,
        title=title,
        body_sections=["A rewritten body grounded in the cited fact."],
        claims=[
            {
                "claim_key": "employment-promise",
                "claim_text": "Completion guarantees employment.",
                "claim_type": "employment_promise",
            }
        ],
        retrieval_fragments=[_actual_citation(resources, generation_id=generation_id)],
    )


async def _create_confirmed_revision_result_parent(client, resources: dict, *, key: str):
    claimed = await _create_claimed_task(client, resources, key=key)
    target = next(target for target in claimed.targets if target.status == "running")
    result = _rotated_result(resources, task=claimed.task, target=target)
    async with SessionLocal() as db:
        await record_claimed_daily_task_success(
            db,
            agent_id=resources["agent_id"],
            task_id=claimed.task.id,
            results_by_target_id={target.id: result},
            expected_task_retry_count=claimed.task.retry_count,
            expected_target_retry_counts={target.id: target.retry_count},
            completed_steps=["persist"],
        )
    async with SessionLocal() as db:
        package = await db.scalar(
            select(MarketingContentPackage).where(
                MarketingContentPackage.agent_id == resources["agent_id"],
                MarketingContentPackage.task_id == claimed.task.id,
            )
        )
        assert package is not None
        package_id = package.id
    confirmed = await client.post(
        f"/api/v1/content-marketing/tasks/{claimed.task.id}/packages/{package_id}/confirm",
        json={},
        headers=resources["headers"],
    )
    assert confirmed.status_code == 200, confirmed.text
    async with SessionLocal() as db:
        package = await db.get(MarketingContentPackage, package_id)
        assert package is not None
        parent_facts = _revision_parent_facts(package)
    return claimed.task.id, target.id, package_id, parent_facts


async def _persist_revision_result(
    *,
    resources: dict,
    task_id: int,
    package_id: int,
    idempotency_key: str,
    candidate,
):
    async with SessionLocal() as db:
        return await daily_tasks.persist_owned_daily_content_revision_result(
            db,
            agent_id=resources["agent_id"],
            task_id=task_id,
            package_id=package_id,
            idempotency_key=idempotency_key,
            candidate=candidate,
        )


async def test_revision_result_persists_exact_child_facts_once_and_replays_same_package(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000141",
        suffix="revision-persist",
    )
    task_id, _, parent_id, parent_facts = await _create_confirmed_revision_result_parent(
        client,
        resources,
        key="revision-persist",
    )
    candidate = _trusted_revision_candidate(resources, parent_facts)
    async with SessionLocal() as db:
        parent = await db.get(MarketingContentPackage, parent_id)
        parent_rotation = await db.scalar(
            select(ContentRotationRecord).where(ContentRotationRecord.package_id == parent_id)
        )
        assert parent is not None
        assert parent_rotation is not None
        parent_before = tuple(
            deepcopy(getattr(parent, column.name))
            for column in MarketingContentPackage.__table__.columns
        )
        rotation_before = {
            column.name: deepcopy(getattr(parent_rotation, column.name))
            for column in ContentRotationRecord.__table__.columns
            if column.name not in {"id", "package_id", "created_at"}
        }

    first = await _persist_revision_result(
        resources=resources,
        task_id=task_id,
        package_id=parent_id,
        idempotency_key="revision-persist-result",
        candidate=candidate,
    )
    rows_after_first = await _all_table_rows()
    replay = await _persist_revision_result(
        resources=resources,
        task_id=task_id,
        package_id=parent_id,
        idempotency_key="revision-persist-result",
        candidate=candidate,
    )

    assert replay.node.package.id == first.node.package.id
    assert await _all_table_rows() == rows_after_first
    child_id = first.node.package.id
    async with SessionLocal() as db:
        parent = await db.get(MarketingContentPackage, parent_id)
        child = await db.get(MarketingContentPackage, child_id)
        citations = list(
            (
                await db.scalars(
                    select(ContentCitation).where(ContentCitation.package_id == child_id)
                )
            ).all()
        )
        child_rotation = await db.scalar(
            select(ContentRotationRecord).where(ContentRotationRecord.package_id == child_id)
        )
        claims = list(
            (
                await db.scalars(
                    select(ContentClaimEvidence).where(ContentClaimEvidence.package_id == child_id)
                )
            ).all()
        )
        rewrite_records = list(
            (
                await db.scalars(
                    select(ContentIdempotencyRecord).where(
                        ContentIdempotencyRecord.agent_id == resources["agent_id"],
                        ContentIdempotencyRecord.action == "rewrite_package",
                    )
                )
            ).all()
        )
        assert parent is not None
        assert child is not None
        assert child_rotation is not None
        assert (
            tuple(
                deepcopy(getattr(parent, column.name))
                for column in MarketingContentPackage.__table__.columns
            )
            == parent_before
        )
        assert child.parent_package_id == parent_id
        assert child.version == parent_facts["version"] + 1
        assert child.generation_type == "rewrite"
        assert child.rewrite_type == "refresh"
        assert child.status == "compliance_blocked"
        assert child.confirmed_at is None
        assert child.content_json == candidate.persistence_facts["content_json"]
        assert child.compliance_json == candidate.persistence_facts["compliance_json"]
        assert child.generation_params_json == {
            "generation_id": candidate.generation_id,
            "instruction": candidate.instruction,
        }
        assert len(citations) == 1
        assert {
            "generation_id": citations[0].generation_id,
            "knowledge_base_id": citations[0].knowledge_base_id,
            "knowledge_base_revision": citations[0].knowledge_base_revision,
            "document_id": citations[0].knowledge_document_id,
            "chunk_id": citations[0].knowledge_chunk_id,
            "source_label": citations[0].source_label,
            "excerpt": citations[0].excerpt,
            "matched_fragment_count": citations[0].matched_fragment_count,
            "used_fragment_count": citations[0].used_fragment_count,
        } == candidate.actual_citations[0]
        assert {
            column.name: getattr(child_rotation, column.name)
            for column in ContentRotationRecord.__table__.columns
            if column.name not in {"id", "package_id", "created_at"}
        } == rotation_before
        assert len(claims) == 1
        assert (
            claims[0].claim_key,
            claims[0].claim_text,
            claims[0].risk_level,
            claims[0].verification_status,
            claims[0].is_blocking,
            claims[0].evidence_json,
        ) == (
            "employment-promise",
            "Completion guarantees employment.",
            "high",
            "pending",
            True,
            {"claim_type": "employment_promise", "reason_code": "EVIDENCE_REQUIRED"},
        )
        assert len(rewrite_records) == 1
        assert rewrite_records[0].status == "completed"
        assert rewrite_records[0].resource_type == "marketing_content_package"
        assert rewrite_records[0].resource_id == child_id


async def test_revision_result_same_key_different_fingerprint_conflicts_without_changes(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000142",
        suffix="revision-fingerprint",
    )
    task_id, _, parent_id, parent_facts = await _create_confirmed_revision_result_parent(
        client,
        resources,
        key="revision-fingerprint",
    )
    candidate = _trusted_revision_candidate(resources, parent_facts)
    await _persist_revision_result(
        resources=resources,
        task_id=task_id,
        package_id=parent_id,
        idempotency_key="revision-fingerprint-result",
        candidate=candidate,
    )
    database_before = await _all_table_rows()

    with pytest.raises(DailyTaskServiceError) as error:
        await _persist_revision_result(
            resources=resources,
            task_id=task_id,
            package_id=parent_id,
            idempotency_key="revision-fingerprint-result",
            candidate=replace(candidate, title="Different child"),
        )

    assert error.value.code.value == "CONTENT_IDEMPOTENCY_CONFLICT"
    assert await _all_table_rows() == database_before


async def test_revision_result_hides_cross_agent_and_task_and_rejects_unconfirmed_parent(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000143",
        suffix="revision-scope",
    )
    other = await register_user(client, "13800000144", nickname="Revision Persist Other")
    task_id, _, parent_id, parent_facts = await _create_confirmed_revision_result_parent(
        client,
        resources,
        key="revision-scope",
    )
    other_task = await _create_task_only(client, resources, key="revision-scope-other-task")
    candidate = _trusted_revision_candidate(resources, parent_facts)
    unconfirmed_task, unconfirmed_id = await _create_revision_preflight_parent(
        client,
        resources,
        key="revision-scope-unconfirmed",
        package_status="ready_for_review",
        confirmed=False,
    )
    async with SessionLocal() as db:
        unconfirmed_package = await db.get(MarketingContentPackage, unconfirmed_id)
        assert unconfirmed_package is not None
        pretend_confirmed = {
            **_revision_parent_facts(unconfirmed_package),
            "status": "confirmed",
        }
    unconfirmed_candidate = _trusted_revision_candidate(resources, pretend_confirmed)
    database_before = await _all_table_rows()

    async with SessionLocal() as db:
        with pytest.raises(DailyTaskServiceError) as cross_agent:
            await daily_tasks.persist_owned_daily_content_revision_result(
                db,
                agent_id=other["user"]["id"],
                task_id=task_id,
                package_id=parent_id,
                idempotency_key="revision-cross-agent",
                candidate=candidate,
            )
    with pytest.raises(DailyTaskServiceError) as cross_task:
        await _persist_revision_result(
            resources=resources,
            task_id=other_task["id"],
            package_id=parent_id,
            idempotency_key="revision-cross-task",
            candidate=candidate,
        )
    with pytest.raises(DailyTaskServiceError) as unconfirmed:
        await _persist_revision_result(
            resources=resources,
            task_id=unconfirmed_task["id"],
            package_id=unconfirmed_id,
            idempotency_key="revision-unconfirmed",
            candidate=unconfirmed_candidate,
        )

    assert cross_agent.value.http_status == 404
    assert cross_task.value.http_status == 404
    assert unconfirmed.value.http_status == 409
    assert await _all_table_rows() == database_before


async def test_revision_result_rejects_all_candidate_fact_mismatches_without_writes(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000145",
        suffix="revision-candidate-mismatch",
    )
    task_id, _, parent_id, parent_facts = await _create_confirmed_revision_result_parent(
        client,
        resources,
        key="revision-candidate-mismatch",
    )
    candidate = _trusted_revision_candidate(resources, parent_facts)
    mismatches = [
        replace(candidate, agent_id=candidate.agent_id + 1),
        replace(candidate, task_id=candidate.task_id + 1),
        replace(
            candidate,
            matrix_identity_version_id=candidate.matrix_identity_version_id + 1,
        ),
        replace(candidate, playbook_version_id=candidate.playbook_version_id + 1),
        replace(candidate, parent_package_id=candidate.parent_package_id + 1),
        replace(candidate, parent_version=candidate.parent_version + 1),
        replace(candidate, generation_type=GenerationType.ORIGINAL),
        replace(candidate, rewrite_type="refresh"),
        replace(candidate, generation_id="wrong-generation"),
    ]
    database_before = await _all_table_rows()

    for ordinal, mismatch in enumerate(mismatches):
        with pytest.raises(DailyTaskServiceError) as error:
            await _persist_revision_result(
                resources=resources,
                task_id=task_id,
                package_id=parent_id,
                idempotency_key=f"revision-candidate-mismatch-{ordinal}",
                candidate=mismatch,
            )
        assert error.value.http_status == 409
    assert await _all_table_rows() == database_before


async def test_revision_result_rejects_task_target_identity_playbook_date_and_parent_corruption(
    client,
):
    resources = await _create_agent_resources(
        client,
        phone="13800000146",
        suffix="revision-server-mismatch",
    )
    task_id, target_id, parent_id, parent_facts = await _create_confirmed_revision_result_parent(
        client,
        resources,
        key="revision-server-mismatch",
    )
    candidate = _trusted_revision_candidate(resources, parent_facts)
    second_identity_id = await _create_second_identity(
        client,
        resources,
        suffix="revision-server-mismatch",
    )
    playbook_response = await client.post(
        "/api/v1/content-marketing/playbooks",
        json={
            "name": "Revision mismatch playbook",
            "industry_key": "education",
            "rules_json": RULES,
        },
        headers=resources["headers"],
    )
    assert playbook_response.status_code == 201
    other_playbook_version_id = playbook_response.json()["latest_version"]["id"]
    _, foreign_parent_id = await _create_revision_preflight_parent(
        client,
        resources,
        key="revision-server-foreign-parent",
    )

    async def assert_rejected(key: str):
        database_before = await _all_table_rows()
        with pytest.raises(DailyTaskServiceError) as error:
            await _persist_revision_result(
                resources=resources,
                task_id=task_id,
                package_id=parent_id,
                idempotency_key=key,
                candidate=candidate,
            )
        assert error.value.http_status == 409
        assert await _all_table_rows() == database_before

    async with SessionLocal() as db:
        task = await db.get(DailyContentTask, task_id)
        assert task is not None
        task.status = "draft"
        await db.commit()
    await assert_rejected("revision-invalid-task")
    async with SessionLocal() as db:
        task = await db.get(DailyContentTask, task_id)
        assert task is not None
        task.status = "succeeded"
        await db.commit()

    async with SessionLocal() as db:
        target = await db.get(DailyContentTaskTarget, target_id)
        assert target is not None
        target.status = "failed"
        await db.commit()
    await assert_rejected("revision-invalid-target")
    async with SessionLocal() as db:
        target = await db.get(DailyContentTaskTarget, target_id)
        assert target is not None
        target.status = "succeeded"
        await db.commit()

    async with SessionLocal() as db:
        package = await db.get(MarketingContentPackage, parent_id)
        assert package is not None
        package.matrix_identity_version_id = second_identity_id
        await db.commit()
    await assert_rejected("revision-invalid-identity")
    async with SessionLocal() as db:
        package = await db.get(MarketingContentPackage, parent_id)
        assert package is not None
        package.matrix_identity_version_id = resources["identity_version_id"]
        await db.commit()

    async with SessionLocal() as db:
        package = await db.get(MarketingContentPackage, parent_id)
        assert package is not None
        package.playbook_version_id = other_playbook_version_id
        await db.commit()
    await assert_rejected("revision-invalid-playbook")
    async with SessionLocal() as db:
        package = await db.get(MarketingContentPackage, parent_id)
        assert package is not None
        package.playbook_version_id = resources["playbook_version_id"]
        await db.commit()

    async with SessionLocal() as db:
        rotation = await db.scalar(
            select(ContentRotationRecord).where(ContentRotationRecord.package_id == parent_id)
        )
        assert rotation is not None
        rotation.task_date += timedelta(days=1)
        await db.commit()
    await assert_rejected("revision-invalid-date")
    async with SessionLocal() as db:
        rotation = await db.scalar(
            select(ContentRotationRecord).where(ContentRotationRecord.package_id == parent_id)
        )
        assert rotation is not None
        rotation.task_date -= timedelta(days=1)
        await db.commit()

    async with SessionLocal() as db:
        package = await db.get(MarketingContentPackage, parent_id)
        assert package is not None
        package.parent_package_id = foreign_parent_id
        await db.commit()
    await assert_rejected("revision-invalid-parent")


async def test_revision_result_same_key_concurrency_returns_one_stable_child(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000147",
        suffix="revision-same-key-race",
    )
    task_id, _, parent_id, parent_facts = await _create_confirmed_revision_result_parent(
        client,
        resources,
        key="revision-same-key-race",
    )
    candidate = _trusted_revision_candidate(resources, parent_facts)

    outcomes = await asyncio.gather(
        _persist_revision_result(
            resources=resources,
            task_id=task_id,
            package_id=parent_id,
            idempotency_key="revision-same-key-race-result",
            candidate=candidate,
        ),
        _persist_revision_result(
            resources=resources,
            task_id=task_id,
            package_id=parent_id,
            idempotency_key="revision-same-key-race-result",
            candidate=candidate,
        ),
    )

    assert outcomes[0].node.package.id == outcomes[1].node.package.id
    async with SessionLocal() as db:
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


async def test_revision_result_cas_race_allows_one_child_and_no_loser_residue(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000148",
        suffix="revision-cas-race",
    )
    task_id, _, parent_id, parent_facts = await _create_confirmed_revision_result_parent(
        client,
        resources,
        key="revision-cas-race",
    )
    candidate = _trusted_revision_candidate(resources, parent_facts)

    outcomes = await asyncio.gather(
        _persist_revision_result(
            resources=resources,
            task_id=task_id,
            package_id=parent_id,
            idempotency_key="revision-cas-race-a",
            candidate=candidate,
        ),
        _persist_revision_result(
            resources=resources,
            task_id=task_id,
            package_id=parent_id,
            idempotency_key="revision-cas-race-b",
            candidate=candidate,
        ),
        return_exceptions=True,
    )

    successes = [outcome for outcome in outcomes if not isinstance(outcome, Exception)]
    failures = [outcome for outcome in outcomes if isinstance(outcome, Exception)]
    assert len(successes) == 1
    assert len(failures) == 1
    assert isinstance(failures[0], DailyTaskServiceError)
    async with SessionLocal() as db:
        children = list(
            (
                await db.scalars(
                    select(MarketingContentPackage).where(
                        MarketingContentPackage.parent_package_id == parent_id
                    )
                )
            ).all()
        )
        rewrite_records = list(
            (
                await db.scalars(
                    select(ContentIdempotencyRecord).where(
                        ContentIdempotencyRecord.agent_id == resources["agent_id"],
                        ContentIdempotencyRecord.action == "rewrite_package",
                    )
                )
            ).all()
        )
        assert len(children) == 1
        assert len(rewrite_records) == 1
        assert rewrite_records[0].resource_id == children[0].id


async def test_revision_result_constraint_failure_rolls_back_every_new_row(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000149",
        suffix="revision-constraint",
    )
    task_id, _, parent_id, parent_facts = await _create_confirmed_revision_result_parent(
        client,
        resources,
        key="revision-constraint",
    )
    candidate = _trusted_revision_candidate(resources, parent_facts)
    async with SessionLocal() as db:
        db.add(
            _package_row(
                resources=resources,
                task_id=task_id,
                identity_version_id=resources["identity_version_id"],
                version=parent_facts["version"] + 1,
                parent_package_id=parent_id,
                status="draft",
            )
        )
        await db.commit()
    database_before = await _all_table_rows()

    with pytest.raises(DailyTaskServiceError) as error:
        await _persist_revision_result(
            resources=resources,
            task_id=task_id,
            package_id=parent_id,
            idempotency_key="revision-constraint-result",
            candidate=candidate,
        )

    assert error.value.http_status == 409
    assert await _all_table_rows() == database_before


def _revision_execute_payload(parent_facts: dict, **changes) -> dict:
    return {
        "revision_type": "refresh",
        "instruction": "Refresh the confirmed package without changing its facts.",
        "expected_parent_version": parent_facts["version"],
        **changes,
    }


async def test_revision_execute_http_persists_real_child_and_replays_without_writes(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000150",
        suffix="revision-http-success",
    )
    task_id, _, parent_id, parent_facts = await _create_confirmed_revision_result_parent(
        client,
        resources,
        key="revision-http-success",
    )
    url = f"/api/v1/content-marketing/tasks/{task_id}/packages/{parent_id}/revisions"
    headers = {**resources["headers"], "Idempotency-Key": "revision-http-success-result"}

    first = await client.post(
        url,
        json=_revision_execute_payload(parent_facts),
        headers=headers,
    )

    assert first.status_code == 200, first.text
    body = first.json()
    assert body["task_id"] == task_id
    assert body["parent_package_id"] == parent_id
    assert body["version"] == parent_facts["version"] + 1
    assert body["generation_type"] == "rewrite"
    assert body["rewrite_type"] == "refresh"
    assert body["status"] == "ready_for_review"
    assert body["citation_state"] == "loaded"
    assert body["actual_citation_count"] == 1
    assert len(body["citations"]) == 1
    database_after_first = await _all_table_rows()

    replay = await client.post(
        url,
        json=_revision_execute_payload(parent_facts),
        headers=headers,
    )

    assert replay.status_code == 200, replay.text
    assert replay.json() == body
    assert await _all_table_rows() == database_after_first


async def test_revision_execute_http_requires_key_and_recursively_rejects_client_facts(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000151",
        suffix="revision-http-payload",
    )
    task_id, _, parent_id, parent_facts = await _create_confirmed_revision_result_parent(
        client,
        resources,
        key="revision-http-payload",
    )
    url = f"/api/v1/content-marketing/tasks/{task_id}/packages/{parent_id}/revisions"
    base = _revision_execute_payload(parent_facts)
    database_before = await _all_table_rows()

    missing_key = await client.post(url, json=base, headers=resources["headers"])
    assert missing_key.status_code == 422
    assert missing_key.json()["detail"]["code"] == "CONTENT_IDEMPOTENCY_KEY_REQUIRED"

    forged_payloads = [
        {**base, "title": "Client title", "status": "confirmed"},
        {**base, "client": {"agent_id": resources["agent_id"], "task_id": task_id}},
        {
            **base,
            "instruction": {
                "text": "nested",
                "citation": {"chunk_id": resources["knowledge_chunk_id"]},
                "rotation": {"similarity_score_minor": 0},
                "compliance": {"publishable": True},
                "claim": {"claim_key": "forged"},
                "publish": True,
            },
        },
    ]
    for ordinal, payload in enumerate(forged_payloads):
        response = await client.post(
            url,
            json=payload,
            headers={**resources["headers"], "Idempotency-Key": f"revision-forged-{ordinal}"},
        )
        assert response.status_code == 422
    assert await _all_table_rows() == database_before


async def test_revision_execute_http_hides_cross_scope_and_rejects_invalid_parent_state(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000152",
        suffix="revision-http-scope",
    )
    other = await register_user(client, "13800000153", nickname="Revision HTTP Other")
    task_id, _, parent_id, parent_facts = await _create_confirmed_revision_result_parent(
        client,
        resources,
        key="revision-http-scope",
    )
    url = f"/api/v1/content-marketing/tasks/{task_id}/packages/{parent_id}/revisions"
    payload = _revision_execute_payload(parent_facts)
    database_before = await _all_table_rows()

    cross_agent = await client.post(
        url,
        json=payload,
        headers={
            "Authorization": f"Bearer {other['access_token']}",
            "Idempotency-Key": "revision-http-cross-agent",
        },
    )
    assert cross_agent.status_code == 404
    assert await _all_table_rows() == database_before

    unconfirmed_task, unconfirmed_id = await _create_revision_preflight_parent(
        client,
        resources,
        key="revision-http-unconfirmed",
        package_status="ready_for_review",
        confirmed=False,
    )
    async with SessionLocal() as db:
        unconfirmed_package = await db.get(MarketingContentPackage, unconfirmed_id)
        assert unconfirmed_package is not None
        unconfirmed_facts = _revision_parent_facts(unconfirmed_package)
    database_before = await _all_table_rows()
    unconfirmed = await client.post(
        f"/api/v1/content-marketing/tasks/{unconfirmed_task['id']}/packages/{unconfirmed_id}/revisions",
        json=_revision_execute_payload(unconfirmed_facts),
        headers={**resources["headers"], "Idempotency-Key": "revision-http-unconfirmed"},
    )
    assert unconfirmed.status_code == 409
    assert await _all_table_rows() == database_before

    _, foreign_parent_id = await _create_revision_preflight_parent(
        client,
        resources,
        key="revision-http-corrupt-parent",
    )
    async with SessionLocal() as db:
        parent = await db.get(MarketingContentPackage, parent_id)
        assert parent is not None
        parent.parent_package_id = foreign_parent_id
        await db.commit()
    database_before = await _all_table_rows()
    corrupt = await client.post(
        url,
        json=payload,
        headers={**resources["headers"], "Idempotency-Key": "revision-http-corrupt"},
    )
    assert corrupt.status_code == 409
    assert await _all_table_rows() == database_before


async def test_revision_execute_http_idempotency_cas_and_constraint_fail_closed(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000154",
        suffix="revision-http-conflicts",
    )
    task_id, _, parent_id, parent_facts = await _create_confirmed_revision_result_parent(
        client,
        resources,
        key="revision-http-conflicts",
    )
    url = f"/api/v1/content-marketing/tasks/{task_id}/packages/{parent_id}/revisions"
    headers = {**resources["headers"], "Idempotency-Key": "revision-http-conflict-key"}
    payload = _revision_execute_payload(parent_facts)
    first = await client.post(url, json=payload, headers=headers)
    assert first.status_code == 200, first.text
    database_before = await _all_table_rows()

    different_fingerprint = await client.post(
        url,
        json={**payload, "instruction": "A different rewrite intent."},
        headers=headers,
    )
    assert different_fingerprint.status_code == 409
    assert different_fingerprint.json()["detail"]["code"] == "CONTENT_IDEMPOTENCY_CONFLICT"
    wrong_cas = await client.post(
        url,
        json={**payload, "expected_parent_version": parent_facts["version"] + 1},
        headers={**resources["headers"], "Idempotency-Key": "revision-http-wrong-cas"},
    )
    assert wrong_cas.status_code == 409
    assert await _all_table_rows() == database_before

    constrained_resources = await _create_agent_resources(
        client,
        phone="13800000155",
        suffix="revision-http-constraint",
    )
    (
        constrained_task,
        _,
        constrained_parent,
        constrained_facts,
    ) = await _create_confirmed_revision_result_parent(
        client,
        constrained_resources,
        key="revision-http-constraint",
    )
    async with SessionLocal() as db:
        db.add(
            _package_row(
                resources=constrained_resources,
                task_id=constrained_task,
                identity_version_id=constrained_resources["identity_version_id"],
                version=constrained_facts["version"] + 1,
                parent_package_id=constrained_parent,
                status="draft",
            )
        )
        await db.commit()
    database_before = await _all_table_rows()
    constrained = await client.post(
        f"/api/v1/content-marketing/tasks/{constrained_task}/packages/{constrained_parent}/revisions",
        json=_revision_execute_payload(constrained_facts),
        headers={
            **constrained_resources["headers"],
            "Idempotency-Key": "revision-http-constraint-result",
        },
    )
    assert constrained.status_code == 409
    assert await _all_table_rows() == database_before


async def test_revision_execute_http_concurrency_creates_one_child_and_no_loser_residue(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000156",
        suffix="revision-http-race",
    )
    task_id, _, parent_id, parent_facts = await _create_confirmed_revision_result_parent(
        client,
        resources,
        key="revision-http-race",
    )
    url = f"/api/v1/content-marketing/tasks/{task_id}/packages/{parent_id}/revisions"
    payload = _revision_execute_payload(parent_facts)

    same_key = await asyncio.gather(
        client.post(
            url,
            json=payload,
            headers={**resources["headers"], "Idempotency-Key": "revision-http-race-same"},
        ),
        client.post(
            url,
            json=payload,
            headers={**resources["headers"], "Idempotency-Key": "revision-http-race-same"},
        ),
    )
    assert [response.status_code for response in same_key] == [200, 200]
    assert same_key[0].json()["id"] == same_key[1].json()["id"]

    other_resources = await _create_agent_resources(
        client,
        phone="13800000157",
        suffix="revision-http-race-different",
    )
    other_task, _, other_parent, other_facts = await _create_confirmed_revision_result_parent(
        client,
        other_resources,
        key="revision-http-race-different",
    )
    other_url = f"/api/v1/content-marketing/tasks/{other_task}/packages/{other_parent}/revisions"
    different_keys = await asyncio.gather(
        client.post(
            other_url,
            json=_revision_execute_payload(other_facts),
            headers={**other_resources["headers"], "Idempotency-Key": "revision-http-race-a"},
        ),
        client.post(
            other_url,
            json=_revision_execute_payload(other_facts),
            headers={**other_resources["headers"], "Idempotency-Key": "revision-http-race-b"},
        ),
    )
    assert sorted(response.status_code for response in different_keys) == [200, 409]
    async with SessionLocal() as db:
        children = list(
            (
                await db.scalars(
                    select(MarketingContentPackage).where(
                        MarketingContentPackage.parent_package_id == other_parent
                    )
                )
            ).all()
        )
        records = list(
            (
                await db.scalars(
                    select(ContentIdempotencyRecord).where(
                        ContentIdempotencyRecord.agent_id == other_resources["agent_id"],
                        ContentIdempotencyRecord.action == "rewrite_package",
                    )
                )
            ).all()
        )
    assert len(children) == 1
    assert len(records) == 1
    assert records[0].resource_id == children[0].id


async def test_revision_execute_http_live_providers_fail_closed_without_calls_or_writes(
    client,
    monkeypatch,
):
    resources = await _create_agent_resources(
        client,
        phone="13800000158",
        suffix="revision-http-provider",
    )
    task_id, _, parent_id, parent_facts = await _create_confirmed_revision_result_parent(
        client,
        resources,
        key="revision-http-provider",
    )
    url = f"/api/v1/content-marketing/tasks/{task_id}/packages/{parent_id}/revisions"
    payload = _revision_execute_payload(parent_facts)
    database_before = await _all_table_rows()

    def forbidden_provider_call():
        raise AssertionError("A live LLM provider must not be called by revision execution.")

    monkeypatch.setattr(llm_service, "get_llm_provider", forbidden_provider_call)
    for provider in ("qwen", "disabled"):
        monkeypatch.setattr(settings, "llm_provider", provider)
        response = await client.post(
            url,
            json=payload,
            headers={**resources["headers"], "Idempotency-Key": f"revision-http-{provider}"},
        )
        assert response.status_code == 409
        assert response.json()["detail"]["code"] == "REVISION_EXECUTION_PROVIDER_UNAVAILABLE"
    assert await _all_table_rows() == database_before


async def _create_script_draft_handoff(
    *,
    resources: dict,
    task_id: int,
    package_id: int,
    idempotency_key: str,
):
    async with SessionLocal() as db:
        return await daily_tasks.create_owned_daily_content_script_draft_handoff(
            db,
            agent_id=resources["agent_id"],
            task_id=task_id,
            package_id=package_id,
            idempotency_key=idempotency_key,
        )


async def test_script_draft_handoff_persists_exact_plan_once_and_replays_without_writes(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000160",
        suffix="script-draft-service",
    )
    task_id, _, package_id, _ = await _create_confirmed_revision_result_parent(
        client,
        resources,
        key="script-draft-service",
    )
    async with SessionLocal() as db:
        package = await db.get(MarketingContentPackage, package_id)
        assert package is not None
        frozen_content = deepcopy(package.content_json)
    counts_before = await _all_table_row_counts()

    first = await _create_script_draft_handoff(
        resources=resources,
        task_id=task_id,
        package_id=package_id,
        idempotency_key="script-draft-service-result",
    )
    rows_after_first = await _all_table_rows()
    replay = await _create_script_draft_handoff(
        resources=resources,
        task_id=task_id,
        package_id=package_id,
        idempotency_key="script-draft-service-result",
    )

    assert replay == first
    assert await _all_table_rows() == rows_after_first
    assert (
        first.package_id,
        first.task_id,
        first.topic_id,
        first.matrix_identity_version_id,
        first.script_status,
        first.handoff_state,
        first.requires_script_plan,
    ) == (
        package_id,
        task_id,
        resources["topic_id"],
        resources["identity_version_id"],
        "draft",
        "script_draft_ready",
        True,
    )
    async with SessionLocal() as db:
        package = await db.get(MarketingContentPackage, package_id)
        script = await db.get(Script, first.script_id)
        conversation = await db.get(Conversation, script.conversation_id if script else 0)
        video_count = int(await db.scalar(select(func.count(VideoTask.id))) or 0)
        assert package is not None
        assert script is not None
        assert conversation is not None
        plan = ScriptPlan.model_validate(script.content_json)
        assert package.script_id == script.id
        assert conversation.current_script_id == script.id
        assert script.agent_id == resources["agent_id"]
        assert script.topic_id == resources["topic_id"]
        assert script.title == frozen_content["title"]
        assert plan.title == frozen_content["title"]
        assert [scene.narration for scene in plan.scenes] == frozen_content["body_sections"]
        assert all(scene.visual_description == "待补充" for scene in plan.scenes)
        assert all(scene.text_overlay == "" for scene in plan.scenes)
        assert plan.bgm_suggestion == "待选择"
        assert video_count == 0
    counts_after = await _all_table_row_counts()
    assert counts_after["marketing_content_packages"] == counts_before["marketing_content_packages"]
    assert counts_after["conversations"] == counts_before["conversations"] + 1
    assert counts_after["scripts"] == counts_before["scripts"] + 1
    assert counts_after["video_tasks"] == counts_before["video_tasks"]
    assert (
        counts_after["content_idempotency_records"]
        == counts_before["content_idempotency_records"] + 1
    )


async def test_script_draft_handoff_different_keys_converge_without_orphans(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000161",
        suffix="script-draft-race",
    )
    task_id, _, package_id, _ = await _create_confirmed_revision_result_parent(
        client,
        resources,
        key="script-draft-race",
    )
    counts_before = await _all_table_row_counts()

    results = await asyncio.gather(
        _create_script_draft_handoff(
            resources=resources,
            task_id=task_id,
            package_id=package_id,
            idempotency_key="script-draft-race-a",
        ),
        _create_script_draft_handoff(
            resources=resources,
            task_id=task_id,
            package_id=package_id,
            idempotency_key="script-draft-race-b",
        ),
    )

    assert results[0].script_id == results[1].script_id
    counts_after = await _all_table_row_counts()
    assert counts_after["conversations"] == counts_before["conversations"] + 1
    assert counts_after["scripts"] == counts_before["scripts"] + 1
    assert counts_after["video_tasks"] == counts_before["video_tasks"]
    assert (
        counts_after["content_idempotency_records"]
        == counts_before["content_idempotency_records"] + 2
    )


async def test_script_draft_handoff_hides_cross_agent_task_and_package(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000162",
        suffix="script-draft-scope",
    )
    other = await register_user(client, "13800000163", nickname="Script Draft Other")
    task_id, _, package_id, _ = await _create_confirmed_revision_result_parent(
        client,
        resources,
        key="script-draft-scope",
    )
    other_task = await _create_task_only(client, resources, key="script-draft-other-task")
    database_before = await _all_table_rows()

    async with SessionLocal() as db:
        with pytest.raises(DailyTaskServiceError) as cross_agent:
            await daily_tasks.create_owned_daily_content_script_draft_handoff(
                db,
                agent_id=other["user"]["id"],
                task_id=task_id,
                package_id=package_id,
                idempotency_key="script-draft-cross-agent",
            )
    with pytest.raises(DailyTaskServiceError) as cross_task:
        await _create_script_draft_handoff(
            resources=resources,
            task_id=other_task["id"],
            package_id=package_id,
            idempotency_key="script-draft-cross-task",
        )
    with pytest.raises(DailyTaskServiceError) as wrong_package:
        await _create_script_draft_handoff(
            resources=resources,
            task_id=task_id,
            package_id=package_id + 999_999,
            idempotency_key="script-draft-wrong-package",
        )

    assert cross_agent.value.http_status == 404
    assert cross_task.value.http_status == 404
    assert wrong_package.value.http_status == 404
    assert await _all_table_rows() == database_before


async def test_script_draft_handoff_rejects_corrupt_existing_link_without_writes(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000164",
        suffix="script-draft-corrupt-link",
    )
    foreign = await _create_agent_resources(
        client,
        phone="13800000165",
        suffix="script-draft-corrupt-link-foreign",
    )
    task_id, _, package_id, _ = await _create_confirmed_revision_result_parent(
        client,
        resources,
        key="script-draft-corrupt-link",
    )
    async with SessionLocal() as db:
        conversation = Conversation(
            topic_id=foreign["topic_id"],
            agent_id=foreign["agent_id"],
            messages_json=[],
        )
        db.add(conversation)
        await db.flush()
        script = Script(
            topic_id=foreign["topic_id"],
            conversation_id=conversation.id,
            agent_id=foreign["agent_id"],
            title="Foreign script",
            content_json={
                "title": "Foreign script",
                "total_duration": 15,
                "target_platform": "wechat",
                "scenes": [
                    {
                        "index": 1,
                        "duration": 15,
                        "narration": "Foreign narration",
                        "visual_description": "待补充",
                        "text_overlay": "",
                    }
                ],
                "bgm_suggestion": "待选择",
                "hashtags": [],
            },
            total_duration=15,
            version=1,
            status="draft",
        )
        db.add(script)
        await db.flush()
        conversation.current_script_id = script.id
        package = await db.get(MarketingContentPackage, package_id)
        assert package is not None
        package.script_id = script.id
        await db.commit()
    database_before = await _all_table_rows()

    with pytest.raises(DailyTaskServiceError) as error:
        await _create_script_draft_handoff(
            resources=resources,
            task_id=task_id,
            package_id=package_id,
            idempotency_key="script-draft-corrupt-link-result",
        )

    assert error.value.http_status == 409
    assert await _all_table_rows() == database_before


async def test_script_draft_handoff_rejects_cross_agent_reverse_package_link_without_writes(
    client,
):
    resources = await _create_agent_resources(
        client,
        phone="13800000173",
        suffix="script-draft-reverse-owner",
    )
    foreign = await _create_agent_resources(
        client,
        phone="13800000174",
        suffix="script-draft-reverse-foreign",
    )
    task_id, _, package_id, _ = await _create_confirmed_revision_result_parent(
        client,
        resources,
        key="script-draft-cross-agent-reverse-link",
    )
    _, _, foreign_package_id, _ = await _create_confirmed_revision_result_parent(
        client,
        foreign,
        key="script-draft-cross-agent-reverse-link-foreign",
    )
    created = await _create_script_draft_handoff(
        resources=resources,
        task_id=task_id,
        package_id=package_id,
        idempotency_key="script-draft-cross-agent-reverse-link-create",
    )
    async with SessionLocal() as db:
        foreign_package = await db.get(MarketingContentPackage, foreign_package_id)
        assert foreign_package is not None
        foreign_package.script_id = created.script_id
        await db.commit()
    database_before = await _all_table_rows()

    with pytest.raises(DailyTaskServiceError) as error:
        await _create_script_draft_handoff(
            resources=resources,
            task_id=task_id,
            package_id=package_id,
            idempotency_key="script-draft-cross-agent-reverse-link-retry",
        )

    assert error.value.http_status == 409
    assert await _all_table_rows() == database_before


async def test_script_draft_handoff_rejects_topic_owned_by_another_agent_without_writes(
    client,
):
    resources = await _create_agent_resources(
        client,
        phone="13800000175",
        suffix="script-draft-corrupt-topic-owner",
    )
    foreign = await register_user(client, "13800000176", nickname="Script Draft Topic Owner")
    task_id, _, package_id, _ = await _create_confirmed_revision_result_parent(
        client,
        resources,
        key="script-draft-corrupt-topic-owner",
    )
    await _create_script_draft_handoff(
        resources=resources,
        task_id=task_id,
        package_id=package_id,
        idempotency_key="script-draft-corrupt-topic-owner-create",
    )
    async with SessionLocal() as db:
        topic = await db.get(Topic, resources["topic_id"])
        assert topic is not None
        topic.agent_id = foreign["user"]["id"]
        await db.commit()
    database_before = await _all_table_rows()

    with pytest.raises(DailyTaskServiceError) as error:
        await _create_script_draft_handoff(
            resources=resources,
            task_id=task_id,
            package_id=package_id,
            idempotency_key="script-draft-corrupt-topic-owner-retry",
        )

    assert error.value.http_status == 409
    assert await _all_table_rows() == database_before


async def test_script_draft_handoff_rejects_corrupt_citation_chain_without_writes(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000166",
        suffix="script-draft-citation",
    )
    task_id, _, package_id, _ = await _create_confirmed_revision_result_parent(
        client,
        resources,
        key="script-draft-citation",
    )
    async with SessionLocal() as db:
        citation = await db.scalar(
            select(ContentCitation).where(ContentCitation.package_id == package_id)
        )
        assert citation is not None
        citation.knowledge_base_revision += 1
        await db.commit()
    database_before = await _all_table_rows()

    with pytest.raises(DailyTaskServiceError) as error:
        await _create_script_draft_handoff(
            resources=resources,
            task_id=task_id,
            package_id=package_id,
            idempotency_key="script-draft-citation-result",
        )

    assert error.value.http_status == 409
    assert await _all_table_rows() == database_before


async def test_script_draft_handoff_rolls_back_commit_failure_without_residue(
    client,
    monkeypatch,
):
    resources = await _create_agent_resources(
        client,
        phone="13800000167",
        suffix="script-draft-rollback",
    )
    task_id, _, package_id, _ = await _create_confirmed_revision_result_parent(
        client,
        resources,
        key="script-draft-rollback",
    )
    database_before = await _all_table_rows()

    async with SessionLocal() as db:

        async def fail_commit():
            raise RuntimeError("simulated commit failure")

        monkeypatch.setattr(db, "commit", fail_commit)
        with pytest.raises(RuntimeError, match="simulated commit failure"):
            await daily_tasks.create_owned_daily_content_script_draft_handoff(
                db,
                agent_id=resources["agent_id"],
                task_id=task_id,
                package_id=package_id,
                idempotency_key="script-draft-rollback-result",
            )

    assert await _all_table_rows() == database_before


async def test_script_draft_handoff_http_requires_auth_key_and_empty_body(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000168",
        suffix="script-draft-http-contract",
    )
    task_id, _, package_id, _ = await _create_confirmed_revision_result_parent(
        client,
        resources,
        key="script-draft-http-contract",
    )
    url = f"/api/v1/content-marketing/tasks/{task_id}/packages/{package_id}/script-draft-handoff"
    database_before = await _all_table_rows()

    unauthenticated = await client.post(
        url,
        json={},
        headers={"Idempotency-Key": "script-draft-http-unauthenticated"},
    )
    assert unauthenticated.status_code == 401
    missing_key = await client.post(url, json={}, headers=resources["headers"])
    assert missing_key.status_code == 422
    assert missing_key.json()["detail"]["code"] == "CONTENT_IDEMPOTENCY_KEY_REQUIRED"
    for ordinal, forged_body in enumerate(
        [
            {"agent_id": resources["agent_id"], "topic_id": resources["topic_id"]},
            {"script_id": 1, "status": "confirmed", "publish_now": True},
            {
                "content": {
                    "title": "forged",
                    "scenes": [{"narration": "forged"}],
                    "video_provider": "paid",
                }
            },
        ]
    ):
        response = await client.post(
            url,
            json=forged_body,
            headers={
                **resources["headers"],
                "Idempotency-Key": f"script-draft-http-forged-{ordinal}",
            },
        )
        assert response.status_code == 422
    assert await _all_table_rows() == database_before


async def test_script_draft_handoff_http_creates_real_draft_and_replays(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000169",
        suffix="script-draft-http-success",
    )
    task_id, _, package_id, parent_facts = await _create_confirmed_revision_result_parent(
        client,
        resources,
        key="script-draft-http-success",
    )
    url = f"/api/v1/content-marketing/tasks/{task_id}/packages/{package_id}/script-draft-handoff"
    headers = {**resources["headers"], "Idempotency-Key": "script-draft-http-success"}

    first = await client.post(url, json={}, headers=headers)

    assert first.status_code == 200, first.text
    body = first.json()
    assert body == {
        "handoff_state": "script_draft_ready",
        "persisted": True,
        "requires_script_plan": True,
        "video_task_created": False,
        "queued": False,
        "generated": False,
        "package_id": package_id,
        "package_version": parent_facts["version"],
        "task_id": task_id,
        "topic_id": resources["topic_id"],
        "matrix_identity_version_id": resources["identity_version_id"],
        "script_id": body["script_id"],
        "script_status": "draft",
    }
    rows_after_first = await _all_table_rows()
    replay = await client.post(url, json={}, headers=headers)
    assert replay.status_code == 200
    assert replay.json() == body
    assert await _all_table_rows() == rows_after_first
    async with SessionLocal() as db:
        assert int(await db.scalar(select(func.count(VideoTask.id))) or 0) == 0


async def test_script_draft_handoff_http_hides_ownership_and_rejects_state_and_key_conflict(
    client,
):
    resources = await _create_agent_resources(
        client,
        phone="13800000170",
        suffix="script-draft-http-errors",
    )
    other = await register_user(client, "13800000171", nickname="Script Draft HTTP Other")
    task_id, _, package_id, _ = await _create_confirmed_revision_result_parent(
        client,
        resources,
        key="script-draft-http-errors",
    )
    url = f"/api/v1/content-marketing/tasks/{task_id}/packages/{package_id}/script-draft-handoff"
    database_before = await _all_table_rows()
    cross_agent = await client.post(
        url,
        json={},
        headers={
            "Authorization": f"Bearer {other['access_token']}",
            "Idempotency-Key": "script-draft-http-cross-agent",
        },
    )
    assert cross_agent.status_code == 404
    assert await _all_table_rows() == database_before

    unconfirmed_task, unconfirmed_package = await _create_revision_preflight_parent(
        client,
        resources,
        key="script-draft-http-unconfirmed",
        package_status="ready_for_review",
        confirmed=False,
    )
    database_before = await _all_table_rows()
    unconfirmed = await client.post(
        f"/api/v1/content-marketing/tasks/{unconfirmed_task['id']}/packages/{unconfirmed_package}/script-draft-handoff",
        json={},
        headers={
            **resources["headers"],
            "Idempotency-Key": "script-draft-http-unconfirmed",
        },
    )
    assert unconfirmed.status_code == 409
    assert await _all_table_rows() == database_before

    first = await client.post(
        url,
        json={},
        headers={**resources["headers"], "Idempotency-Key": "script-draft-http-conflict"},
    )
    assert first.status_code == 200
    other_task, _, other_package, _ = await _create_confirmed_revision_result_parent(
        client,
        resources,
        key="script-draft-http-conflict-other",
    )
    database_before = await _all_table_rows()
    conflict = await client.post(
        f"/api/v1/content-marketing/tasks/{other_task}/packages/{other_package}/script-draft-handoff",
        json={},
        headers={**resources["headers"], "Idempotency-Key": "script-draft-http-conflict"},
    )
    assert conflict.status_code == 409
    assert conflict.json()["detail"]["code"] == "CONTENT_IDEMPOTENCY_CONFLICT"
    assert await _all_table_rows() == database_before


async def test_script_draft_handoff_http_returns_verified_confirmed_script_state(client):
    resources = await _create_agent_resources(
        client,
        phone="13800000172",
        suffix="script-draft-http-confirmed",
    )
    task_id, _, package_id, _ = await _create_confirmed_revision_result_parent(
        client,
        resources,
        key="script-draft-http-confirmed",
    )
    created = await _create_script_draft_handoff(
        resources=resources,
        task_id=task_id,
        package_id=package_id,
        idempotency_key="script-draft-http-confirmed-create",
    )
    async with SessionLocal() as db:
        script = await db.get(Script, created.script_id)
        assert script is not None
        script.status = "confirmed"
        await db.commit()

    response = await client.post(
        f"/api/v1/content-marketing/tasks/{task_id}/packages/{package_id}/script-draft-handoff",
        json={},
        headers={
            **resources["headers"],
            "Idempotency-Key": "script-draft-http-confirmed-return",
        },
    )

    assert response.status_code == 200, response.text
    assert response.json()["script_id"] == created.script_id
    assert response.json()["script_status"] == "confirmed"
    assert response.json()["handoff_state"] == "script_confirmed_ready"
    assert response.json()["requires_script_plan"] is False
    assert response.json()["video_task_created"] is False
