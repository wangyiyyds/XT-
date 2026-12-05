"""Pure assembly of platform-neutral matrix content packages."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from app.services.content_marketing_contract import ContentPackageStatus
from app.services.matrix_compliance import (
    HIGH_RISK_PATTERNS,
    ComplianceResult,
    HighRiskClaimType,
    evaluate_compliance,
)
from app.services.matrix_rotation import (
    ROTATION_FIELDS,
    evaluate_rotation,
    normalize_rotation_value,
)


ROTATION_CANDIDATE_FIELDS = frozenset(
    {
        "generation_id",
        "agent_id",
        "task_id",
        "matrix_identity_version_id",
        "topic",
        *ROTATION_FIELDS,
    }
)
ROTATION_HISTORY_FIELDS = frozenset(
    {"agent_id", "task_date", "topic_fingerprint", *ROTATION_FIELDS}
)


class GenerationRotationViolation(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class GeneratedRotationFact:
    generation_id: str
    agent_id: int
    task_id: int
    matrix_identity_version_id: int
    task_date: date
    candidate_ordinal: int
    topic: str
    topic_fingerprint: str
    angle_key: str
    hook_key: str
    cta_key: str
    column_key: str
    case_archetype: str
    title_structure: str
    similarity_score_minor: int
    requires_manual_review: bool
    reason_codes: tuple[str, ...]

    @property
    def persistence_facts(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "agent_id": self.agent_id,
            "matrix_identity_version_id": self.matrix_identity_version_id,
            "task_date": self.task_date,
            "topic_fingerprint": self.topic_fingerprint,
            **{field: getattr(self, field) for field in ROTATION_FIELDS},
            "similarity_score_minor": self.similarity_score_minor,
            "requires_manual_review": self.requires_manual_review,
        }


@dataclass(frozen=True)
class StructuredContentPackage:
    title: str
    body_sections: tuple[str, ...]
    compliance: ComplianceResult
    rotation: GeneratedRotationFact | None = None
    rotation_attempts: tuple[GeneratedRotationFact, ...] = ()

    @property
    def status(self) -> ContentPackageStatus:
        return ContentPackageStatus(self.compliance.status)

    @property
    def actual_citations(self) -> tuple[dict[str, Any], ...]:
        return self.compliance.actual_citations

    @property
    def platform_neutral_ir(self) -> dict[str, Any]:
        return {"title": self.title, "body_sections": list(self.body_sections)}


def _matched_high_risk_claim_types(text: str) -> tuple[HighRiskClaimType, ...]:
    normalized = text.strip().casefold()
    return tuple(
        claim_type
        for claim_type, patterns in HIGH_RISK_PATTERNS.items()
        if any(pattern.casefold() in normalized for pattern in patterns)
    )


def build_structured_content_package(
    *,
    title: str,
    body_sections: Sequence[str],
    claims: Sequence[Mapping[str, Any]] = (),
    claim_evidence: Sequence[Mapping[str, Any]] = (),
    retrieval_fragments: Sequence[Mapping[str, Any]] = (),
    knowledge_selection: Mapping[str, Any] | None = None,
) -> StructuredContentPackage:
    """Normalize content and attach the approved compliance evidence result."""
    normalized_title = title.strip()
    if not normalized_title or len(normalized_title) > 200:
        raise ValueError("Content package title must contain 1 to 200 characters.")
    if isinstance(body_sections, (str, bytes, bytearray)):
        raise ValueError("Content package body must be a sequence of text sections.")
    if any(not isinstance(section, str) for section in body_sections):
        raise ValueError("Content package body sections must be text.")
    normalized_sections = tuple(section.strip() for section in body_sections if section.strip())
    if not normalized_sections:
        raise ValueError("Content package requires at least one non-empty body section.")

    explicit_claims = tuple(claims)
    explicit_claim_descriptors = tuple(
        (text.casefold(), claim_type)
        for text in (str(claim.get("claim_text", "")).strip() for claim in explicit_claims)
        if text
        for claim_type in _matched_high_risk_claim_types(text)
    )
    explicit_claim_keys = {
        str(claim.get("claim_key", "")).strip()
        for claim in explicit_claims
        if str(claim.get("claim_key", "")).strip()
    }
    implicit_claims = []
    used_claim_keys = set(explicit_claim_keys)
    for claim_key, claim_text in (
        ("implicit-title", normalized_title),
        *((f"implicit-body-{index}", text) for index, text in enumerate(normalized_sections, 1)),
    ):
        normalized_claim_text = claim_text.casefold()
        for claim_type in _matched_high_risk_claim_types(claim_text):
            if any(
                explicit_type == claim_type
                and (text in normalized_claim_text or normalized_claim_text in text)
                for text, explicit_type in explicit_claim_descriptors
            ):
                continue
            implicit_key = claim_key
            suffix = 2
            while implicit_key in used_claim_keys:
                implicit_key = f"{claim_key}-{suffix}"
                suffix += 1
            used_claim_keys.add(implicit_key)
            implicit_claims.append(
                {
                    "claim_key": implicit_key,
                    "claim_text": claim_text,
                    "claim_type": claim_type.value,
                }
            )

    compliance = evaluate_compliance(
        claims=(*explicit_claims, *implicit_claims),
        claim_evidence=tuple(
            evidence
            for evidence in claim_evidence
            if str(evidence.get("claim_key", "")).strip() in explicit_claim_keys
        ),
        retrieval_fragments=retrieval_fragments,
        knowledge_selection=knowledge_selection,
    )
    return StructuredContentPackage(
        title=normalized_title,
        body_sections=normalized_sections,
        compliance=compliance,
    )


def _positive_rotation_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _validated_rotation_inputs(
    *,
    authenticated_agent_id: int,
    task_id: int,
    matrix_identity_version_id: int,
    task_date: date,
    content_generation_id: str,
    rotation_candidates: Sequence[Mapping[str, Any]],
    recent_rotation_records: Sequence[Mapping[str, Any]],
) -> tuple[tuple[Mapping[str, Any], ...], tuple[Mapping[str, Any], ...]]:
    if (
        not _positive_rotation_int(authenticated_agent_id)
        or not _positive_rotation_int(task_id)
        or not _positive_rotation_int(matrix_identity_version_id)
        or type(task_date) is not date
        or not isinstance(content_generation_id, str)
        or not content_generation_id.strip()
        or len(content_generation_id.strip()) > 100
        or not isinstance(rotation_candidates, Sequence)
        or isinstance(rotation_candidates, (str, bytes, bytearray))
        or not rotation_candidates
        or not isinstance(recent_rotation_records, Sequence)
        or isinstance(recent_rotation_records, (str, bytes, bytearray))
    ):
        raise GenerationRotationViolation(
            "GENERATION_ROTATION_INPUT_INVALID",
            "Trusted rotation generation inputs are incomplete or invalid.",
        )

    candidates = tuple(rotation_candidates)
    history = tuple(recent_rotation_records)
    if any(
        not isinstance(candidate, Mapping) or set(candidate) != ROTATION_CANDIDATE_FIELDS
        for candidate in candidates
    ) or any(
        not isinstance(record, Mapping) or set(record) != ROTATION_HISTORY_FIELDS
        for record in history
    ):
        raise GenerationRotationViolation(
            "GENERATION_ROTATION_FACTS_INVALID",
            "Rotation candidates and history require the exact frozen server fact set.",
        )
    if any(candidate["agent_id"] != authenticated_agent_id for candidate in candidates) or any(
        record["agent_id"] != authenticated_agent_id for record in history
    ):
        raise GenerationRotationViolation(
            "GENERATION_ROTATION_OWNERSHIP_INVALID",
            "Rotation candidates and history must belong to the authenticated agent.",
        )
    if any(
        not _positive_rotation_int(candidate["agent_id"])
        or candidate["task_id"] != task_id
        or candidate["matrix_identity_version_id"] != matrix_identity_version_id
        or not _positive_rotation_int(candidate["task_id"])
        or not _positive_rotation_int(candidate["matrix_identity_version_id"])
        or not isinstance(candidate["generation_id"], str)
        or not candidate["generation_id"].strip()
        or len(candidate["generation_id"].strip()) > 100
        or any(
            not isinstance(candidate[field], str) or not candidate[field].strip()
            for field in ("topic", *ROTATION_FIELDS)
        )
        for candidate in candidates
    ) or any(
        not _positive_rotation_int(record["agent_id"])
        or type(record["task_date"]) is not date
        or not isinstance(record["topic_fingerprint"], str)
        or any(
            not isinstance(record[field], str) or not record[field].strip()
            for field in ROTATION_FIELDS
        )
        for record in history
    ):
        raise GenerationRotationViolation(
            "GENERATION_ROTATION_FACTS_INVALID",
            "Rotation candidates or history contain invalid typed facts.",
        )
    return candidates, history


def build_rotated_structured_content_package(
    *,
    authenticated_agent_id: int,
    task_id: int,
    matrix_identity_version_id: int,
    task_date: date,
    content_generation_id: str,
    rotation_candidates: Sequence[Mapping[str, Any]],
    recent_rotation_records: Sequence[Mapping[str, Any]],
    title: str,
    body_sections: Sequence[str],
    claims: Sequence[Mapping[str, Any]] = (),
    claim_evidence: Sequence[Mapping[str, Any]] = (),
    retrieval_fragments: Sequence[Mapping[str, Any]] = (),
    knowledge_selection: Mapping[str, Any] | None = None,
) -> StructuredContentPackage:
    """Select a trusted non-repeating candidate and build its pure content package."""
    candidates, history = _validated_rotation_inputs(
        authenticated_agent_id=authenticated_agent_id,
        task_id=task_id,
        matrix_identity_version_id=matrix_identity_version_id,
        task_date=task_date,
        content_generation_id=content_generation_id,
        rotation_candidates=rotation_candidates,
        recent_rotation_records=recent_rotation_records,
    )

    attempts: list[GeneratedRotationFact] = []
    selected: GeneratedRotationFact | None = None
    for ordinal, candidate in enumerate(candidates, 1):
        normalized_candidate = {
            field: normalize_rotation_value(candidate[field])
            for field in ("topic", *ROTATION_FIELDS)
        }
        decision = evaluate_rotation(
            candidate=normalized_candidate,
            task_date=task_date,
            recent_records=history,
        )
        if any(
            code
            in {
                "ROTATION_FACTS_INCOMPLETE",
                "ROTATION_INPUT_INVALID",
                "ROTATION_HISTORY_INCOMPLETE",
            }
            for code in decision.reason_codes
        ):
            raise GenerationRotationViolation(
                "GENERATION_ROTATION_FACTS_INVALID",
                "Rotation evaluation rejected incomplete or malformed server facts.",
            )
        fact = GeneratedRotationFact(
            generation_id=candidate["generation_id"].strip(),
            agent_id=authenticated_agent_id,
            task_id=task_id,
            matrix_identity_version_id=matrix_identity_version_id,
            task_date=task_date,
            candidate_ordinal=ordinal,
            topic=normalized_candidate["topic"],
            topic_fingerprint=decision.topic_fingerprint,
            **{field: normalized_candidate[field] for field in ROTATION_FIELDS},
            similarity_score_minor=decision.similarity_score_minor,
            requires_manual_review=decision.requires_manual_review,
            reason_codes=decision.reason_codes,
        )
        attempts.append(fact)
        if not fact.requires_manual_review:
            selected = fact
            break

    if selected is None:
        raise GenerationRotationViolation(
            "GENERATION_ROTATION_NO_AVAILABLE_CANDIDATE",
            "No generated rotation candidate passed duplicate checks.",
        )
    if selected.generation_id != content_generation_id.strip():
        raise GenerationRotationViolation(
            "GENERATION_ROTATION_CONTENT_MISMATCH",
            "Structured content does not belong to the selected generated candidate.",
        )

    package = build_structured_content_package(
        title=title,
        body_sections=body_sections,
        claims=claims,
        claim_evidence=claim_evidence,
        retrieval_fragments=retrieval_fragments,
        knowledge_selection=knowledge_selection,
    )
    if any(
        citation["generation_id"] != selected.generation_id for citation in package.actual_citations
    ):
        raise GenerationRotationViolation(
            "GENERATION_ROTATION_CITATION_MISMATCH",
            "Actual citations must come from the selected content generation.",
        )
    return StructuredContentPackage(
        title=package.title,
        body_sections=package.body_sections,
        compliance=package.compliance,
        rotation=selected,
        rotation_attempts=tuple(attempts),
    )
