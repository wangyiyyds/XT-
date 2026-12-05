from copy import deepcopy
from datetime import datetime, timezone

import pytest

from app.services.matrix_video_handoff import (
    VideoHandoffViolation,
    build_video_handoff_intent,
)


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
    "confirmed_at": datetime(2026, 8, 1, tzinfo=timezone.utc),
    "script_id": None,
    "content_json": {
        "title": "已确认口播",
        "body_sections": ["第一段", "第二段"],
    },
}
TASK = {"id": 12, "agent_id": 7, "topic_id": 19}


def test_confirmed_package_creates_only_script_plan_handoff_intent():
    original_package = deepcopy(PACKAGE)
    original_task = deepcopy(TASK)

    intent = build_video_handoff_intent(
        package=PACKAGE,
        task=TASK,
        authenticated_agent_id=7,
    )

    assert intent.package_id == 31
    assert intent.task_id == 12
    assert intent.topic_id == 19
    assert intent.matrix_identity_version_id == 5
    assert intent.title == "已确认口播"
    assert intent.body_sections == ("第一段", "第二段")
    assert intent.requires_script_plan is True
    assert PACKAGE == original_package
    assert TASK == original_task
    assert not hasattr(intent, "scenes")
    assert not hasattr(intent, "citations")


@pytest.mark.parametrize(
    "package_update",
    [
        {"status": "draft"},
        {"status": "confirmed", "confirmed_at": None},
    ],
)
def test_unconfirmed_package_is_rejected(package_update):
    with pytest.raises(VideoHandoffViolation) as error:
        build_video_handoff_intent(
            package={**PACKAGE, **package_update},
            task=TASK,
            authenticated_agent_id=7,
        )

    assert error.value.code == "VIDEO_HANDOFF_PACKAGE_NOT_CONFIRMED"


@pytest.mark.parametrize(
    ("package_update", "task_update"),
    [
        ({"agent_id": 8}, {}),
        ({"matrix_identity_agent_id": 8}, {}),
        ({}, {"agent_id": 8}),
    ],
)
def test_cross_agent_package_task_or_identity_is_rejected(package_update, task_update):
    with pytest.raises(VideoHandoffViolation) as error:
        build_video_handoff_intent(
            package={**PACKAGE, **package_update},
            task={**TASK, **task_update},
            authenticated_agent_id=7,
        )

    assert error.value.code == "VIDEO_HANDOFF_OWNERSHIP_INVALID"


def test_package_task_mismatch_is_rejected():
    with pytest.raises(VideoHandoffViolation) as error:
        build_video_handoff_intent(
            package={**PACKAGE, "task_id": 99},
            task=TASK,
            authenticated_agent_id=7,
        )

    assert error.value.code == "VIDEO_HANDOFF_TASK_MISMATCH"


@pytest.mark.parametrize(
    "parent_chain",
    [
        [],
        [
            {
                "id": 20,
                "task_id": 12,
                "agent_id": 8,
                "matrix_identity_version_id": 5,
                "parent_package_id": None,
                "version": 1,
            }
        ],
        [
            {
                "id": 20,
                "task_id": 12,
                "agent_id": 7,
                "matrix_identity_version_id": 5,
                "parent_package_id": 20,
                "version": 1,
            }
        ],
    ],
)
def test_missing_cross_agent_or_cyclic_parent_chain_is_rejected(parent_chain):
    with pytest.raises(VideoHandoffViolation) as error:
        build_video_handoff_intent(
            package={**PACKAGE, "parent_chain": parent_chain},
            task=TASK,
            authenticated_agent_id=7,
        )

    assert error.value.code == "VIDEO_HANDOFF_PARENT_CHAIN_INVALID"


def test_repeated_parent_id_with_forged_versions_is_rejected():
    parent_chain = [
        {**PACKAGE["parent_chain"][0], "parent_package_id": 20, "version": 2},
        {**PACKAGE["parent_chain"][0], "version": 1},
    ]

    with pytest.raises(VideoHandoffViolation) as error:
        build_video_handoff_intent(
            package={**PACKAGE, "version": 3, "parent_chain": parent_chain},
            task=TASK,
            authenticated_agent_id=7,
        )

    assert error.value.code == "VIDEO_HANDOFF_PARENT_CHAIN_INVALID"


def test_package_cannot_name_itself_as_a_root_parent():
    parent = {
        **PACKAGE["parent_chain"][0],
        "id": PACKAGE["id"],
        "parent_package_id": None,
    }

    with pytest.raises(VideoHandoffViolation) as error:
        build_video_handoff_intent(
            package={
                **PACKAGE,
                "parent_package_id": PACKAGE["id"],
                "parent_chain": [parent],
            },
            task=TASK,
            authenticated_agent_id=7,
        )

    assert error.value.code == "VIDEO_HANDOFF_PARENT_CHAIN_INVALID"


def test_boolean_parent_owner_fact_is_rejected_for_agent_one():
    parent = {**PACKAGE["parent_chain"][0], "agent_id": True}

    with pytest.raises(VideoHandoffViolation) as error:
        build_video_handoff_intent(
            package={
                **PACKAGE,
                "agent_id": 1,
                "matrix_identity_agent_id": 1,
                "parent_chain": [parent],
            },
            task={**TASK, "agent_id": 1},
            authenticated_agent_id=1,
        )

    assert error.value.code == "VIDEO_HANDOFF_PARENT_CHAIN_INVALID"


def test_missing_topic_is_rejected():
    with pytest.raises(VideoHandoffViolation) as error:
        build_video_handoff_intent(
            package=PACKAGE,
            task={**TASK, "topic_id": None},
            authenticated_agent_id=7,
        )

    assert error.value.code == "VIDEO_HANDOFF_TOPIC_INVALID"


@pytest.mark.parametrize(
    "content_json",
    [
        {},
        {"title": "", "body_sections": ["正文"]},
        {"title": "标题", "body_sections": []},
        {"title": "标题", "body_sections": ["正文"], "citations": []},
        {"title": "标题", "body_sections": "正文"},
    ],
)
def test_empty_or_invalid_frozen_ir_is_rejected(content_json):
    with pytest.raises(VideoHandoffViolation) as error:
        build_video_handoff_intent(
            package={**PACKAGE, "content_json": content_json},
            task=TASK,
            authenticated_agent_id=7,
        )

    assert error.value.code == "VIDEO_HANDOFF_CONTENT_INVALID"


def test_existing_script_link_requires_shared_service_verification():
    with pytest.raises(VideoHandoffViolation) as error:
        build_video_handoff_intent(
            package={**PACKAGE, "script_id": 88},
            task=TASK,
            authenticated_agent_id=7,
        )

    assert error.value.code == "VIDEO_HANDOFF_SCRIPT_LINK_REQUIRES_VERIFICATION"


@pytest.mark.parametrize(
    "client_field",
    [
        "content_json",
        "title",
        "body_sections",
        "script_id",
        "topic_id",
        "conversation_id",
        "agent_id",
        "status",
        "video_provider",
        "voice_type",
        "paid_confirmed",
        "quote_token",
        "publish_now",
        "citations",
        "billing",
    ],
)
def test_all_client_style_fields_are_rejected(client_field):
    with pytest.raises(VideoHandoffViolation) as error:
        build_video_handoff_intent(
            package=PACKAGE,
            task=TASK,
            authenticated_agent_id=7,
            **{client_field: "forbidden"},
        )

    assert error.value.code == "VIDEO_HANDOFF_CLIENT_FIELDS_FORBIDDEN"
