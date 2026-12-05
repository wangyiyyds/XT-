"""Stable contract for the first matrix daily-content delivery.

This module intentionally contains no database or HTTP concerns.  Models, API
routes and workers import these definitions so task state, ownership,
idempotency and evidence semantics cannot silently diverge between layers.
"""

from __future__ import annotations

from enum import StrEnum
from collections.abc import Mapping, Sequence
from typing import Any


CONTRACT_VERSION = 1


class DailyTaskStatus(StrEnum):
    DRAFT = "draft"
    QUEUED = "queued"
    RUNNING = "running"
    PARTIAL = "partial"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


TASK_TRANSITIONS: dict[DailyTaskStatus, frozenset[DailyTaskStatus]] = {
    DailyTaskStatus.DRAFT: frozenset({DailyTaskStatus.QUEUED, DailyTaskStatus.CANCELLED}),
    DailyTaskStatus.QUEUED: frozenset({DailyTaskStatus.RUNNING, DailyTaskStatus.CANCELLED}),
    DailyTaskStatus.RUNNING: frozenset(
        {
            DailyTaskStatus.PARTIAL,
            DailyTaskStatus.SUCCEEDED,
            DailyTaskStatus.FAILED,
            DailyTaskStatus.CANCELLED,
        }
    ),
    DailyTaskStatus.PARTIAL: frozenset(
        {DailyTaskStatus.QUEUED, DailyTaskStatus.FAILED, DailyTaskStatus.CANCELLED}
    ),
    DailyTaskStatus.FAILED: frozenset({DailyTaskStatus.QUEUED, DailyTaskStatus.CANCELLED}),
    DailyTaskStatus.SUCCEEDED: frozenset(),
    DailyTaskStatus.CANCELLED: frozenset(),
}


class ContentPackageStatus(StrEnum):
    DRAFT = "draft"
    EVIDENCE_REQUIRED = "evidence_required"
    COMPLIANCE_BLOCKED = "compliance_blocked"
    READY_FOR_REVIEW = "ready_for_review"
    CONFIRMED = "confirmed"


PACKAGE_TRANSITIONS: dict[ContentPackageStatus, frozenset[ContentPackageStatus]] = {
    ContentPackageStatus.DRAFT: frozenset(
        {
            ContentPackageStatus.EVIDENCE_REQUIRED,
            ContentPackageStatus.COMPLIANCE_BLOCKED,
            ContentPackageStatus.READY_FOR_REVIEW,
        }
    ),
    ContentPackageStatus.EVIDENCE_REQUIRED: frozenset(
        {
            ContentPackageStatus.COMPLIANCE_BLOCKED,
            ContentPackageStatus.READY_FOR_REVIEW,
        }
    ),
    ContentPackageStatus.COMPLIANCE_BLOCKED: frozenset(
        {
            ContentPackageStatus.EVIDENCE_REQUIRED,
            ContentPackageStatus.READY_FOR_REVIEW,
        }
    ),
    ContentPackageStatus.READY_FOR_REVIEW: frozenset(
        {
            ContentPackageStatus.EVIDENCE_REQUIRED,
            ContentPackageStatus.COMPLIANCE_BLOCKED,
            ContentPackageStatus.CONFIRMED,
        }
    ),
    ContentPackageStatus.CONFIRMED: frozenset(),
}


class DefinitionStatus(StrEnum):
    DRAFT = "draft"
    ACTIVE = "active"
    INACTIVE = "inactive"
    ARCHIVED = "archived"


DEFINITION_TRANSITIONS: dict[DefinitionStatus, frozenset[DefinitionStatus]] = {
    DefinitionStatus.DRAFT: frozenset(
        {
            DefinitionStatus.ACTIVE,
            DefinitionStatus.INACTIVE,
            DefinitionStatus.ARCHIVED,
        }
    ),
    DefinitionStatus.ACTIVE: frozenset({DefinitionStatus.INACTIVE, DefinitionStatus.ARCHIVED}),
    DefinitionStatus.INACTIVE: frozenset({DefinitionStatus.ACTIVE, DefinitionStatus.ARCHIVED}),
    DefinitionStatus.ARCHIVED: frozenset(),
}


class GenerationType(StrEnum):
    ORIGINAL = "original"
    MATRIX_VARIANT = "matrix_variant"
    REWRITE = "rewrite"


