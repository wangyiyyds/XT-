import asyncio
from copy import deepcopy
from datetime import datetime, timezone

import pytest
from sqlalchemy import func, select

from app.database import SessionLocal
from app.models import (
    ContentCitation,
    Conversation,
    MarketingContentPackage,
    Script,
    Topic,
    VideoTask,
)
from app.schemas import ScriptPlan
import app.services.llm as llm_service
import app.tasks.dispatch as task_dispatch
from app.services.matrix_script_draft_handoff import (
    ScriptDraftHandoffViolation,
    build_script_draft_plan,
)
from tests.conftest import register_user
from tests.test_content_daily_tasks import (
    _all_table_row_counts,
    _all_table_rows,
    _create_agent_resources,
    _create_confirmed_revision_result_parent,
    _create_task_only,
)


def _url(task_id: int, package_id: int) -> str:
    return f"/api/v1/content-marketing/tasks/{task_id}/packages/{package_id}/script-draft-handoff"


async def _confirmed_context(client, *, suffix: str, phone: str):
    resources = await _create_agent_resources(client, phone=phone, suffix=suffix)
    task_id, _, package_id, _ = await _create_confirmed_revision_result_parent(
        client,
        resources,
        key=suffix,
    )
    return resources, task_id, package_id


def test_pure_mapping_preserves_literal_facts_and_rejects_forged_chains():
    package = {
        "id": 31,
        "task_id": 12,
        "agent_id": 7,
        "matrix_identity_version_id": 5,
        "matrix_identity_agent_id": 7,
        "parent_package_id": 20,
        "version": 2,
        "parent_chain": [
            {
                "id": 20,
                "task_id": 12,
                "agent_id": 7,
                "matrix_identity_version_id": 5,
                "parent_package_id": None,
                "version": 1,
            }
        ],
        "status": "confirmed",
        "confirmed_at": datetime(2026, 8, 3, tzinfo=timezone.utc),
        "script_id": None,
        "content_json": {
            "title": " 保留标题空格 ",
            "body_sections": [" 第一段逐字保留 ", "第二段逐字保留"],
        },
    }
    task = {"id": 12, "agent_id": 7, "topic_id": 19}
    identity = {"id": 5, "agent_id": 7, "platform": "wechat"}

    plan = build_script_draft_plan(
        package=package,
        task=task,
        identity=identity,
        authenticated_agent_id=7,
    )

    assert plan.title == " 保留标题空格 "
    assert [scene.narration for scene in plan.scenes] == [
        " 第一段逐字保留 ",
        "第二段逐字保留",
    ]
    assert [scene.visual_description for scene in plan.scenes] == ["待补充", "待补充"]
    assert [scene.text_overlay for scene in plan.scenes] == ["", ""]
    assert plan.bgm_suggestion == "待选择"
    assert plan.target_platform == "wechat"

    invalid_cases = (
        ({"package": {**package, "parent_chain": []}}, "VIDEO_HANDOFF_PARENT_CHAIN_INVALID"),
        (
            {"identity": {**identity, "id": 999}},
            "SCRIPT_DRAFT_IDENTITY_INVALID",
        ),
        ({"task": {**task, "topic_id": None}}, "VIDEO_HANDOFF_TOPIC_INVALID"),
        ({"publish_now": True}, "SCRIPT_DRAFT_CLIENT_FIELDS_FORBIDDEN"),
    )
    for changes, expected_code in invalid_cases:
        arguments = {
            "package": package,
            "task": task,
            "identity": identity,
            "authenticated_agent_id": 7,
            **changes,
        }
        with pytest.raises(ScriptDraftHandoffViolation) as error:
            build_script_draft_plan(**arguments)
        assert error.value.code == expected_code


