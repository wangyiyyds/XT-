from __future__ import annotations

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from app.dependencies import CurrentAgent, DatabaseSession
from app.models import AgentPersona, AgentPersonaVersion, utc_now
from app.schemas import (
    PersonaDraftRequest,
    PersonaPreviewResponse,
    PersonaResponse,
    PersonaVersionResponse,
)
from app.services.personas import compile_persona, persona_checklist, persona_snapshot


router = APIRouter(prefix="/personas", tags=["personas"])


def _default_payload(persona: AgentPersona) -> PersonaDraftRequest:
    return PersonaDraftRequest(
        name=persona.name,
        onboarding_step=persona.onboarding_step,
        positioning=persona.positioning_json,
        proof=persona.proof_json,
        story=persona.story_json,
        voice=persona.voice_json,
        local_trust=persona.local_trust_json,
        values=persona.values_json,
    )


async def _get_or_create_persona(
    db: DatabaseSession,
    current_agent: CurrentAgent,
) -> AgentPersona:
    persona = await db.scalar(
        select(AgentPersona).where(AgentPersona.agent_id == current_agent.id)
    )
    if persona is not None:
        return persona
    persona = AgentPersona(
        agent_id=current_agent.id,
        name=current_agent.role_title.strip() or "我的创作角色",
        positioning_json={
            "identity_labels": [current_agent.role_title]
            if current_agent.role_title.strip()
            else [],
            "expertise": "",
            "experience_years": None,
            "audience": "",
        },
        proof_json={
            "industry_experience": "",
            "service_count": None,
            "achievement": "",
            "interview_count": None,
            "title": "",
            "confirmed": False,
        },
        story_json={
            "user_story": "",
            "related_difficulty": "",
            "motivation": "",
            "mission": "",
        },
        voice_json={
            "catchphrases": [],
            "tone": "",
            "habits": "",
            "forbidden_expressions": [],
            "relationship": "",
        },
        local_trust_json={
            "city": "",
            "local_years": None,
            "local_cases": "",
            "local_topics": "",
            "common_questions": "",
        },
        values_json={
            "principles": "",
            "forbidden_claims": [],
            "promise_policy": "",
            "memorable_sentence": "",
        },
        compiled_description="",
        onboarding_step=1,
    )
    db.add(persona)
    await db.commit()
    await db.refresh(persona)
    return persona


def _apply_payload(persona: AgentPersona, payload: PersonaDraftRequest) -> None:
    persona.name = payload.name.strip()
    persona.onboarding_step = payload.onboarding_step
    persona.positioning_json = payload.positioning.model_dump()
    persona.proof_json = payload.proof.model_dump()
    persona.story_json = payload.story.model_dump()
    persona.voice_json = payload.voice.model_dump()
    persona.local_trust_json = payload.local_trust.model_dump()
    persona.values_json = payload.values.model_dump()
    persona.compiled_description = compile_persona(payload)


@router.get("/me", response_model=PersonaResponse)
async def get_my_persona(
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> AgentPersona:
    return await _get_or_create_persona(db, current_agent)


@router.put("/me/draft", response_model=PersonaResponse)
async def save_my_persona_draft(
    payload: PersonaDraftRequest,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> AgentPersona:
    persona = await _get_or_create_persona(db, current_agent)
    _apply_payload(persona, payload)
    persona.status = "draft"
    await db.commit()
    await db.refresh(persona)
    return persona


@router.post("/me/preview", response_model=PersonaPreviewResponse)
async def preview_my_persona(
    payload: PersonaDraftRequest,
    current_agent: CurrentAgent,
) -> PersonaPreviewResponse:
    del current_agent
    return PersonaPreviewResponse(
        compiled_description=compile_persona(payload),
        checklist=persona_checklist(payload),
    )


@router.post("/me/activate", response_model=PersonaResponse)
async def activate_my_persona(
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> AgentPersona:
    persona = await _get_or_create_persona(db, current_agent)
    payload = _default_payload(persona).model_copy(update={"onboarding_step": 7})
    checklist = persona_checklist(payload)
    missing = [key for key, ready in checklist.items() if not ready]
    if missing:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"message": "人设信息尚未完成，不能启用", "missing": missing},
        )

    now = utc_now()
    compiled = compile_persona(payload)
    persona.version += 1
    persona.status = "active"
    persona.onboarding_step = 7
    persona.compiled_description = compiled
    persona.activated_at = now
    db.add(
        AgentPersonaVersion(
            persona_id=persona.id,
            agent_id=current_agent.id,
            version=persona.version,
            snapshot_json=persona_snapshot(payload),
            compiled_description=compiled,
            created_by_agent_id=current_agent.id,
        )
    )
    current_agent.role_key = "custom"
    current_agent.role_title = persona.name
    current_agent.role_description = compiled
    current_agent.persona_completed_at = now
    await db.commit()
    await db.refresh(persona)
    return persona


@router.get("/me/versions", response_model=list[PersonaVersionResponse])
async def list_my_persona_versions(
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> list[AgentPersonaVersion]:
    return list(
        (
            await db.scalars(
                select(AgentPersonaVersion)
                .where(AgentPersonaVersion.agent_id == current_agent.id)
                .order_by(AgentPersonaVersion.version.desc())
            )
        ).all()
    )


@router.post("/me/versions/{version_id}/restore", response_model=PersonaResponse)
async def restore_my_persona_version(
    version_id: int,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> AgentPersona:
    version = await db.scalar(
        select(AgentPersonaVersion).where(
            AgentPersonaVersion.id == version_id,
            AgentPersonaVersion.agent_id == current_agent.id,
        )
    )
    if version is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="人设版本不存在")
    payload = PersonaDraftRequest.model_validate(version.snapshot_json)
    persona = await _get_or_create_persona(db, current_agent)
    _apply_payload(persona, payload)
    now = utc_now()
    persona.version += 1
    persona.status = "active"
    persona.onboarding_step = 7
    persona.activated_at = now
    db.add(
        AgentPersonaVersion(
            persona_id=persona.id,
            agent_id=current_agent.id,
            version=persona.version,
            snapshot_json=persona_snapshot(payload),
            compiled_description=persona.compiled_description,
            created_by_agent_id=current_agent.id,
        )
    )
    current_agent.role_key = "custom"
    current_agent.role_title = persona.name
    current_agent.role_description = persona.compiled_description
    current_agent.persona_completed_at = now
    await db.commit()
    await db.refresh(persona)
    return persona