class ClaimRiskLevel(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class ClaimVerificationStatus(StrEnum):
    PENDING = "pending"
    VERIFIED = "verified"
    REJECTED = "rejected"
    MANUAL_CONFIRMED = "manual_confirmed"


class IdempotencyStatus(StrEnum):
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"


class RewriteType(StrEnum):
    CONDENSE = "condense"
    STRONGER_HOOK = "stronger_hook"
    AUDIENCE_RESONANCE = "audience_resonance"
    REFRESH = "refresh"


class IdempotencyAction(StrEnum):
    CREATE_TASK = "create_task"
    EXECUTE_TASK = "execute_task"
    RETRY_TASK = "retry_task"
    REWRITE_PACKAGE = "rewrite_package"
    CREATE_MATRIX_VARIANTS = "create_matrix_variants"
    CONVERT_TO_SCRIPT = "convert_to_script"


class ContractErrorCode(StrEnum):
    UNKNOWN_STATUS = "CONTENT_UNKNOWN_STATUS"
    UNKNOWN_ACTION = "CONTENT_UNKNOWN_ACTION"
    INVALID_TASK_TRANSITION = "CONTENT_TASK_INVALID_TRANSITION"
    INVALID_PACKAGE_TRANSITION = "CONTENT_PACKAGE_INVALID_TRANSITION"
    INVALID_DEFINITION_TRANSITION = "CONTENT_DEFINITION_INVALID_TRANSITION"
    CLIENT_OWNERSHIP_FIELD = "CONTENT_CLIENT_OWNERSHIP_FIELD_FORBIDDEN"
    REAL_PUBLISH_FIELD = "CONTENT_REAL_PUBLISH_FIELD_FORBIDDEN"
    IDEMPOTENCY_KEY_REQUIRED = "CONTENT_IDEMPOTENCY_KEY_REQUIRED"
    IDEMPOTENCY_CONFLICT = "CONTENT_IDEMPOTENCY_CONFLICT"
    IDEMPOTENCY_IN_PROGRESS = "CONTENT_IDEMPOTENCY_IN_PROGRESS"
    IMMUTABLE_VERSION = "CONTENT_VERSION_IMMUTABLE"
    DAILY_TASK_NOT_FOUND = "CONTENT_DAILY_TASK_NOT_FOUND"
    PLAYBOOK_VERSION_UNAVAILABLE = "CONTENT_PLAYBOOK_VERSION_UNAVAILABLE"
    MATRIX_IDENTITY_VERSION_UNAVAILABLE = "CONTENT_MATRIX_IDENTITY_VERSION_UNAVAILABLE"
    TOPIC_UNAVAILABLE = "CONTENT_TOPIC_UNAVAILABLE"
    SOCIAL_ACCOUNT_UNAVAILABLE = "CONTENT_SOCIAL_ACCOUNT_UNAVAILABLE"
    KNOWLEDGE_BASE_UNAVAILABLE = "CONTENT_KNOWLEDGE_BASE_UNAVAILABLE"
    KNOWLEDGE_REVISION_UNAVAILABLE = "CONTENT_KNOWLEDGE_REVISION_UNAVAILABLE"
    INVALID_CITATION = "CONTENT_INVALID_CITATION"
    EVIDENCE_REQUIRED = "CONTENT_EVIDENCE_REQUIRED"
    SIMILARITY_REVIEW_REQUIRED = "CONTENT_SIMILARITY_REVIEW_REQUIRED"


class ContentContractViolation(ValueError):
    def __init__(self, code: ContractErrorCode, message: str):
        super().__init__(message)
        self.code = code


# Ownership always comes from the authenticated Agent dependency.
CLIENT_OWNERSHIP_FIELDS = frozenset({"agent_id", "owner_id", "tenant_id"})

# Matrix daily content may refer to a platform/account, but it cannot trigger a
# real platform publication in TKT-AI-101.
REAL_PUBLISH_FIELDS = frozenset(
    {
        "access_token",
        "refresh_token",
        "platform_credentials",
        "publish_now",
        "publish_at",
        "auto_publish",
    }
)

IMMUTABLE_VERSION_RESOURCES = frozenset({"content_playbook_version", "matrix_identity_version"})

# A selection snapshot records user intent at task creation time.  It is not a
# citation and must never be displayed as proof that content used the source.
KNOWLEDGE_SELECTION_FIELDS = (
    "knowledge_base_id",
    "revision",
)

# An actual citation is produced only by retrieval and is frozen on a content
# package.  A fragment with used_fragment_count == 0 is a retrieval diagnostic,
# not a citation.
ACTUAL_CITATION_FIELDS = (
    "generation_id",
    "knowledge_base_id",
    "knowledge_base_revision",
    "document_id",
    "chunk_id",
    "source_label",
    "excerpt",
    "matched_fragment_count",
    "used_fragment_count",
)


def assert_task_transition(
    current: DailyTaskStatus | str,
    target: DailyTaskStatus | str,
) -> None:
    try:
        current_status = DailyTaskStatus(current)
        target_status = DailyTaskStatus(target)
    except ValueError as exc:
        raise ContentContractViolation(
            ContractErrorCode.UNKNOWN_STATUS,
            "Unknown daily task status.",
        ) from exc
    if target_status not in TASK_TRANSITIONS[current_status]:
        raise ContentContractViolation(
            ContractErrorCode.INVALID_TASK_TRANSITION,
            f"Task cannot transition from {current_status.value} to {target_status.value}.",
        )


def assert_package_transition(
    current: ContentPackageStatus | str,
    target: ContentPackageStatus | str,
) -> None:
    try:
        current_status = ContentPackageStatus(current)
        target_status = ContentPackageStatus(target)
    except ValueError as exc:
        raise ContentContractViolation(
            ContractErrorCode.UNKNOWN_STATUS,
            "Unknown content package status.",
        ) from exc
    if target_status not in PACKAGE_TRANSITIONS[current_status]:
        raise ContentContractViolation(
            ContractErrorCode.INVALID_PACKAGE_TRANSITION,
            f"Package cannot transition from {current_status.value} to {target_status.value}.",
        )


def assert_definition_transition(
    current: DefinitionStatus | str,
    target: DefinitionStatus | str,
) -> None:
    try:
        current_status = DefinitionStatus(current)
        target_status = DefinitionStatus(target)
    except ValueError as exc:
        raise ContentContractViolation(
            ContractErrorCode.UNKNOWN_STATUS,
            "Unknown definition status.",
        ) from exc
    if target_status not in DEFINITION_TRANSITIONS[current_status]:
        raise ContentContractViolation(
            ContractErrorCode.INVALID_DEFINITION_TRANSITION,
            f"Definition cannot transition from {current_status.value} to {target_status.value}.",
        )


def validate_client_payload(
    payload: Mapping[str, Any],
    *,
    _path: tuple[str, ...] = (),
) -> None:
    ownership_fields = CLIENT_OWNERSHIP_FIELDS.intersection(payload)
    if ownership_fields:
        fields = ", ".join(sorted(ownership_fields))
        location = ".".join(_path) or "<root>"
        raise ContentContractViolation(
            ContractErrorCode.CLIENT_OWNERSHIP_FIELD,
            f"Ownership is derived from the authenticated agent; remove {fields} from {location}.",
        )

    publish_fields = REAL_PUBLISH_FIELDS.intersection(payload)
    if publish_fields:
        fields = ", ".join(sorted(publish_fields))
        location = ".".join(_path) or "<root>"
        raise ContentContractViolation(
            ContractErrorCode.REAL_PUBLISH_FIELD,
            f"Real platform publishing is outside this contract; remove {fields} from {location}.",
        )

    for key, value in payload.items():
        child_path = (*_path, str(key))
        if isinstance(value, Mapping):
            validate_client_payload(value, _path=child_path)
        elif isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
            _validate_client_sequence(value, path=child_path)


def _validate_client_sequence(
    value: Sequence[Any],
    *,
    path: tuple[str, ...],
) -> None:
    for index, item in enumerate(value):
        item_path = (*path, str(index))
        if isinstance(item, Mapping):
            validate_client_payload(item, _path=item_path)
        elif isinstance(item, Sequence) and not isinstance(item, (str, bytes, bytearray)):
            _validate_client_sequence(item, path=item_path)


def make_idempotency_scope(
    *,
    authenticated_agent_id: int,
    action: IdempotencyAction | str,
    idempotency_key: str,
) -> str:
    normalized_key = idempotency_key.strip()
    if not normalized_key or len(normalized_key) > 128:
        raise ContentContractViolation(
            ContractErrorCode.IDEMPOTENCY_KEY_REQUIRED,
            "Idempotency-Key must contain 1 to 128 non-whitespace characters.",
        )
    try:
        normalized_action = IdempotencyAction(action)
    except ValueError as exc:
        raise ContentContractViolation(
            ContractErrorCode.UNKNOWN_ACTION,
            "Unknown idempotency action.",
        ) from exc
    return f"agent:{authenticated_agent_id}:{normalized_action.value}:{normalized_key}"


def validate_actual_citations(citations: Sequence[Mapping[str, Any]]) -> None:
    for citation in citations:
        missing = [field for field in ACTUAL_CITATION_FIELDS if field not in citation]
        if missing or not citation.get("generation_id"):
            raise ContentContractViolation(
                ContractErrorCode.INVALID_CITATION,
                "Actual citations require a retrieval generation and the complete frozen snapshot.",
            )
        used_count = citation.get("used_fragment_count")
        matched_count = citation.get("matched_fragment_count")
        if (
            not isinstance(used_count, int)
            or not isinstance(matched_count, int)
            or used_count < 1
            or matched_count < used_count
        ):
            raise ContentContractViolation(
                ContractErrorCode.INVALID_CITATION,
                "A citation must contain at least one used fragment and cannot exceed matches.",
            )
