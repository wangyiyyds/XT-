from __future__ import annotations

from typing import Any

from app.schemas import PersonaDraftRequest


def _clean_items(values: list[str]) -> list[str]:
    return [item.strip() for item in values if item.strip()]


def persona_checklist(payload: PersonaDraftRequest) -> dict[str, bool]:
    return {
        "identity_ready": bool(_clean_items(payload.positioning.identity_labels)),
        "expertise_ready": bool(payload.positioning.expertise.strip()),
        "audience_ready": bool(payload.positioning.audience.strip()),
    }


def compile_persona(payload: PersonaDraftRequest) -> str:
    positioning = payload.positioning
    local = payload.local_trust

    identity = "、".join(_clean_items(positioning.identity_labels)) or payload.name.strip()
    opening = f"我是{identity}"
    if positioning.experience_years is not None:
        opening += f"，拥有{positioning.experience_years}年从业经验"
    if positioning.expertise.strip():
        opening += f"，专长是{positioning.expertise.strip()}"
    if positioning.audience.strip():
        opening += f"，主要服务{positioning.audience.strip()}"
    if local.city.strip():
        opening += f"，服务地区为{local.city.strip()}"
    else:
        opening += "，服务范围为全国或线上"

    return "\n".join(
        [
            f"角色名称：{payload.name.strip()}",
            "角色详细说明：",
            opening.rstrip("。") + "。",
        ]
    )


def persona_snapshot(payload: PersonaDraftRequest) -> dict[str, Any]:
    return {
        "name": payload.name.strip(),
        "onboarding_step": payload.onboarding_step,
        "positioning": payload.positioning.model_dump(),
        "proof": payload.proof.model_dump(),
        "story": payload.story.model_dump(),
        "voice": payload.voice.model_dump(),
        "local_trust": payload.local_trust.model_dump(),
        "values": payload.values.model_dump(),
    }
