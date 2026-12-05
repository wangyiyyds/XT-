"""Pure compliance and citation filtering for matrix content generation."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from app.services.content_marketing_contract import (
    ACTUAL_CITATION_FIELDS,
    ClaimRiskLevel,
    ClaimVerificationStatus,
    ContentContractViolation,
    ContentPackageStatus,
    validate_actual_citations,
)


class HighRiskClaimType(StrEnum):
    UNCLASSIFIED = "unclassified"
    SALARY = "salary"
    EMPLOYMENT_RATE = "employment_rate"
    EMPLOYMENT_PROMISE = "employment_promise"
    JOB_COUNT = "job_count"
    SUCCESS_CASE = "success_case"
    LIMITED_AVAILABILITY = "limited_availability"


HIGH_RISK_PATTERNS: dict[HighRiskClaimType, tuple[str, ...]] = {
    HighRiskClaimType.SALARY: ("薪资", "月薪", "年薪", "工资", "收入"),
    HighRiskClaimType.EMPLOYMENT_RATE: ("就业率", "录用率", "上岗率"),
    HighRiskClaimType.EMPLOYMENT_PROMISE: (
        "包就业",
        "保就业",
        "保证就业",
        "承诺就业",
        "包上岗",
        "保上岗",
        "保证上岗",
    ),
    HighRiskClaimType.JOB_COUNT: ("岗位数量", "招聘数量", "招聘岗位", "岗位空缺"),
    HighRiskClaimType.SUCCESS_CASE: ("成功案例", "成功学员", "成功就业", "成功上岸"),
    HighRiskClaimType.LIMITED_AVAILABILITY: (
        "限时名额",
        "限量名额",
        "仅剩名额",
        "最后名额",
        "名额有限",
    ),
}


@dataclass(frozen=True)
class BlockedClaim:
    claim_key: str
    claim_text: str
    claim_type: HighRiskClaimType
    reason_code: str = "EVIDENCE_REQUIRED"


@dataclass(frozen=True)
class ComplianceResult:
    publishable: bool
    status: str
    blocked_claims: tuple[BlockedClaim, ...]
    actual_citations: tuple[dict[str, Any], ...]


def classify_high_risk_claim(text: str) -> HighRiskClaimType | None:
    """Return the first stable high-risk classification found in claim text."""
    normalized = text.strip().casefold()
    for claim_type, patterns in HIGH_RISK_PATTERNS.items():
        if any(pattern.casefold() in normalized for pattern in patterns):
            return claim_type
    return None


def build_actual_citations(
    retrieval_fragments: Sequence[Mapping[str, Any]],
) -> tuple[dict[str, Any], ...]:
    """Keep only complete fragments that retrieval both matched and actually used."""
    citations: list[dict[str, Any]] = []
    for fragment in retrieval_fragments:
        matched_count = fragment.get("matched_fragment_count")
        used_count = fragment.get("used_fragment_count")
        if (
            not isinstance(matched_count, int)
            or isinstance(matched_count, bool)
            or not isinstance(used_count, int)
            or isinstance(used_count, bool)
            or matched_count < 1
            or used_count < 1
        ):
            continue

        citation = {field: fragment.get(field) for field in ACTUAL_CITATION_FIELDS}
        try:
            validate_actual_citations([citation])
        except ContentContractViolation:
            continue
        if any(
            citation[field] is None
            or (isinstance(citation[field], str) and not citation[field].strip())
            for field in ACTUAL_CITATION_FIELDS
        ):
            continue
        citations.append(citation)
    return tuple(citations)


def evaluate_compliance(
    *,
    claims: Sequence[Mapping[str, Any]],
    claim_evidence: Sequence[Mapping[str, Any]] = (),
    retrieval_fragments: Sequence[Mapping[str, Any]] = (),
    knowledge_selection: Mapping[str, Any] | None = None,
) -> ComplianceResult:
    """Evaluate publishability without model, database, HTTP, or publication effects.

    ``knowledge_selection`` is accepted only to make the boundary explicit. It
    never counts as evidence and is never copied into actual citations.
    """
    del knowledge_selection
    supported_claim_keys = {
        str(item.get("claim_key", "")).strip()
        for item in claim_evidence
        if item.get("verification_status")
        in {
            ClaimVerificationStatus.VERIFIED,
            ClaimVerificationStatus.MANUAL_CONFIRMED,
        }
        and str(item.get("source", "")).strip()
        and str(item.get("excerpt", "")).strip()
    }

    blocked: list[BlockedClaim] = []
    for index, claim in enumerate(claims):
        claim_text = str(claim.get("claim_text", "")).strip()
        claim_key = str(claim.get("claim_key", "")).strip() or f"claim-{index + 1}"
        declared_type = claim.get("claim_type")
        try:
            claim_type = HighRiskClaimType(declared_type) if declared_type else None
        except ValueError:
            claim_type = None
        claim_type = claim_type or classify_high_risk_claim(claim_text)
        if claim_type is None and claim.get("risk_level") in {
            ClaimRiskLevel.HIGH,
            ClaimRiskLevel.CRITICAL,
        }:
            claim_type = HighRiskClaimType.UNCLASSIFIED
        if claim_type is not None and claim_key not in supported_claim_keys:
            blocked.append(
                BlockedClaim(
                    claim_key=claim_key,
                    claim_text=claim_text,
                    claim_type=claim_type,
                )
            )

    citations = build_actual_citations(retrieval_fragments)
    publishable = not blocked
    return ComplianceResult(
        publishable=publishable,
        status=(
            ContentPackageStatus.READY_FOR_REVIEW.value
            if publishable
            else ContentPackageStatus.COMPLIANCE_BLOCKED.value
        ),
        blocked_claims=tuple(blocked),
        actual_citations=citations,
    )