async def test_http_contract_scope_exact_draft_and_same_key_replay(client, monkeypatch):
    resources, task_id, package_id = await _confirmed_context(
        client,
        suffix="qa-script-contract",
        phone="13900000181",
    )
    other = await register_user(client, "13900000182", nickname="QA Script Other")
    other_task = await _create_task_only(client, resources, key="qa-script-other-task")
    exact_content = {
        "title": " QA逐字标题 ",
        "body_sections": [" QA第一段逐字旁白 ", "QA第二段逐字旁白"],
    }
    async with SessionLocal() as db:
        package = await db.get(MarketingContentPackage, package_id)
        assert package is not None
        package.content_json = deepcopy(exact_content)
        await db.commit()

    url = _url(task_id, package_id)
    rows_before_contract = await _all_table_rows()
    unauthenticated = await client.post(
        url,
        json={},
        headers={"Idempotency-Key": "qa-script-no-auth"},
    )
    missing_body = await client.post(
        url,
        headers={**resources["headers"], "Idempotency-Key": "qa-script-no-body"},
    )
    missing_key = await client.post(url, json={}, headers=resources["headers"])
    forged = await client.post(
        url,
        json={
            "agent_id": resources["agent_id"],
            "topic_id": resources["topic_id"],
            "script_id": 99,
            "status": "confirmed",
            "publish_now": True,
        },
        headers={**resources["headers"], "Idempotency-Key": "qa-script-forged"},
    )
    cross_agent = await client.post(
        url,
        json={},
        headers={
            "Authorization": f"Bearer {other['access_token']}",
            "Idempotency-Key": "qa-script-cross-agent",
        },
    )
    cross_task = await client.post(
        _url(other_task["id"], package_id),
        json={},
        headers={**resources["headers"], "Idempotency-Key": "qa-script-cross-task"},
    )
    missing_package = await client.post(
        _url(task_id, package_id + 999_999),
        json={},
        headers={**resources["headers"], "Idempotency-Key": "qa-script-missing-package"},
    )
    assert [
        unauthenticated.status_code,
        missing_body.status_code,
        missing_key.status_code,
        forged.status_code,
        cross_agent.status_code,
        cross_task.status_code,
        missing_package.status_code,
    ] == [401, 422, 422, 422, 404, 404, 404]
    assert await _all_table_rows() == rows_before_contract

    def forbidden_external_call(*_args, **_kwargs):
        raise AssertionError("script draft handoff reached a forbidden external path")

    monkeypatch.setattr(llm_service, "get_llm_provider", forbidden_external_call)
    monkeypatch.setattr(task_dispatch, "dispatch_video", forbidden_external_call)
    counts_before = await _all_table_row_counts()
    rows_before = await _all_table_rows()
    headers = {**resources["headers"], "Idempotency-Key": "qa-script-success"}
    first = await client.post(url, json={}, headers=headers)
    assert first.status_code == 200, first.text
    body = first.json()
    assert set(body) == {
        "handoff_state",
        "persisted",
        "requires_script_plan",
        "video_task_created",
        "queued",
        "generated",
        "package_id",
        "package_version",
        "task_id",
        "topic_id",
        "matrix_identity_version_id",
        "script_id",
        "script_status",
    }
    assert body | {"script_id": 0} == {
        "handoff_state": "script_draft_ready",
        "persisted": True,
        "requires_script_plan": True,
        "video_task_created": False,
        "queued": False,
        "generated": False,
        "package_id": package_id,
        "package_version": 1,
        "task_id": task_id,
        "topic_id": resources["topic_id"],
        "matrix_identity_version_id": resources["identity_version_id"],
        "script_id": 0,
        "script_status": "draft",
    }
    rows_after_first = await _all_table_rows()
    replay = await client.post(url, json={}, headers=headers)
    assert replay.status_code == 200
    assert replay.json() == body
    assert await _all_table_rows() == rows_after_first

    counts_after = await _all_table_row_counts()
    assert counts_after["conversations"] == counts_before["conversations"] + 1
    assert counts_after["scripts"] == counts_before["scripts"] + 1
    assert counts_after["content_idempotency_records"] == (
        counts_before["content_idempotency_records"] + 1
    )
    assert counts_after["marketing_content_packages"] == counts_before["marketing_content_packages"]
    assert counts_after["video_tasks"] == counts_before["video_tasks"]
    assert (
        rows_after_first[ContentCitation.__tablename__]
        == rows_before[ContentCitation.__tablename__]
    )
    async with SessionLocal() as db:
        script = await db.get(Script, body["script_id"])
        package = await db.get(MarketingContentPackage, package_id)
        assert script is not None
        assert package is not None
        conversation = await db.get(Conversation, script.conversation_id)
        assert conversation is not None
        plan = ScriptPlan.model_validate(script.content_json)
        assert script.title == exact_content["title"]
        assert plan.title == exact_content["title"]
        assert [scene.narration for scene in plan.scenes] == exact_content["body_sections"]
        assert len(plan.scenes) == len(exact_content["body_sections"])
        assert all(scene.visual_description == "待补充" for scene in plan.scenes)
        assert plan.bgm_suggestion == "待选择"
        assert plan.target_platform == "wechat"
        assert conversation.current_script_id == script.id
        assert package.script_id == script.id
        linked_count = int(
            await db.scalar(
                select(func.count(MarketingContentPackage.id)).where(
                    MarketingContentPackage.script_id == script.id
                )
            )
            or 0
        )
        assert linked_count == 1
        assert int(await db.scalar(select(func.count(VideoTask.id))) or 0) == 0


async def test_different_keys_converge_to_one_conversation_script_and_package_link(client):
    resources, task_id, package_id = await _confirmed_context(
        client,
        suffix="qa-script-race",
        phone="13900000183",
    )
    counts_before = await _all_table_row_counts()

    responses = await asyncio.gather(
        client.post(
            _url(task_id, package_id),
            json={},
            headers={**resources["headers"], "Idempotency-Key": "qa-script-race-a"},
        ),
        client.post(
            _url(task_id, package_id),
            json={},
            headers={**resources["headers"], "Idempotency-Key": "qa-script-race-b"},
        ),
    )

    assert [response.status_code for response in responses] == [200, 200]
    assert responses[0].json()["script_id"] == responses[1].json()["script_id"]
    script_id = responses[0].json()["script_id"]
    counts_after = await _all_table_row_counts()
    assert counts_after["conversations"] == counts_before["conversations"] + 1
    assert counts_after["scripts"] == counts_before["scripts"] + 1
    assert counts_after["content_idempotency_records"] == (
        counts_before["content_idempotency_records"] + 2
    )
    assert counts_after["video_tasks"] == counts_before["video_tasks"]
    async with SessionLocal() as db:
        assert (
            int(
                await db.scalar(
                    select(func.count(MarketingContentPackage.id)).where(
                        MarketingContentPackage.script_id == script_id
                    )
                )
                or 0
            )
            == 1
        )
        assert (
            int(
                await db.scalar(
                    select(func.count(Conversation.id)).where(
                        Conversation.current_script_id == script_id
                    )
                )
                or 0
            )
            == 1
        )


