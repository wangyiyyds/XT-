from copy import deepcopy
from datetime import datetime, timezone

import pytest


PACKAGE = {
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
        "title": " 已确认标题 ",
        "body_sections": [" 第一段原文 ", "第二段原文"],
    },
}
TASK = {"id": 12, "agent_id": 7, "topic_id": 19}
IDENTITY = {"id": 5, "agent_id": 7, "platform": "wechat"}


def _build(**changes):
    from app.services.matrix_script_draft_handoff import build_script_draft_plan

    arguments = {
        "package": PACKAGE,
        "task": TASK,
        "identity": IDENTITY,
        "authenticated_agent_id": 7,
        **changes,
    }
    return build_script_draft_plan(**arguments)


def test_draft_plan_preserves_exact_content_and_derives_deterministic_placeholders():
    original_package = deepcopy(PACKAGE)

    first = _build()
    replay = _build()

    assert first.model_dump() == replay.model_dump()
    assert first.title == " 已确认标题 "
    assert first.target_platform == "wechat"
    assert [scene.narration for scene in first.scenes] == [" 第一段原文 ", "第二段原文"]
    assert [scene.index for scene in first.scenes] == [1, 2]
    assert all(scene.visual_description == "待补充" for scene in first.scenes)
    assert all(scene.text_overlay == "" for scene in first.scenes)
    assert first.bgm_suggestion == "待选择"
    assert first.hashtags == []
    assert 15 <= first.total_duration <= 80
    assert sum(scene.duration for scene in first.scenes) == first.total_duration
    assert PACKAGE == original_package


@pytest.mark.parametrize(
    "client_field",
    [
        "title",
        "body_sections",
        "topic_id",
        "script_id",
        "agent_id",
        "platform",
        "status",
        "visual_description",
        "bgm_suggestion",
        "video_provider",
        "paid_confirmed",
        "publish_now",
    ],
)
def test_client_business_fields_are_rejected(client_field):
    from app.services.matrix_script_draft_handoff import ScriptDraftHandoffViolation

    with pytest.raises(ScriptDraftHandoffViolation) as error:
        _build(**{client_field: "forged"})

    assert error.value.code == "SCRIPT_DRAFT_CLIENT_FIELDS_FORBIDDEN"


@pytest.mark.parametrize(
    ("changes", "expected_code"),
    [
        ({"task": {**TASK, "topic_id": None}}, "VIDEO_HANDOFF_TOPIC_INVALID"),
        (
            {"identity": {**IDENTITY, "platform": "unbound"}},
            "SCRIPT_DRAFT_IDENTITY_INVALID",
        ),
        (
            {"package": {**PACKAGE, "status": "ready_for_review"}},
            "VIDEO_HANDOFF_PACKAGE_NOT_CONFIRMED",
        ),
        (
            {"package": {**PACKAGE, "parent_chain": []}},
            "VIDEO_HANDOFF_PARENT_CHAIN_INVALID",
        ),
        (
            {"package": {**PACKAGE, "content_json": {"title": "", "body_sections": ["正文"]}}},
            "VIDEO_HANDOFF_CONTENT_INVALID",
        ),
        (
            {
                "package": {
                    **PACKAGE,
                    "content_json": {"title": "标题", "body_sections": ["x" * 3001]},
                }
            },
            "SCRIPT_DRAFT_PLAN_INVALID",
        ),
        (
            {
                "package": {
                    **PACKAGE,
                    "content_json": {"title": "标题", "body_sections": ["正文"] * 61},
                }
            },
            "SCRIPT_DRAFT_PLAN_INVALID",
        ),
    ],
)
def test_invalid_frozen_facts_fail_closed(changes, expected_code):
    from app.services.matrix_script_draft_handoff import ScriptDraftHandoffViolation

    with pytest.raises(ScriptDraftHandoffViolation) as error:
        _build(**changes)

    assert error.value.code == expected_code


def test_existing_script_link_requires_server_verification():
    from app.services.matrix_script_draft_handoff import ScriptDraftHandoffViolation

    with pytest.raises(ScriptDraftHandoffViolation) as error:
        _build(package={**PACKAGE, "script_id": 88})

    assert error.value.code == "VIDEO_HANDOFF_SCRIPT_LINK_REQUIRES_VERIFICATION"
