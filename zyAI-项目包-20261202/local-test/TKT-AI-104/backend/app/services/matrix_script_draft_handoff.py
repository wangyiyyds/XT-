"""Pure mapping from confirmed package facts to an explicit draft ScriptPlan."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError

from app.schemas import ScriptPlan, ScriptScene
from app.services.matrix_video_handoff import (
    VideoHandoffViolation,
    build_video_handoff_intent,
)


class ScriptDraftHandoffViolation(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ScriptDraftHandoffResult:
    package_id: int
    package_version: int
    task_id: int
    topic_id: int
    matrix_identity_version_id: int
    script_id: int
    script_status: str
    handoff_state: str
    requires_script_plan: bool


def build_script_draft_plan(
    *,
    package: Mapping[str, Any],
    task: Mapping[str, Any],
    identity: Mapping[str, Any],
    authenticated_agent_id: int,
    **client_fields: Any,
) -> ScriptPlan:
    if client_fields:
        raise ScriptDraftHandoffViolation(
            "SCRIPT_DRAFT_CLIENT_FIELDS_FORBIDDEN",
            "Script draft handoff accepts server-loaded facts only.",
        )
    try:
        intent = build_video_handoff_intent(
            package=package,
            task=task,
            authenticated_agent_id=authenticated_agent_id,
        )
    except VideoHandoffViolation as exc:
        raise ScriptDraftHandoffViolation(exc.code, str(exc)) from exc

    platform = identity.get("platform") if isinstance(identity, Mapping) else None
    if (
        not isinstance(identity, Mapping)
        or identity.get("id") != intent.matrix_identity_version_id
        or identity.get("agent_id") != authenticated_agent_id
        or platform not in {"douyin", "kuaishou", "wechat"}
    ):
        raise ScriptDraftHandoffViolation(
            "SCRIPT_DRAFT_IDENTITY_INVALID",
            "The frozen identity does not support script planning.",
        )

    content = package["content_json"]
    title = content["title"]
    body_sections = content["body_sections"]
    scene_count = len(body_sections)
    total_duration = min(80, max(15, scene_count * 5))
    base_duration, longer_scene_count = divmod(total_duration, scene_count)
    try:
        return ScriptPlan(
            title=title,
            total_duration=total_duration,
            target_platform=platform,
            scenes=[
                ScriptScene(
                    index=index,
                    duration=base_duration + (index <= longer_scene_count),
                    narration=narration,
                    visual_description="待补充",
                    text_overlay="",
                )
                for index, narration in enumerate(body_sections, 1)
            ],
            bgm_suggestion="待选择",
            hashtags=[],
        )
    except (TypeError, ValidationError) as exc:
        raise ScriptDraftHandoffViolation(
            "SCRIPT_DRAFT_PLAN_INVALID",
            "Frozen content cannot form a valid draft ScriptPlan.",
        ) from exc