@pytest.mark.parametrize(
    "corruption",
    ["script_plan", "conversation", "reverse_package", "citation", "topic_owner"],
)
async def test_corrupt_persisted_chain_fails_closed_without_new_rows(client, corruption):
    ordinal = {
        "script_plan": 184,
        "conversation": 185,
        "reverse_package": 186,
        "citation": 187,
        "topic_owner": 188,
    }[corruption]
    resources, task_id, package_id = await _confirmed_context(
        client,
        suffix=f"qa-script-corrupt-{corruption}",
        phone=f"13900000{ordinal}",
    )
    created = await client.post(
        _url(task_id, package_id),
        json={},
        headers={
            **resources["headers"],
            "Idempotency-Key": f"qa-script-corrupt-create-{corruption}",
        },
    )
    assert created.status_code == 200, created.text
    script_id = created.json()["script_id"]

    if corruption == "reverse_package":
        _, _, second_package_id = await _confirmed_context(
            client,
            suffix="qa-script-corrupt-reverse-second",
            phone="13900000189",
        )
    else:
        second_package_id = None
    if corruption == "topic_owner":
        foreign = await register_user(client, "13900000190", nickname="QA Foreign Topic")
    else:
        foreign = None

    async with SessionLocal() as db:
        script = await db.get(Script, script_id)
        assert script is not None
        if corruption == "script_plan":
            script.content_json = {"title": "broken"}
        elif corruption == "conversation":
            conversation = await db.get(Conversation, script.conversation_id)
            assert conversation is not None
            conversation.current_script_id = None
        elif corruption == "reverse_package":
            second_package = await db.get(MarketingContentPackage, second_package_id)
            assert second_package is not None
            second_package.script_id = script_id
        elif corruption == "citation":
            citation = await db.scalar(
                select(ContentCitation).where(ContentCitation.package_id == package_id)
            )
            assert citation is not None
            citation.knowledge_base_revision += 1
        elif corruption == "topic_owner":
            topic = await db.get(Topic, resources["topic_id"])
            assert topic is not None
            topic.agent_id = foreign["user"]["id"]
        await db.commit()

    rows_before = await _all_table_rows()
    response = await client.post(
        _url(task_id, package_id),
        json={},
        headers={
            **resources["headers"],
            "Idempotency-Key": f"qa-script-corrupt-recheck-{corruption}",
        },
    )

    rows_after = await _all_table_rows()
    row_deltas = {
        table: len(rows_after[table]) - len(before_rows)
        for table, before_rows in rows_before.items()
        if len(rows_after[table]) != len(before_rows)
    }
    assert response.status_code == 409 and rows_after == rows_before, {
        "corruption": corruption,
        "status": response.status_code,
        "body": response.text,
        "row_deltas": row_deltas,
    }


async def test_existing_confirmed_script_returns_confirmed_state_without_video_task(client):
    resources, task_id, package_id = await _confirmed_context(
        client,
        suffix="qa-script-confirmed",
        phone="13900000191",
    )
    created = await client.post(
        _url(task_id, package_id),
        json={},
        headers={**resources["headers"], "Idempotency-Key": "qa-script-confirmed-create"},
    )
    assert created.status_code == 200, created.text
    script_id = created.json()["script_id"]
    async with SessionLocal() as db:
        script = await db.get(Script, script_id)
        assert script is not None
        script.status = "confirmed"
        await db.commit()
    counts_before = await _all_table_row_counts()

    response = await client.post(
        _url(task_id, package_id),
        json={},
        headers={**resources["headers"], "Idempotency-Key": "qa-script-confirmed-read"},
    )

    assert response.status_code == 200, response.text
    assert response.json()["script_id"] == script_id
    assert response.json()["script_status"] == "confirmed"
    assert response.json()["handoff_state"] == "script_confirmed_ready"
    assert response.json()["requires_script_plan"] is False
    assert response.json()["video_task_created"] is False
    counts_after = await _all_table_row_counts()
    assert counts_after["conversations"] == counts_before["conversations"]
    assert counts_after["scripts"] == counts_before["scripts"]
    assert counts_after["marketing_content_packages"] == counts_before["marketing_content_packages"]
    assert counts_after["content_idempotency_records"] == (
        counts_before["content_idempotency_records"] + 1
    )
    assert counts_after["video_tasks"] == counts_before["video_tasks"] == 0
