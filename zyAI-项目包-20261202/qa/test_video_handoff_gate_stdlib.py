"""Dependency-free QA gate for the pure VIDEO-HANDOFF service."""

from copy import deepcopy
from datetime import datetime, timezone
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sys


SERVICE = Path(__file__).parents[1] / "backend/app/services/matrix_video_handoff.py"
SPEC = spec_from_file_location("qa_matrix_video_handoff", SERVICE)
assert SPEC and SPEC.loader
MODULE = module_from_spec(SPEC)
sys.modules[SPEC.name] = MODULE
SPEC.loader.exec_module(MODULE)

build = MODULE.build_video_handoff_intent
Violation = MODULE.VideoHandoffViolation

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
    "confirmed_at": datetime(2026, 8, 2, tzinfo=timezone.utc),
    "script_id": None,
    "content_json": {"title": "已确认口播", "body_sections": ["第一段", "第二段"]},
}
TASK = {"id": 12, "agent_id": 7, "topic_id": 19}


def rejected(code, *, package=PACKAGE, task=TASK, agent=7, **client_fields):
    try:
        build(
            package=package,
            task=task,
            authenticated_agent_id=agent,
            **client_fields,
        )
    except Violation as error:
        assert error.code == code, (error.code, code)
    else:
        raise AssertionError(f"expected {code}")


before_package, before_task = deepcopy(PACKAGE), deepcopy(TASK)
first = build(package=PACKAGE, task=TASK, authenticated_agent_id=7)
second = build(package=PACKAGE, task=TASK, authenticated_agent_id=7)
assert first == second
assert first.requires_script_plan is True
assert not hasattr(first, "scenes") and not hasattr(first, "video_task_id")
assert PACKAGE == before_package and TASK == before_task

rejected("VIDEO_HANDOFF_OWNERSHIP_INVALID", package={**PACKAGE, "agent_id": 8})
rejected("VIDEO_HANDOFF_OWNERSHIP_INVALID", package={**PACKAGE, "matrix_identity_agent_id": 8})
rejected("VIDEO_HANDOFF_OWNERSHIP_INVALID", task={**TASK, "agent_id": 8})
rejected("VIDEO_HANDOFF_TASK_MISMATCH", package={**PACKAGE, "task_id": 99})
rejected("VIDEO_HANDOFF_PARENT_CHAIN_INVALID", package={**PACKAGE, "parent_chain": []})
rejected(
    "VIDEO_HANDOFF_PARENT_CHAIN_INVALID",
    package={
        **PACKAGE,
        "parent_package_id": 31,
        "parent_chain": [
            {
                **PACKAGE["parent_chain"][0],
                "id": 31,
                "parent_package_id": None,
            }
        ],
    },
)
rejected("VIDEO_HANDOFF_PACKAGE_NOT_CONFIRMED", package={**PACKAGE, "status": "draft"})
rejected("VIDEO_HANDOFF_SCRIPT_LINK_REQUIRES_VERIFICATION", package={**PACKAGE, "script_id": 1})
rejected("VIDEO_HANDOFF_CLIENT_FIELDS_FORBIDDEN", publish_now=True)
rejected("VIDEO_HANDOFF_CLIENT_FIELDS_FORBIDDEN", paid_confirmed=True)

print("VIDEO-HANDOFF stdlib gate: 12 checks passed")
