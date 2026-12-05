"""Pure child-version intent creation for typed matrix content rewrites."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from app.services.content_marketing_contract import (
    ContentPackageStatus,
    GenerationType,
    RewriteType,
    validate_client_payload,
)
from app.services.matrix_compliance import ComplianceResult
from app.services.matrix_generation import build_structured_content_package


FORBIDDEN_REVISION_FIELDS = frozenset(
    {
        "parent_package_id",
        "version",
        "generation_type",
        "content",
        "content_json",
        "title",
        "body_sections",
        "citations",
        "actual_citations",
        "billing",
        "billing_id",
        "charge",
        "cost",
        "cost_tokens",
        "quota",
    }
)


class RevisionIntentViolation(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class RevisionIntent:
    parent_package_id: int
    task_id: int
    matrix_identity_version_id: int
    playbook_version_id: int
    rewrite_type: RewriteType
    instruction: str
    generation_type: GenerationType = GenerationType.REWRITE
    status: ContentPackageStatus = ContentPackageStatus.DRAFT


@dataclass(frozen=True)
class RevisionResultCandidate:
    agent_id: int
    task_id: int
    matrix_identity_version_id: int
    playbook_version_id: int
    parent_package_id: int
    parent_version: int
    generation_id: str
    rewrite_type: RewriteType
    instruction: str
    title: str
    body_sections: tuple[str, ...]
    compliance: ComplianceResult
    generation_type: GenerationType = GenerationType.REWRITE

    @property
    def status(self) -> ContentPackageStatus:
        return ContentPackageStatus(self.compliance.status)

    @property
    def actual_citations(self) -> tuple[dict[str, Any], ...]:
        return tuple(dict(citation) for citation in self.compliance.actual_citations)

    @property
    def persistence_facts(self) -> dict[str, Any]:
        citations = self.actual_citations
        return {
            "agent_id": self.agent_id,
            "task_id": self.task_id,
            "matrix_identity_version_id": self.matrix_identity_version_id,
            "playbook_version_id": self.playbook_version_id,
            "parent_package_id": self.parent_package_id,
            "expected_parent_version": self.parent_version,
            "generation_id": self.generation_id,
            "instruction": self.instruction,
            "generation_type": self.generation_type.value,
            "rewrite_type": self.rewrite_type.value,
            "status": self.status.value,
            "content_json": {
                "title": self.title,
                "body_sections": list(self.body_sections),
            },
            "compliance_json": {
                "publishable": self.compliance.publishable,
                "status": self.compliance.status,
                "blocked_claims": [
                    {
                        "claim_key": claim.claim_key,
                        "claim_text": claim.claim_text,
                        "claim_type": claim.claim_type.value,
                        "reason_code": claim.reason_code,
                    }
                    for claim in self.compliance.blocked_claims
                ],
                "actual_citations": [dict(citation) for citation in citations],
            },
            "actual_citations": citations,
        }


def _find_forbidden_field(value: Any) -> str | None:
    if isinstance(value, Mapping):
        for key, child in value.items():
            if str(key) in FORBIDDEN_REVISION_FIELDS:
                return str(key)
            found = _find_forbidden_field(child)
            if found:
                return found
    elif isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        for child in value:
            found = _find_forbidden_field(child)
            if found:
                return found
    return None


def _required_positive_int(parent_package: Mapping[str, Any], field: str) -> int:
    value = parent_package.get(field)
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise RevisionIntentViolation(
            "REVISION_PARENT_FACTS_INCOMPLETE",
            f"Parent package requires a positive {field} fact.",
        )
    return value


def create_revision_intent(
    *,
    parent_package: Mapping[str, Any],
    rewrite_type: RewriteType | str,
    request: Mapping[str, Any],
) -> RevisionIntent:
    """Create metadata for a new child version without rewriting or mutating content."""
    try:
        normalized_type = RewriteType(rewrite_type)
    except ValueError as exc:
        raise RevisionIntentViolation(
            "REVISION_TYPE_INVALID",
            "Unknown matrix content rewrite type.",
        ) from exc

    validate_client_payload(request)
    forbidden_field = _find_forbidden_field(request)
    if forbidden_field:
        raise RevisionIntentViolation(
            "REVISION_FIELD_FORBIDDEN",
            f"Revision request cannot control {forbidden_field}.",
        )
    if set(request) != {"instruction"}:
        raise RevisionIntentViolation(
            "REVISION_REQUEST_FIELDS_INVALID",
            "Revision request must contain only instruction.",
        )
    instruction = request.get("instruction", "")
    if (
        not isinstance(instruction, str)
        or not instruction.strip()
        or len(instruction.strip()) > 1000
    ):
        raise RevisionIntentViolation(
            "REVISION_INSTRUCTION_INVALID",
            "Revision instruction must contain 1 to 1000 characters.",
        )

    return RevisionIntent(
        parent_package_id=_required_positive_int(parent_package, "id"),
        task_id=_required_positive_int(parent_package, "task_id"),
        matrix_identity_version_id=_required_positive_int(
            parent_package, "matrix_identity_version_id"
        ),
        playbook_version_id=_required_positive_int(parent_package, "playbook_version_id"),
        rewrite_type=normalized_type,
        instruction=instruction.strip(),
    )


def build_revision_result_candidate(
    *,
    intent: RevisionIntent,
    parent_package: Mapping[str, Any],
    authenticated_agent_id: int,
    content_generation_id: str,
    title: str,
    body_sections: Sequence[str],
    claims: Sequence[Mapping[str, Any]] = (),
    claim_evidence: Sequence[Mapping[str, Any]] = (),
    retrieval_fragments: Sequence[Mapping[str, Any]] = (),
    knowledge_selection: Mapping[str, Any] | None = None,
    **client_fields: Any,
) -> RevisionResultCandidate:
    """Build trusted child-package facts without persistence or parent mutation."""
    if client_fields:
        raise RevisionIntentViolation(
            "REVISION_RESULT_CLIENT_FIELDS_FORBIDDEN",
            "Revision results accept generated server facts only.",
        )
    if (
        not isinstance(intent, RevisionIntent)
        or intent.generation_type != GenerationType.REWRITE
        or intent.status != ContentPackageStatus.DRAFT
        or not isinstance(intent.rewrite_type, RewriteType)
        or not isinstance(intent.instruction, str)
        or not intent.instruction.strip()
        or len(intent.instruction.strip()) > 1000
    ):
        raise RevisionIntentViolation(
            "REVISION_RESULT_INTENT_INVALID",
            "Revision result requires a trusted revision intent.",
        )
    if not isinstance(parent_package, Mapping):
        raise RevisionIntentViolation(
            "REVISION_RESULT_PARENT_CHAIN_INVALID",
            "Revision parent facts are incomplete or invalid.",
        )

    parent_agent_id = parent_package.get("agent_id")
    if (
        not isinstance(authenticated_agent_id, int)
        or isinstance(authenticated_agent_id, bool)
        or authenticated_agent_id < 1
        or not isinstance(parent_agent_id, int)
        or isinstance(parent_agent_id, bool)
        or parent_agent_id != authenticated_agent_id
    ):
        raise RevisionIntentViolation(
            "REVISION_RESULT_OWNERSHIP_INVALID",
            "Revision parent must belong to the authenticated agent.",
        )

    parent_id = parent_package.get("id")
    task_id = parent_package.get("task_id")
    identity_version_id = parent_package.get("matrix_identity_version_id")
    playbook_version_id = parent_package.get("playbook_version_id")
    parent_version = parent_package.get("version")
    parent_values = (
        parent_id,
        task_id,
        identity_version_id,
        playbook_version_id,
        parent_version,
    )
    if any(
        not isinstance(value, int) or isinstance(value, bool) or value < 1
        for value in parent_values
    ):
        raise RevisionIntentViolation(
            "REVISION_RESULT_PARENT_CHAIN_INVALID",
            "Revision parent facts are incomplete or invalid.",
        )
    if (
        intent.parent_package_id != parent_id
        or intent.task_id != task_id
        or intent.matrix_identity_version_id != identity_version_id
        or intent.playbook_version_id != playbook_version_id
    ):
        raise RevisionIntentViolation(
            "REVISION_RESULT_PARENT_MISMATCH",
            "Revision intent does not match its trusted parent package.",
        )

    parent_link = parent_package.get("parent_package_id")
    if (
        (parent_version == 1 and parent_link is not None)
        or (
            parent_version > 1
            and (
                not isinstance(parent_link, int)
                or isinstance(parent_link, bool)
                or parent_link < 1
                or parent_link == parent_id
            )
        )
        or parent_package.get("status") != ContentPackageStatus.CONFIRMED.value
    ):
        raise RevisionIntentViolation(
            "REVISION_RESULT_PARENT_CHAIN_INVALID",
            "Revision parent chain is incomplete or inconsistent.",
        )
    try:
        GenerationType(parent_package.get("generation_type"))
    except ValueError as exc:
        raise RevisionIntentViolation(
            "REVISION_RESULT_PARENT_CHAIN_INVALID",
            "Revision parent generation type is invalid.",
        ) from exc

    if (
        not isinstance(content_generation_id, str)
        or not content_generation_id.strip()
        or len(content_generation_id.strip()) > 100
    ):
        raise RevisionIntentViolation(
            "REVISION_RESULT_GENERATION_INVALID",
            "Revision result requires a trusted generation ID.",
        )
    generation_id = content_generation_id.strip()
    package = build_structured_content_package(
        title=title,
        body_sections=body_sections,
        claims=claims,
        claim_evidence=claim_evidence,
        retrieval_fragments=retrieval_fragments,
        knowledge_selection=knowledge_selection,
    )
    if any(citation["generation_id"] != generation_id for citation in package.actual_citations):
        raise RevisionIntentViolation(
            "REVISION_RESULT_CITATION_GENERATION_MISMATCH",
            "Revision citations must come from the trusted rewrite generation.",
        )

    return RevisionResultCandidate(
        agent_id=authenticated_agent_id,
        task_id=task_id,
        matrix_identity_version_id=identity_version_id,
        playbook_version_id=playbook_version_id,
        parent_package_id=parent_id,
        parent_version=parent_version,
        generation_id=generation_id,
        rewrite_type=intent.rewrite_type,
        instruction=intent.instruction.strip(),
        title=package.title,
        body_sections=package.body_sections,
        compliance=package.compliance,
    )
