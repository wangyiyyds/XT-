"""Pure handoff intent from a confirmed matrix package to script planning."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class VideoHandoffIntent:
    package_id: int
    task_id: int
    topic_id: int
    matrix_identity_version_id: int
    title: str
    body_sections: tuple[str, ...]
    requires_script_plan: bool = True


class VideoHandoffViolation(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _positive_int(facts: Mapping[str, Any], field: str, code: str) -> int:
    value = facts.get(field)
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise VideoHandoffViolation(code, f"A positive {field} fact is required.")
    return value


def _validate_parent_chain(
    package: Mapping[str, Any],
    *,
    package_id: int,
    task_id: int,
    agent_id: int,
    identity_version_id: int,
) -> None:
    version = package.get("version")
    parent_id = package.get("parent_package_id")
    chain = package.get("parent_chain")
    invalid = VideoHandoffViolation(
        "VIDEO_HANDOFF_PARENT_CHAIN_INVALID",
        "Package parent chain is incomplete or inconsistent.",
    )
    if (
        not isinstance(version, int)
        or isinstance(version, bool)
        or version < 1
        or (
            parent_id is not None
            and (not isinstance(parent_id, int) or isinstance(parent_id, bool) or parent_id < 1)
        )
        or not isinstance(chain, Sequence)
        or isinstance(chain, (str, bytes, bytearray))
    ):
        raise invalid

    child_version = version
    seen_ids = {package_id}
    for parent in chain:
        if not isinstance(parent, Mapping) or parent_id is None:
            raise invalid
        parent_version = parent.get("version")
        next_parent_id = parent.get("parent_package_id")
        parent_fact_values = (
            parent.get("id"),
            parent.get("task_id"),
            parent.get("agent_id"),
            parent.get("matrix_identity_version_id"),
        )
        if (
            any(
                not isinstance(value, int) or isinstance(value, bool) or value < 1
                for value in parent_fact_values
            )
            or parent.get("id") != parent_id
            or parent_id in seen_ids
            or parent.get("task_id") != task_id
            or parent.get("agent_id") != agent_id
            or parent.get("matrix_identity_version_id") != identity_version_id
            or not isinstance(parent_version, int)
            or isinstance(parent_version, bool)
            or parent_version < 1
            or parent_version >= child_version
            or (
                next_parent_id is not None
                and (
                    not isinstance(next_parent_id, int)
                    or isinstance(next_parent_id, bool)
                    or next_parent_id < 1
                )
            )
        ):
            raise invalid
        seen_ids.add(parent_id)
        parent_id = next_parent_id
        child_version = parent_version
    if parent_id is not None:
        raise invalid


def build_video_handoff_intent(
    *,
    package: Mapping[str, Any],
    task: Mapping[str, Any],
    authenticated_agent_id: int,
    **client_fields: Any,
) -> VideoHandoffIntent:
    """Validate frozen server facts without creating a Script or VideoTask."""
    if client_fields:
        raise VideoHandoffViolation(
            "VIDEO_HANDOFF_CLIENT_FIELDS_FORBIDDEN",
            "Video handoff accepts server-loaded package and task facts only.",
        )
    if not isinstance(authenticated_agent_id, int) or isinstance(authenticated_agent_id, bool):
        raise VideoHandoffViolation(
            "VIDEO_HANDOFF_OWNERSHIP_INVALID",
            "Authenticated agent fact is invalid.",
        )

    package_id = _positive_int(package, "id", "VIDEO_HANDOFF_PACKAGE_INVALID")
    package_task_id = _positive_int(package, "task_id", "VIDEO_HANDOFF_PACKAGE_INVALID")
    task_id = _positive_int(task, "id", "VIDEO_HANDOFF_TASK_INVALID")
    identity_version_id = _positive_int(
        package,
        "matrix_identity_version_id",
        "VIDEO_HANDOFF_IDENTITY_INVALID",
    )
    package_agent_id = _positive_int(package, "agent_id", "VIDEO_HANDOFF_OWNERSHIP_INVALID")
    task_agent_id = _positive_int(task, "agent_id", "VIDEO_HANDOFF_OWNERSHIP_INVALID")
    identity_agent_id = _positive_int(
        package,
        "matrix_identity_agent_id",
        "VIDEO_HANDOFF_OWNERSHIP_INVALID",
    )
    if {
        package_agent_id,
        task_agent_id,
        identity_agent_id,
    } != {authenticated_agent_id}:
        raise VideoHandoffViolation(
            "VIDEO_HANDOFF_OWNERSHIP_INVALID",
            "Package, task, and identity must belong to the authenticated agent.",
        )
    if package_task_id != task_id:
        raise VideoHandoffViolation(
            "VIDEO_HANDOFF_TASK_MISMATCH",
            "Package and task facts do not match.",
        )
    _validate_parent_chain(
        package,
        package_id=package_id,
        task_id=task_id,
        agent_id=authenticated_agent_id,
        identity_version_id=identity_version_id,
    )
    if package.get("status") != "confirmed" or not isinstance(
        package.get("confirmed_at"), datetime
    ):
        raise VideoHandoffViolation(
            "VIDEO_HANDOFF_PACKAGE_NOT_CONFIRMED",
            "Package must be confirmed with a confirmation timestamp.",
        )
    if package.get("script_id") is not None:
        raise VideoHandoffViolation(
            "VIDEO_HANDOFF_SCRIPT_LINK_REQUIRES_VERIFICATION",
            "An existing script link must be verified by the shared service.",
        )

    topic_id = _positive_int(task, "topic_id", "VIDEO_HANDOFF_TOPIC_INVALID")
    content = package.get("content_json")
    if not isinstance(content, Mapping) or set(content) != {"title", "body_sections"}:
        raise VideoHandoffViolation(
            "VIDEO_HANDOFF_CONTENT_INVALID",
            "Frozen content must contain only title and body_sections.",
        )
    title = content.get("title")
    sections = content.get("body_sections")
    if not isinstance(title, str) or not title.strip() or len(title.strip()) > 200:
        raise VideoHandoffViolation("VIDEO_HANDOFF_CONTENT_INVALID", "Frozen title is invalid.")
    if (
        not isinstance(sections, Sequence)
        or isinstance(sections, (str, bytes, bytearray))
        or not sections
        or any(not isinstance(section, str) or not section.strip() for section in sections)
    ):
        raise VideoHandoffViolation(
            "VIDEO_HANDOFF_CONTENT_INVALID",
            "Frozen body sections are invalid.",
        )

    return VideoHandoffIntent(
        package_id=package_id,
        task_id=task_id,
        topic_id=topic_id,
        matrix_identity_version_id=identity_version_id,
        title=title.strip(),
        body_sections=tuple(section.strip() for section in sections),
    )
