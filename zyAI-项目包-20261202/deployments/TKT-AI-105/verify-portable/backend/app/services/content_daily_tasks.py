"""Owned daily-content task lifecycle and content-package persistence.

This service does not call a model, charge an account, or publish content.
"""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass
from datetime import date, datetime, timezone
import hashlib
import json
from typing import Any

from sqlalchemy import and_, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import ValidationError

from app.models import (
    Conversation,
    ContentCitation,
    ContentClaimEvidence,
    ContentIdempotencyRecord,
    ContentRotationRecord,
    ContentPlaybook,
    ContentPlaybookVersion,
    DailyContentTask,
    DailyContentTaskTarget,
    DailyTaskKnowledgeSnapshot,
    KnowledgeBase,
    KnowledgeChunk,
    KnowledgeDocument,
    MarketingContentPackage,
    MatrixIdentity,
    MatrixIdentityVersion,
    SocialAccount,
    Script,
    Topic,
)
from app.schemas import ScriptPlan
from app.services.content_marketing_contract import (
    ClaimRiskLevel,
    ClaimVerificationStatus,
    ContentContractViolation,
    ContentPackageStatus,
    ContractErrorCode,
    DailyTaskStatus,
    DefinitionStatus,
    GenerationType,
    IdempotencyAction,
    IdempotencyStatus,
    RewriteType,
    assert_package_transition,
    assert_task_transition,
    make_idempotency_scope,
    validate_actual_citations,
    validate_client_payload,
)
from app.services.matrix_generation import StructuredContentPackage
from app.services.matrix_revisions import (
    RevisionIntent,
    RevisionResultCandidate,
    create_revision_intent,
)
from app.services.matrix_script_draft_handoff import (
    ScriptDraftHandoffResult,
    ScriptDraftHandoffViolation,
    build_script_draft_plan,
)
from app.services.matrix_video_handoff import (
    VideoHandoffIntent,
    VideoHandoffViolation,
    build_video_handoff_intent,
)


class DailyTaskServiceError(ValueError):
    def __init__(
        self,
        code: ContractErrorCode,
        message: str,
        *,
        http_status: int,
    ):
        super().__init__(message)
        self.code = code
        self.http_status = http_status


@dataclass(frozen=True)
class DailyTaskBundle:
    task: DailyContentTask
    targets: list[DailyContentTaskTarget]
    knowledge_snapshots: list[DailyTaskKnowledgeSnapshot]


@dataclass(frozen=True)
class ContentPackageIdentityDisplaySnapshot:
    matrix_identity_version_id: int
    matrix_identity_id: int
    version: int
    name_snapshot: str
    platform: str
    positioning: str | None
    persona: str | None
    tone: str | None
    audience: str | None
    columns: list[str] | None
    ctas: list[str] | None
    platform_nickname: str | None
    platform_avatar: str | None
    account_status: str | None
    created_at: datetime


@dataclass(frozen=True)
class DailyContentPackageNode:
    package: MarketingContentPackage
    target_id: int
    target_ordinal: int
    identity: ContentPackageIdentityDisplaySnapshot


@dataclass(frozen=True)
class DailyContentPackagePage:
    items: list[DailyContentPackageNode]
    total: int
    page: int
    page_size: int


@dataclass(frozen=True)
class DailyContentPackageDetail:
    node: DailyContentPackageNode
    citations: list[ContentCitation]
    parent_chain: tuple[_PackageTreeFact, ...]


@dataclass(frozen=True)
class _PackageTreeFact:
    id: int
    parent_package_id: int | None
    version: int
    matrix_identity_version_id: int


@dataclass(frozen=True)
class _ActualCitationFacts:
    actual_citations: tuple[dict[str, Any], ...]


def _request_fingerprint(payload: dict[str, Any]) -> str:
    canonical = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


async def _find_idempotency_record(
    db: AsyncSession,
    *,
    agent_id: int,
    action: IdempotencyAction,
    idempotency_key: str,
) -> ContentIdempotencyRecord | None:
    return await db.scalar(
        select(ContentIdempotencyRecord).where(
            ContentIdempotencyRecord.agent_id == agent_id,
            ContentIdempotencyRecord.action == action.value,
            ContentIdempotencyRecord.idempotency_key == idempotency_key,
        )
    )


async def get_owned_daily_task_bundle(
    db: AsyncSession,
    *,
    agent_id: int,
    task_id: int,
) -> DailyTaskBundle | None:
    task = await db.scalar(
        select(DailyContentTask).where(
            DailyContentTask.id == task_id,
            DailyContentTask.agent_id == agent_id,
        )
    )
    if task is None:
        return None
    targets = list(
        (
            await db.scalars(
                select(DailyContentTaskTarget)
                .where(
                    DailyContentTaskTarget.task_id == task.id,
                    DailyContentTaskTarget.agent_id == agent_id,
                )
                .order_by(
                    DailyContentTaskTarget.ordinal.asc(),
                    DailyContentTaskTarget.id.asc(),
                )
            )
        ).all()
    )
    knowledge_snapshots = list(
        (
            await db.scalars(
                select(DailyTaskKnowledgeSnapshot)
                .where(
                    DailyTaskKnowledgeSnapshot.task_id == task.id,
                    DailyTaskKnowledgeSnapshot.agent_id == agent_id,
                )
                .order_by(DailyTaskKnowledgeSnapshot.id.asc())
            )
        ).all()
    )
    return DailyTaskBundle(
        task=task,
        targets=targets,
        knowledge_snapshots=knowledge_snapshots,
    )


def _optional_display_text(value: Any) -> str | None:
    return value if isinstance(value, str) else None


def _optional_display_text_list(value: Any) -> list[str] | None:
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        return None
    return list(value)


def _identity_display_snapshot(
    version: MatrixIdentityVersion,
) -> ContentPackageIdentityDisplaySnapshot:
    profile = version.profile_json if isinstance(version.profile_json, dict) else {}
    account = (
        version.account_snapshot_json if isinstance(version.account_snapshot_json, dict) else {}
    )
    return ContentPackageIdentityDisplaySnapshot(
        matrix_identity_version_id=version.id,
        matrix_identity_id=version.matrix_identity_id,
        version=version.version,
        name_snapshot=version.name_snapshot,
        platform=version.platform,
        positioning=_optional_display_text(profile.get("positioning")),
        persona=_optional_display_text(profile.get("persona")),
        tone=_optional_display_text(profile.get("tone")),
        audience=_optional_display_text(profile.get("audience")),
        columns=_optional_display_text_list(profile.get("columns")),
        ctas=_optional_display_text_list(profile.get("ctas")),
        platform_nickname=_optional_display_text(account.get("platform_nickname")),
        platform_avatar=_optional_display_text(account.get("platform_avatar")),
        account_status=_optional_display_text(account.get("status")),
        created_at=version.created_at,
    )


def _package_read_error(message: str, *, not_found: bool = False) -> DailyTaskServiceError:
    return DailyTaskServiceError(
        ContractErrorCode.DAILY_TASK_NOT_FOUND
        if not_found
        else ContractErrorCode.INVALID_TASK_TRANSITION,
        message,
        http_status=404 if not_found else 409,
    )


async def _require_owned_package_task(
    db: AsyncSession,
    *,
    agent_id: int,
    task_id: int,
) -> DailyTaskBundle:
    bundle = await get_owned_daily_task_bundle(db, agent_id=agent_id, task_id=task_id)
    if bundle is None:
        raise _package_read_error("Daily content task not found.", not_found=True)
    return bundle


async def _load_valid_package_tree(
    db: AsyncSession,
    *,
    bundle: DailyTaskBundle,
    agent_id: int,
) -> dict[int, _PackageTreeFact]:
    rows = (
        await db.execute(
            select(
                MarketingContentPackage.id,
                MarketingContentPackage.parent_package_id,
                MarketingContentPackage.version,
                MarketingContentPackage.matrix_identity_version_id,
            ).where(
                MarketingContentPackage.task_id == bundle.task.id,
                MarketingContentPackage.agent_id == agent_id,
            )
        )
    ).all()
    facts = {
        row.id: _PackageTreeFact(
            id=row.id,
            parent_package_id=row.parent_package_id,
            version=row.version,
            matrix_identity_version_id=row.matrix_identity_version_id,
        )
        for row in rows
    }
    target_identity_ids = {target.matrix_identity_version_id for target in bundle.targets}
    if any(fact.matrix_identity_version_id not in target_identity_ids for fact in facts.values()):
        raise _package_read_error("The content package tree is inconsistent.")

    for fact in facts.values():
        if fact.parent_package_id is None:
            continue
        parent = facts.get(fact.parent_package_id)
        if (
            parent is None
            or parent.matrix_identity_version_id != fact.matrix_identity_version_id
            or parent.version >= fact.version
        ):
            raise _package_read_error("The content package tree is inconsistent.")
    return facts


def _package_node(
    *,
    package: MarketingContentPackage,
    target_id: int,
    target_ordinal: int,
    identity_version: MatrixIdentityVersion,
) -> DailyContentPackageNode:
    return DailyContentPackageNode(
        package=package,
        target_id=target_id,
        target_ordinal=target_ordinal,
        identity=_identity_display_snapshot(identity_version),
    )


def _package_node_query(*, agent_id: int, task_id: int):
    return (
        select(
            MarketingContentPackage,
            DailyContentTaskTarget.id.label("target_id"),
            DailyContentTaskTarget.ordinal.label("target_ordinal"),
            MatrixIdentityVersion,
        )
        .join(
            DailyContentTaskTarget,
            and_(
                DailyContentTaskTarget.task_id == MarketingContentPackage.task_id,
                DailyContentTaskTarget.agent_id == MarketingContentPackage.agent_id,
                DailyContentTaskTarget.matrix_identity_version_id
                == MarketingContentPackage.matrix_identity_version_id,
            ),
        )
        .join(
            MatrixIdentityVersion,
            and_(
                MatrixIdentityVersion.id == MarketingContentPackage.matrix_identity_version_id,
                MatrixIdentityVersion.agent_id == MarketingContentPackage.agent_id,
            ),
        )
        .where(
            MarketingContentPackage.task_id == task_id,
            MarketingContentPackage.agent_id == agent_id,
        )
    )


async def list_owned_daily_content_packages(
    db: AsyncSession,
    *,
    agent_id: int,
    task_id: int,
    page: int,
    page_size: int,
) -> DailyContentPackagePage:
    if page < 1 or not 1 <= page_size <= 100:
        raise ValueError("Package pagination is outside the supported range.")
    bundle = await _require_owned_package_task(db, agent_id=agent_id, task_id=task_id)
    facts = await _load_valid_package_tree(
        db,
        bundle=bundle,
        agent_id=agent_id,
    )
    if not facts:
        return DailyContentPackagePage(items=[], total=0, page=page, page_size=page_size)

    rows = (
        await db.execute(
            _package_node_query(agent_id=agent_id, task_id=task_id)
            .order_by(
                DailyContentTaskTarget.ordinal.asc(),
                MarketingContentPackage.version.asc(),
                MarketingContentPackage.id.asc(),
            )
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()
    expected_count = min(page_size, max(len(facts) - (page - 1) * page_size, 0))
    if len(rows) != expected_count:
        raise _package_read_error("The content package tree is inconsistent.")
    items = [
        _package_node(
            package=row[0],
            target_id=row.target_id,
            target_ordinal=row.target_ordinal,
            identity_version=row[3],
        )
        for row in rows
    ]
    return DailyContentPackagePage(
        items=items,
        total=len(facts),
        page=page,
        page_size=page_size,
    )


async def get_owned_daily_content_package(
    db: AsyncSession,
    *,
    agent_id: int,
    task_id: int,
    package_id: int,
) -> DailyContentPackageDetail:
    bundle = await _require_owned_package_task(db, agent_id=agent_id, task_id=task_id)
    facts = await _load_valid_package_tree(
        db,
        bundle=bundle,
        agent_id=agent_id,
    )
    if package_id not in facts:
        raise _package_read_error("Content package not found.", not_found=True)

    row = (
        await db.execute(
            _package_node_query(agent_id=agent_id, task_id=task_id).where(
                MarketingContentPackage.id == package_id,
            )
        )
    ).one_or_none()
    if row is None:
        raise _package_read_error("The content package tree is inconsistent.")
    citations = list(
        (
            await db.scalars(
                select(ContentCitation)
                .where(
                    ContentCitation.package_id == package_id,
                    ContentCitation.agent_id == agent_id,
                )
                .order_by(ContentCitation.id.asc())
            )
        ).all()
    )
    parent_chain: list[_PackageTreeFact] = []
    parent_id = facts[package_id].parent_package_id
    while parent_id is not None:
        parent = facts[parent_id]
        parent_chain.append(parent)
        parent_id = parent.parent_package_id
    return DailyContentPackageDetail(
        node=_package_node(
            package=row[0],
            target_id=row.target_id,
            target_ordinal=row.target_ordinal,
            identity_version=row[3],
        ),
        citations=citations,
        parent_chain=tuple(parent_chain),
    )


def _package_confirmation_state(
    detail: DailyContentPackageDetail,
    bundle: DailyTaskBundle,
) -> bool:
    package = detail.node.package
    target = next(
        (target for target in bundle.targets if target.id == detail.node.target_id),
        None,
    )
    compliance = package.compliance_json
    if (
        bundle.task.status not in {DailyTaskStatus.PARTIAL.value, DailyTaskStatus.SUCCEEDED.value}
        or target is None
        or target.status != DailyTaskStatus.SUCCEEDED.value
        or not isinstance(compliance, dict)
        or compliance.get("status") != ContentPackageStatus.READY_FOR_REVIEW.value
        or compliance.get("publishable") is not True
        or compliance.get("blocked_claims") != []
        or not isinstance(compliance.get("actual_citations"), list)
    ):
        raise DailyTaskServiceError(
            ContractErrorCode.INVALID_PACKAGE_TRANSITION,
            "Only a consistent review-ready package from a completed target can be confirmed.",
            http_status=409,
        )
    if package.status == ContentPackageStatus.CONFIRMED.value:
        if package.confirmed_at is None:
            raise DailyTaskServiceError(
                ContractErrorCode.INVALID_PACKAGE_TRANSITION,
                "A confirmed package requires its server confirmation time.",
                http_status=409,
            )
        return True
    if package.confirmed_at is not None:
        raise DailyTaskServiceError(
            ContractErrorCode.INVALID_PACKAGE_TRANSITION,
            "An unconfirmed package cannot already have a confirmation time.",
            http_status=409,
        )
    try:
        assert_package_transition(package.status, ContentPackageStatus.CONFIRMED)
    except ContentContractViolation as exc:
        raise DailyTaskServiceError(
            ContractErrorCode.INVALID_PACKAGE_TRANSITION,
            str(exc),
            http_status=409,
        ) from exc
    return False


async def confirm_owned_daily_content_package(
    db: AsyncSession,
    *,
    agent_id: int,
    task_id: int,
    package_id: int,
) -> DailyContentPackageDetail:
    detail = await get_owned_daily_content_package(
        db,
        agent_id=agent_id,
        task_id=task_id,
        package_id=package_id,
    )
    bundle = await _require_owned_package_task(db, agent_id=agent_id, task_id=task_id)
    if _package_confirmation_state(detail, bundle):
        return detail

    confirmation_time = datetime.now(timezone.utc)
    try:
        updated = await db.execute(
            update(MarketingContentPackage)
            .where(
                MarketingContentPackage.id == package_id,
                MarketingContentPackage.agent_id == agent_id,
                MarketingContentPackage.task_id == task_id,
                MarketingContentPackage.status == ContentPackageStatus.READY_FOR_REVIEW.value,
                MarketingContentPackage.confirmed_at.is_(None),
            )
            .values(
                status=ContentPackageStatus.CONFIRMED.value,
                confirmed_at=confirmation_time,
            )
        )
        if updated.rowcount == 1:
            await db.commit()
        else:
            await db.rollback()
    except Exception:
        await db.rollback()
        raise

    db.expire_all()
    confirmed = await get_owned_daily_content_package(
        db,
        agent_id=agent_id,
        task_id=task_id,
        package_id=package_id,
    )
    confirmed_bundle = await _require_owned_package_task(
        db,
        agent_id=agent_id,
        task_id=task_id,
    )
    if not _package_confirmation_state(confirmed, confirmed_bundle):
        raise DailyTaskServiceError(
            ContractErrorCode.INVALID_PACKAGE_TRANSITION,
            "The package confirmation did not reach a stable confirmed state.",
            http_status=409,
        )
    return confirmed


async def preflight_owned_daily_content_revision(
    db: AsyncSession,
    *,
    agent_id: int,
    task_id: int,
    package_id: int,
    revision_type: str,
    instruction: str,
) -> RevisionIntent:
    detail = await get_owned_daily_content_package(
        db,
        agent_id=agent_id,
        task_id=task_id,
        package_id=package_id,
    )
    bundle = await _require_owned_package_task(db, agent_id=agent_id, task_id=task_id)
    package = detail.node.package
    target = next(
        (target for target in bundle.targets if target.id == detail.node.target_id),
        None,
    )
    if (
        bundle.task.status not in {DailyTaskStatus.PARTIAL.value, DailyTaskStatus.SUCCEEDED.value}
        or target is None
        or target.status != DailyTaskStatus.SUCCEEDED.value
        or package.status != "confirmed"
        or package.confirmed_at is None
    ):
        raise DailyTaskServiceError(
            ContractErrorCode.INVALID_PACKAGE_TRANSITION,
            "Only a confirmed package from a completed target can be revision-preflighted.",
            http_status=409,
        )
    return create_revision_intent(
        parent_package={
            "id": package.id,
            "task_id": package.task_id,
            "matrix_identity_version_id": package.matrix_identity_version_id,
            "playbook_version_id": package.playbook_version_id,
        },
        rewrite_type=revision_type,
        request={"instruction": instruction},
    )


def _invalid_revision_result(message: str, *, citation: bool = False) -> DailyTaskServiceError:
    return DailyTaskServiceError(
        ContractErrorCode.INVALID_CITATION
        if citation
        else ContractErrorCode.INVALID_PACKAGE_TRANSITION,
        message,
        http_status=409,
    )


async def _resolve_existing_revision_result(
    db: AsyncSession,
    *,
    record: ContentIdempotencyRecord,
    agent_id: int,
    task_id: int,
    parent_package_id: int,
    request_fingerprint: str,
) -> DailyContentPackageDetail:
    if record.request_fingerprint != request_fingerprint:
        raise DailyTaskServiceError(
            ContractErrorCode.IDEMPOTENCY_CONFLICT,
            "Idempotency-Key was already used with a different revision result.",
            http_status=409,
        )
    if (
        record.status != IdempotencyStatus.COMPLETED.value
        or record.resource_type != "marketing_content_package"
        or record.resource_id is None
    ):
        raise DailyTaskServiceError(
            ContractErrorCode.IDEMPOTENCY_IN_PROGRESS,
            "The revision using this Idempotency-Key has not completed.",
            http_status=409,
        )
    detail = await get_owned_daily_content_package(
        db,
        agent_id=agent_id,
        task_id=task_id,
        package_id=record.resource_id,
    )
    package = detail.node.package
    if (
        package.parent_package_id != parent_package_id
        or package.generation_type != GenerationType.REWRITE.value
    ):
        raise DailyTaskServiceError(
            ContractErrorCode.IDEMPOTENCY_CONFLICT,
            "The completed idempotency record no longer resolves to its revision package.",
            http_status=409,
        )
    return detail


async def persist_owned_daily_content_revision_result(
    db: AsyncSession,
    *,
    agent_id: int,
    task_id: int,
    package_id: int,
    idempotency_key: str,
    candidate: RevisionResultCandidate,
) -> DailyContentPackageDetail:
    """Persist one frozen revision result as one immutable child package."""
    make_idempotency_scope(
        authenticated_agent_id=agent_id,
        action=IdempotencyAction.REWRITE_PACKAGE,
        idempotency_key=idempotency_key,
    )
    normalized_key = idempotency_key.strip()
    detail = await get_owned_daily_content_package(
        db,
        agent_id=agent_id,
        task_id=task_id,
        package_id=package_id,
    )
    bundle = await _require_owned_package_task(db, agent_id=agent_id, task_id=task_id)
    parent = detail.node.package
    target = next(
        (target for target in bundle.targets if target.id == detail.node.target_id),
        None,
    )
    if (
        bundle.task.status not in {DailyTaskStatus.PARTIAL.value, DailyTaskStatus.SUCCEEDED.value}
        or target is None
        or target.status != DailyTaskStatus.SUCCEEDED.value
        or parent.status != ContentPackageStatus.CONFIRMED.value
        or parent.confirmed_at is None
    ):
        raise _invalid_revision_result(
            "Only a confirmed package from a completed target can accept a revision result."
        )
    if type(candidate) is not RevisionResultCandidate:
        raise _invalid_revision_result("Revision persistence requires a trusted result candidate.")
    try:
        facts = deepcopy(candidate.persistence_facts)
    except (AttributeError, TypeError, ValueError) as exc:
        raise _invalid_revision_result("The trusted revision result facts are invalid.") from exc
    request_fingerprint = _request_fingerprint(
        {
            "task_id": task_id,
            "parent_package_id": package_id,
            "result": facts,
        }
    )

    existing = await _find_idempotency_record(
        db,
        agent_id=agent_id,
        action=IdempotencyAction.REWRITE_PACKAGE,
        idempotency_key=normalized_key,
    )
    if existing is not None:
        return await _resolve_existing_revision_result(
            db,
            record=existing,
            agent_id=agent_id,
            task_id=task_id,
            parent_package_id=package_id,
            request_fingerprint=request_fingerprint,
        )

    if (
        candidate.agent_id != agent_id
        or candidate.task_id != task_id
        or candidate.parent_package_id != parent.id
        or candidate.parent_version != parent.version
        or candidate.matrix_identity_version_id != parent.matrix_identity_version_id
        or candidate.playbook_version_id != parent.playbook_version_id
        or candidate.playbook_version_id != bundle.task.playbook_version_id
        or candidate.generation_type is not GenerationType.REWRITE
        or type(candidate.rewrite_type) is not RewriteType
    ):
        raise _invalid_revision_result(
            "The revision result does not match its authenticated task and parent facts."
        )
    if (
        not isinstance(candidate.generation_id, str)
        or not candidate.generation_id.strip()
        or candidate.generation_id != candidate.generation_id.strip()
        or len(candidate.generation_id) > 100
        or not isinstance(candidate.instruction, str)
        or not candidate.instruction.strip()
        or candidate.instruction != candidate.instruction.strip()
        or len(candidate.instruction) > 1000
        or not isinstance(candidate.title, str)
        or not candidate.title.strip()
        or not isinstance(candidate.body_sections, tuple)
        or not candidate.body_sections
        or any(
            not isinstance(section, str) or not section.strip()
            for section in candidate.body_sections
        )
    ):
        raise _invalid_revision_result("The trusted revision content facts are invalid.")

    compliance = facts.get("compliance_json")
    blocked_claims = compliance.get("blocked_claims") if isinstance(compliance, dict) else None
    citations = facts.get("actual_citations")
    status = facts.get("status")
    if (
        facts.get("generation_type") != GenerationType.REWRITE.value
        or facts.get("rewrite_type") != candidate.rewrite_type.value
        or facts.get("generation_id") != candidate.generation_id
        or facts.get("expected_parent_version") != parent.version
        or not isinstance(compliance, dict)
        or not isinstance(blocked_claims, list)
        or not isinstance(citations, tuple)
        or compliance.get("actual_citations") != list(citations)
        or status
        not in {
            ContentPackageStatus.READY_FOR_REVIEW.value,
            ContentPackageStatus.COMPLIANCE_BLOCKED.value,
        }
        or compliance.get("status") != status
        or (
            status == ContentPackageStatus.READY_FOR_REVIEW.value
            and (compliance.get("publishable") is not True or blocked_claims)
        )
        or (
            status == ContentPackageStatus.COMPLIANCE_BLOCKED.value
            and (compliance.get("publishable") is not False or not blocked_claims)
        )
        or any(citation.get("generation_id") != candidate.generation_id for citation in citations)
    ):
        raise _invalid_revision_result("The trusted revision compliance facts are inconsistent.")

    claim_keys: set[str] = set()
    for claim in blocked_claims:
        if (
            not isinstance(claim, dict)
            or not isinstance(claim.get("claim_key"), str)
            or not claim["claim_key"].strip()
            or len(claim["claim_key"]) > 100
            or claim["claim_key"] in claim_keys
            or not isinstance(claim.get("claim_text"), str)
            or not claim["claim_text"].strip()
            or not isinstance(claim.get("claim_type"), str)
            or not claim["claim_type"].strip()
            or not isinstance(claim.get("reason_code"), str)
            or not claim["reason_code"].strip()
        ):
            raise _invalid_revision_result("The trusted revision claim facts are invalid.")
        claim_keys.add(claim["claim_key"])

    await _validate_success_citations(
        db,
        agent_id=agent_id,
        knowledge_snapshots=bundle.knowledge_snapshots,
        results_by_target_id={target.id: candidate},
    )
    parent_rotation = await db.scalar(
        select(ContentRotationRecord).where(
            ContentRotationRecord.package_id == parent.id,
            ContentRotationRecord.agent_id == agent_id,
        )
    )
    if (
        parent_rotation is None
        or parent_rotation.task_id != task_id
        or parent_rotation.matrix_identity_version_id != parent.matrix_identity_version_id
        or parent_rotation.task_date != bundle.task.task_date
        or parent_rotation.requires_manual_review
    ):
        raise _invalid_revision_result(
            "The revision parent does not have trusted rotation facts for this task."
        )

    record = ContentIdempotencyRecord(
        agent_id=agent_id,
        action=IdempotencyAction.REWRITE_PACKAGE.value,
        idempotency_key=normalized_key,
        request_fingerprint=request_fingerprint,
        status=IdempotencyStatus.IN_PROGRESS.value,
        response_json={},
    )
    db.add(record)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        concurrent = await _find_idempotency_record(
            db,
            agent_id=agent_id,
            action=IdempotencyAction.REWRITE_PACKAGE,
            idempotency_key=normalized_key,
        )
        if concurrent is None:
            raise
        return await _resolve_existing_revision_result(
            db,
            record=concurrent,
            agent_id=agent_id,
            task_id=task_id,
            parent_package_id=package_id,
            request_fingerprint=request_fingerprint,
        )

    child_version = candidate.parent_version + 1
    try:
        parent_cas = await db.execute(
            update(MarketingContentPackage)
            .where(
                MarketingContentPackage.id == parent.id,
                MarketingContentPackage.agent_id == agent_id,
                MarketingContentPackage.task_id == task_id,
                MarketingContentPackage.matrix_identity_version_id
                == candidate.matrix_identity_version_id,
                MarketingContentPackage.playbook_version_id == candidate.playbook_version_id,
                MarketingContentPackage.version == candidate.parent_version,
                MarketingContentPackage.status == ContentPackageStatus.CONFIRMED.value,
                MarketingContentPackage.confirmed_at.is_not(None),
            )
            .values(version=candidate.parent_version)
        )
        if parent_cas.rowcount != 1:
            raise _invalid_revision_result("The revision parent version was already consumed.")

        child = MarketingContentPackage(
            agent_id=agent_id,
            task_id=task_id,
            matrix_identity_version_id=candidate.matrix_identity_version_id,
            playbook_version_id=candidate.playbook_version_id,
            parent_package_id=parent.id,
            script_id=None,
            version=child_version,
            generation_type=GenerationType.REWRITE.value,
            rewrite_type=candidate.rewrite_type.value,
            status=status,
            content_json=deepcopy(facts["content_json"]),
            generation_params_json={
                "generation_id": candidate.generation_id,
                "instruction": candidate.instruction,
            },
            compliance_json=deepcopy(compliance),
            similarity_json={},
        )
        db.add(child)
        await db.flush()

        db.add(
            ContentRotationRecord(
                package_id=child.id,
                task_id=parent_rotation.task_id,
                agent_id=parent_rotation.agent_id,
                matrix_identity_version_id=parent_rotation.matrix_identity_version_id,
                task_date=parent_rotation.task_date,
                topic_fingerprint=parent_rotation.topic_fingerprint,
                angle_key=parent_rotation.angle_key,
                hook_key=parent_rotation.hook_key,
                cta_key=parent_rotation.cta_key,
                column_key=parent_rotation.column_key,
                case_archetype=parent_rotation.case_archetype,
                title_structure=parent_rotation.title_structure,
                similarity_score_minor=parent_rotation.similarity_score_minor,
                requires_manual_review=parent_rotation.requires_manual_review,
            )
        )
        db.add_all(
            [
                ContentCitation(
                    package_id=child.id,
                    agent_id=agent_id,
                    generation_id=citation["generation_id"],
                    knowledge_base_id=citation["knowledge_base_id"],
                    knowledge_base_revision=citation["knowledge_base_revision"],
                    knowledge_document_id=citation["document_id"],
                    knowledge_chunk_id=citation["chunk_id"],
                    source_label=citation["source_label"],
                    excerpt=citation["excerpt"],
                    matched_fragment_count=citation["matched_fragment_count"],
                    used_fragment_count=citation["used_fragment_count"],
                    retrieval_json={},
                )
                for citation in citations
            ]
        )
        db.add_all(
            [
                ContentClaimEvidence(
                    package_id=child.id,
                    agent_id=agent_id,
                    claim_key=claim["claim_key"],
                    claim_text=claim["claim_text"],
                    risk_level=ClaimRiskLevel.HIGH.value,
                    verification_status=ClaimVerificationStatus.PENDING.value,
                    is_blocking=True,
                    evidence_json={
                        "claim_type": claim["claim_type"],
                        "reason_code": claim["reason_code"],
                    },
                )
                for claim in blocked_claims
            ]
        )
        await db.flush()

        record.status = IdempotencyStatus.COMPLETED.value
        record.resource_type = "marketing_content_package"
        record.resource_id = child.id
        record.response_json = {
            "package_id": child.id,
            "parent_package_id": parent.id,
            "version": child.version,
            "status": child.status,
        }
        child_id = child.id
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        concurrent = await _find_idempotency_record(
            db,
            agent_id=agent_id,
            action=IdempotencyAction.REWRITE_PACKAGE,
            idempotency_key=normalized_key,
        )
        if concurrent is not None:
            return await _resolve_existing_revision_result(
                db,
                record=concurrent,
                agent_id=agent_id,
                task_id=task_id,
                parent_package_id=package_id,
                request_fingerprint=request_fingerprint,
            )
        raise _invalid_revision_result(
            "The revision parent version was already consumed or a constraint rejected the child."
        ) from exc
    except Exception:
        await db.rollback()
        raise

    db.expire_all()
    return await get_owned_daily_content_package(
        db,
        agent_id=agent_id,
        task_id=task_id,
        package_id=child_id,
    )


async def get_owned_daily_content_video_handoff_intent(
    db: AsyncSession,
    *,
    agent_id: int,
    task_id: int,
    package_id: int,
) -> VideoHandoffIntent:
    detail = await get_owned_daily_content_package(
        db,
        agent_id=agent_id,
        task_id=task_id,
        package_id=package_id,
    )
    bundle = await _require_owned_package_task(db, agent_id=agent_id, task_id=task_id)
    package = detail.node.package
    target = next(
        (target for target in bundle.targets if target.id == detail.node.target_id),
        None,
    )
    if (
        bundle.task.status not in {DailyTaskStatus.PARTIAL.value, DailyTaskStatus.SUCCEEDED.value}
        or target is None
        or target.status != DailyTaskStatus.SUCCEEDED.value
    ):
        raise DailyTaskServiceError(
            ContractErrorCode.INVALID_PACKAGE_TRANSITION,
            "Only a confirmed package from a completed target can create a video handoff intent.",
            http_status=409,
        )
    try:
        return build_video_handoff_intent(
            package={
                "id": package.id,
                "task_id": package.task_id,
                "agent_id": package.agent_id,
                "matrix_identity_version_id": package.matrix_identity_version_id,
                "matrix_identity_agent_id": agent_id,
                "parent_package_id": package.parent_package_id,
                "version": package.version,
                "parent_chain": [
                    {
                        "id": parent.id,
                        "task_id": task_id,
                        "agent_id": agent_id,
                        "matrix_identity_version_id": parent.matrix_identity_version_id,
                        "parent_package_id": parent.parent_package_id,
                        "version": parent.version,
                    }
                    for parent in detail.parent_chain
                ],
                "status": package.status,
                "confirmed_at": package.confirmed_at,
                "script_id": package.script_id,
                "content_json": package.content_json,
            },
            task={
                "id": bundle.task.id,
                "agent_id": bundle.task.agent_id,
                "topic_id": bundle.task.topic_id,
            },
            authenticated_agent_id=agent_id,
        )
    except VideoHandoffViolation as exc:
        raise DailyTaskServiceError(
            ContractErrorCode.INVALID_PACKAGE_TRANSITION,
            str(exc),
            http_status=409,
        ) from exc


def _invalid_script_draft_handoff(message: str) -> DailyTaskServiceError:
    return DailyTaskServiceError(
        ContractErrorCode.INVALID_PACKAGE_TRANSITION,
        message,
        http_status=409,
    )


async def _load_script_draft_handoff_context(
    db: AsyncSession,
    *,
    agent_id: int,
    task_id: int,
    package_id: int,
) -> tuple[DailyContentPackageDetail, DailyTaskBundle, ScriptPlan]:
    detail = await get_owned_daily_content_package(
        db,
        agent_id=agent_id,
        task_id=task_id,
        package_id=package_id,
    )
    bundle = await _require_owned_package_task(db, agent_id=agent_id, task_id=task_id)
    package = detail.node.package
    target = next(
        (target for target in bundle.targets if target.id == detail.node.target_id),
        None,
    )
    if (
        bundle.task.status not in {DailyTaskStatus.PARTIAL.value, DailyTaskStatus.SUCCEEDED.value}
        or target is None
        or target.status != DailyTaskStatus.SUCCEEDED.value
    ):
        raise _invalid_script_draft_handoff(
            "Only a confirmed package from a completed target can create a script draft."
        )

    citation_facts = tuple(
        {
            "generation_id": citation.generation_id,
            "knowledge_base_id": citation.knowledge_base_id,
            "knowledge_base_revision": citation.knowledge_base_revision,
            "document_id": citation.knowledge_document_id,
            "chunk_id": citation.knowledge_chunk_id,
            "source_label": citation.source_label,
            "excerpt": citation.excerpt,
            "matched_fragment_count": citation.matched_fragment_count,
            "used_fragment_count": citation.used_fragment_count,
        }
        for citation in detail.citations
    )
    compliance = package.compliance_json
    if not isinstance(compliance, dict) or compliance.get("actual_citations") != list(
        citation_facts
    ):
        raise _invalid_script_draft_handoff(
            "The confirmed package citation facts are inconsistent."
        )
    await _validate_success_citations(
        db,
        agent_id=agent_id,
        knowledge_snapshots=bundle.knowledge_snapshots,
        results_by_target_id={target.id: _ActualCitationFacts(actual_citations=citation_facts)},
    )

    package_facts = {
        "id": package.id,
        "task_id": package.task_id,
        "agent_id": package.agent_id,
        "matrix_identity_version_id": package.matrix_identity_version_id,
        "matrix_identity_agent_id": agent_id,
        "parent_package_id": package.parent_package_id,
        "version": package.version,
        "parent_chain": [
            {
                "id": parent.id,
                "task_id": task_id,
                "agent_id": agent_id,
                "matrix_identity_version_id": parent.matrix_identity_version_id,
                "parent_package_id": parent.parent_package_id,
                "version": parent.version,
            }
            for parent in detail.parent_chain
        ],
        "status": package.status,
        "confirmed_at": package.confirmed_at,
        # The service verifies an existing link separately before trusting it.
        "script_id": None,
        "content_json": package.content_json,
    }
    try:
        plan = build_script_draft_plan(
            package=package_facts,
            task={
                "id": bundle.task.id,
                "agent_id": bundle.task.agent_id,
                "topic_id": bundle.task.topic_id,
            },
            identity={
                "id": detail.node.identity.matrix_identity_version_id,
                "agent_id": agent_id,
                "platform": detail.node.identity.platform,
            },
            authenticated_agent_id=agent_id,
        )
    except ScriptDraftHandoffViolation as exc:
        raise _invalid_script_draft_handoff(str(exc)) from exc
    return detail, bundle, plan


async def _verified_script_draft_handoff(
    db: AsyncSession,
    *,
    detail: DailyContentPackageDetail,
    bundle: DailyTaskBundle,
    expected_plan: ScriptPlan,
    script_id: int,
    agent_id: int,
) -> ScriptDraftHandoffResult:
    package = detail.node.package
    topic = await db.get(Topic, bundle.task.topic_id)
    script = await db.scalar(
        select(Script).where(
            Script.id == script_id,
            Script.agent_id == agent_id,
        )
    )
    conversation = None
    if script is not None:
        conversation = await db.scalar(
            select(Conversation).where(
                Conversation.id == script.conversation_id,
                Conversation.agent_id == agent_id,
                Conversation.topic_id == bundle.task.topic_id,
            )
        )
    reverse_package_ids = list(
        (
            await db.scalars(
                select(MarketingContentPackage.id).where(
                    MarketingContentPackage.script_id == script_id,
                )
            )
        ).all()
    )
    try:
        persisted_plan = (
            ScriptPlan.model_validate(script.content_json) if script is not None else None
        )
    except ValidationError as exc:
        raise _invalid_script_draft_handoff(
            "The linked Script does not contain a valid ScriptPlan."
        ) from exc
    if (
        topic is None
        or topic.agent_id != agent_id
        or script is None
        or conversation is None
        or persisted_plan is None
        or script.topic_id != bundle.task.topic_id
        or script.version != 1
        or script.status not in {"draft", "confirmed"}
        or conversation.current_script_id != script.id
        or reverse_package_ids != [package.id]
        or script.title != expected_plan.title
        or script.total_duration != expected_plan.total_duration
        or persisted_plan.model_dump() != expected_plan.model_dump()
    ):
        raise _invalid_script_draft_handoff("The existing package-to-Script link is inconsistent.")
    is_confirmed = script.status == "confirmed"
    return ScriptDraftHandoffResult(
        package_id=package.id,
        package_version=package.version,
        task_id=package.task_id,
        topic_id=bundle.task.topic_id,
        matrix_identity_version_id=package.matrix_identity_version_id,
        script_id=script.id,
        script_status=script.status,
        handoff_state="script_confirmed_ready" if is_confirmed else "script_draft_ready",
        requires_script_plan=not is_confirmed,
    )


async def _resolve_existing_script_draft_record(
    db: AsyncSession,
    *,
    record: ContentIdempotencyRecord,
    detail: DailyContentPackageDetail,
    bundle: DailyTaskBundle,
    expected_plan: ScriptPlan,
    agent_id: int,
    request_fingerprint: str,
) -> ScriptDraftHandoffResult:
    if record.request_fingerprint != request_fingerprint:
        raise DailyTaskServiceError(
            ContractErrorCode.IDEMPOTENCY_CONFLICT,
            "Idempotency-Key was already used with a different script handoff request.",
            http_status=409,
        )
    if (
        record.status != IdempotencyStatus.COMPLETED.value
        or record.resource_type != "script"
        or record.resource_id is None
        or not isinstance(record.response_json, dict)
        or record.response_json.get("package_id") != detail.node.package.id
    ):
        raise DailyTaskServiceError(
            ContractErrorCode.IDEMPOTENCY_IN_PROGRESS,
            "The script handoff using this Idempotency-Key has not completed.",
            http_status=409,
        )
    return await _verified_script_draft_handoff(
        db,
        detail=detail,
        bundle=bundle,
        expected_plan=expected_plan,
        script_id=record.resource_id,
        agent_id=agent_id,
    )


def _complete_script_draft_record(
    record: ContentIdempotencyRecord,
    result: ScriptDraftHandoffResult,
) -> None:
    record.status = IdempotencyStatus.COMPLETED.value
    record.resource_type = "script"
    record.resource_id = result.script_id
    record.response_json = {
        "package_id": result.package_id,
        "script_id": result.script_id,
        "script_status": result.script_status,
        "handoff_state": result.handoff_state,
    }


async def create_owned_daily_content_script_draft_handoff(
    db: AsyncSession,
    *,
    agent_id: int,
    task_id: int,
    package_id: int,
    idempotency_key: str,
) -> ScriptDraftHandoffResult:
    make_idempotency_scope(
        authenticated_agent_id=agent_id,
        action=IdempotencyAction.CONVERT_TO_SCRIPT,
        idempotency_key=idempotency_key,
    )
    normalized_key = idempotency_key.strip()
    detail, bundle, plan = await _load_script_draft_handoff_context(
        db,
        agent_id=agent_id,
        task_id=task_id,
        package_id=package_id,
    )
    request_fingerprint = _request_fingerprint({"task_id": task_id, "package_id": package_id})
    existing = await _find_idempotency_record(
        db,
        agent_id=agent_id,
        action=IdempotencyAction.CONVERT_TO_SCRIPT,
        idempotency_key=normalized_key,
    )
    if existing is not None:
        return await _resolve_existing_script_draft_record(
            db,
            record=existing,
            detail=detail,
            bundle=bundle,
            expected_plan=plan,
            agent_id=agent_id,
            request_fingerprint=request_fingerprint,
        )

    linked_script_id = detail.node.package.script_id
    linked_result = None
    if linked_script_id is not None:
        linked_result = await _verified_script_draft_handoff(
            db,
            detail=detail,
            bundle=bundle,
            expected_plan=plan,
            script_id=linked_script_id,
            agent_id=agent_id,
        )

    record = ContentIdempotencyRecord(
        agent_id=agent_id,
        action=IdempotencyAction.CONVERT_TO_SCRIPT.value,
        idempotency_key=normalized_key,
        request_fingerprint=request_fingerprint,
        status=IdempotencyStatus.IN_PROGRESS.value,
        response_json={},
    )
    db.add(record)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        (
            concurrent_detail,
            concurrent_bundle,
            concurrent_plan,
        ) = await _load_script_draft_handoff_context(
            db,
            agent_id=agent_id,
            task_id=task_id,
            package_id=package_id,
        )
        concurrent = await _find_idempotency_record(
            db,
            agent_id=agent_id,
            action=IdempotencyAction.CONVERT_TO_SCRIPT,
            idempotency_key=normalized_key,
        )
        if concurrent is None:
            raise
        return await _resolve_existing_script_draft_record(
            db,
            record=concurrent,
            detail=concurrent_detail,
            bundle=concurrent_bundle,
            expected_plan=concurrent_plan,
            agent_id=agent_id,
            request_fingerprint=request_fingerprint,
        )

    try:
        if linked_result is not None:
            _complete_script_draft_record(record, linked_result)
            await db.commit()
            return linked_result

        conversation = Conversation(
            topic_id=bundle.task.topic_id,
            agent_id=agent_id,
            messages_json=[],
        )
        db.add(conversation)
        await db.flush()
        script = Script(
            topic_id=bundle.task.topic_id,
            conversation_id=conversation.id,
            agent_id=agent_id,
            title=plan.title,
            content_json=plan.model_dump(),
            total_duration=plan.total_duration,
            version=1,
            status="draft",
        )
        db.add(script)
        await db.flush()
        conversation.current_script_id = script.id
        await db.flush()

        linked = await db.execute(
            update(MarketingContentPackage)
            .where(
                MarketingContentPackage.id == package_id,
                MarketingContentPackage.task_id == task_id,
                MarketingContentPackage.agent_id == agent_id,
                MarketingContentPackage.status == ContentPackageStatus.CONFIRMED.value,
                MarketingContentPackage.confirmed_at.is_not(None),
                MarketingContentPackage.script_id.is_(None),
            )
            .values(script_id=script.id)
        )
        winner_script_id = script.id
        if linked.rowcount != 1:
            winner_script_id = await db.scalar(
                select(MarketingContentPackage.script_id).where(
                    MarketingContentPackage.id == package_id,
                    MarketingContentPackage.task_id == task_id,
                    MarketingContentPackage.agent_id == agent_id,
                )
            )
            conversation.current_script_id = None
            await db.flush()
            await db.delete(script)
            await db.flush()
            await db.delete(conversation)
            await db.flush()
            if winner_script_id is None:
                raise _invalid_script_draft_handoff(
                    "The package script link changed before the draft could be attached."
                )

        result = await _verified_script_draft_handoff(
            db,
            detail=detail,
            bundle=bundle,
            expected_plan=plan,
            script_id=winner_script_id,
            agent_id=agent_id,
        )
        _complete_script_draft_record(record, result)
        await db.commit()
    except Exception:
        await db.rollback()
        raise

    db.expire_all()
    recorded_detail, recorded_bundle, recorded_plan = await _load_script_draft_handoff_context(
        db,
        agent_id=agent_id,
        task_id=task_id,
        package_id=package_id,
    )
    return await _verified_script_draft_handoff(
        db,
        detail=recorded_detail,
        bundle=recorded_bundle,
        expected_plan=recorded_plan,
        script_id=result.script_id,
        agent_id=agent_id,
    )


async def _resolve_existing_record(
    db: AsyncSession,
    *,
    record: ContentIdempotencyRecord,
    agent_id: int,
    request_fingerprint: str,
) -> DailyTaskBundle:
    if record.request_fingerprint != request_fingerprint:
        raise DailyTaskServiceError(
            ContractErrorCode.IDEMPOTENCY_CONFLICT,
            "Idempotency-Key was already used with a different request.",
            http_status=409,
        )
    if (
        record.status != IdempotencyStatus.COMPLETED.value
        or record.resource_type != "daily_content_task"
        or record.resource_id is None
    ):
        raise DailyTaskServiceError(
            ContractErrorCode.IDEMPOTENCY_IN_PROGRESS,
            "The request using this Idempotency-Key has not completed.",
            http_status=409,
        )
    bundle = await get_owned_daily_task_bundle(
        db,
        agent_id=agent_id,
        task_id=record.resource_id,
    )
    if bundle is None:
        raise DailyTaskServiceError(
            ContractErrorCode.IDEMPOTENCY_CONFLICT,
            "The completed idempotency record no longer resolves to its resource.",
            http_status=409,
        )
    return bundle


async def _require_playbook_version(
    db: AsyncSession,
    *,
    agent_id: int,
    version_id: int,
) -> ContentPlaybookVersion:
    version = await db.scalar(
        select(ContentPlaybookVersion)
        .join(
            ContentPlaybook,
            and_(
                ContentPlaybook.id == ContentPlaybookVersion.playbook_id,
                ContentPlaybook.agent_id == ContentPlaybookVersion.agent_id,
            ),
        )
        .where(
            ContentPlaybookVersion.id == version_id,
            ContentPlaybookVersion.agent_id == agent_id,
            ContentPlaybook.agent_id == agent_id,
            ContentPlaybook.status == DefinitionStatus.ACTIVE.value,
        )
    )
    if version is None:
        raise DailyTaskServiceError(
            ContractErrorCode.PLAYBOOK_VERSION_UNAVAILABLE,
            "The active playbook version is unavailable.",
            http_status=404,
        )
    return version


async def _require_identity_versions(
    db: AsyncSession,
    *,
    agent_id: int,
    version_ids: list[int],
) -> list[MatrixIdentityVersion]:
    versions = list(
        (
            await db.scalars(
                select(MatrixIdentityVersion)
                .join(
                    MatrixIdentity,
                    and_(
                        MatrixIdentity.id == MatrixIdentityVersion.matrix_identity_id,
                        MatrixIdentity.agent_id == MatrixIdentityVersion.agent_id,
                    ),
                )
                .where(
                    MatrixIdentityVersion.id.in_(version_ids),
                    MatrixIdentityVersion.agent_id == agent_id,
                    MatrixIdentity.agent_id == agent_id,
                    MatrixIdentity.status == DefinitionStatus.ACTIVE.value,
                )
            )
        ).all()
    )
    by_id = {version.id: version for version in versions}
    if len(by_id) != len(version_ids):
        raise DailyTaskServiceError(
            ContractErrorCode.MATRIX_IDENTITY_VERSION_UNAVAILABLE,
            "One or more active matrix identity versions are unavailable.",
            http_status=404,
        )

    account_ids = {
        version.social_account_id for version in versions if version.social_account_id is not None
    }
    accounts_by_id: dict[int, SocialAccount] = {}
    if account_ids:
        accounts = (
            await db.scalars(
                select(SocialAccount).where(
                    SocialAccount.id.in_(account_ids),
                    SocialAccount.agent_id == agent_id,
                    SocialAccount.status == "active",
                )
            )
        ).all()
        accounts_by_id = {account.id: account for account in accounts}

    for version in versions:
        if version.social_account_id is None:
            if version.platform != "unbound":
                raise DailyTaskServiceError(
                    ContractErrorCode.SOCIAL_ACCOUNT_UNAVAILABLE,
                    "The matrix identity no longer has an active owned account.",
                    http_status=404,
                )
            continue
        account = accounts_by_id.get(version.social_account_id)
        if account is None or account.platform != version.platform:
            raise DailyTaskServiceError(
                ContractErrorCode.SOCIAL_ACCOUNT_UNAVAILABLE,
                "The matrix identity account is unavailable or no longer matches its platform.",
                http_status=404,
            )
    return [by_id[version_id] for version_id in version_ids]


async def _require_topic(
    db: AsyncSession,
    *,
    agent_id: int,
    topic_id: int | None,
) -> Topic | None:
    if topic_id is None:
        return None
    topic = await db.scalar(
        select(Topic).where(
            Topic.id == topic_id,
            Topic.agent_id == agent_id,
            Topic.status == "completed",
        )
    )
    if topic is None:
        raise DailyTaskServiceError(
            ContractErrorCode.TOPIC_UNAVAILABLE,
            "The completed topic is unavailable.",
            http_status=404,
        )
    return topic


async def _require_knowledge_bases(
    db: AsyncSession,
    *,
    agent_id: int,
    selections: list[dict[str, int]],
) -> list[KnowledgeBase]:
    if not selections:
        return []
    knowledge_base_ids = [item["knowledge_base_id"] for item in selections]
    ready_document_exists = (
        select(KnowledgeDocument.id)
        .where(
            KnowledgeDocument.knowledge_base_id == KnowledgeBase.id,
            KnowledgeDocument.agent_id == agent_id,
            KnowledgeDocument.status == "ready",
            KnowledgeDocument.chunk_count > 0,
        )
        .exists()
    )
    bases = list(
        (
            await db.scalars(
                select(KnowledgeBase).where(
                    KnowledgeBase.id.in_(knowledge_base_ids),
                    KnowledgeBase.agent_id == agent_id,
                    KnowledgeBase.status == "active",
                    ready_document_exists,
                )
            )
        ).all()
    )
    by_id = {base.id: base for base in bases}
    if len(by_id) != len(knowledge_base_ids):
        raise DailyTaskServiceError(
            ContractErrorCode.KNOWLEDGE_BASE_UNAVAILABLE,
            "One or more selectable knowledge bases are unavailable.",
            http_status=404,
        )
    for selection in selections:
        base = by_id[selection["knowledge_base_id"]]
        if base.revision != selection["revision"]:
            raise DailyTaskServiceError(
                ContractErrorCode.KNOWLEDGE_REVISION_UNAVAILABLE,
                "The selected knowledge base revision is stale.",
                http_status=409,
            )
    return [by_id[knowledge_base_id] for knowledge_base_id in knowledge_base_ids]


async def create_daily_content_task(
    db: AsyncSession,
    *,
    agent_id: int,
    idempotency_key: str,
    payload: dict[str, Any],
) -> DailyTaskBundle:
    make_idempotency_scope(
        authenticated_agent_id=agent_id,
        action=IdempotencyAction.CREATE_TASK,
        idempotency_key=idempotency_key,
    )
    normalized_key = idempotency_key.strip()
    validate_client_payload(payload)
    request_fingerprint = _request_fingerprint(payload)

    existing = await _find_idempotency_record(
        db,
        agent_id=agent_id,
        action=IdempotencyAction.CREATE_TASK,
        idempotency_key=normalized_key,
    )
    if existing is not None:
        return await _resolve_existing_record(
            db,
            record=existing,
            agent_id=agent_id,
            request_fingerprint=request_fingerprint,
        )

    await _require_playbook_version(
        db,
        agent_id=agent_id,
        version_id=payload["playbook_version_id"],
    )
    identity_versions = await _require_identity_versions(
        db,
        agent_id=agent_id,
        version_ids=payload["matrix_identity_version_ids"],
    )
    await _require_topic(
        db,
        agent_id=agent_id,
        topic_id=payload.get("topic_id"),
    )
    knowledge_bases = await _require_knowledge_bases(
        db,
        agent_id=agent_id,
        selections=payload["knowledge_selections"],
    )

    record = ContentIdempotencyRecord(
        agent_id=agent_id,
        action=IdempotencyAction.CREATE_TASK.value,
        idempotency_key=normalized_key,
        request_fingerprint=request_fingerprint,
        status=IdempotencyStatus.IN_PROGRESS.value,
        response_json={},
    )
    db.add(record)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        concurrent = await _find_idempotency_record(
            db,
            agent_id=agent_id,
            action=IdempotencyAction.CREATE_TASK,
            idempotency_key=normalized_key,
        )
        if concurrent is None:
            raise
        return await _resolve_existing_record(
            db,
            record=concurrent,
            agent_id=agent_id,
            request_fingerprint=request_fingerprint,
        )

    task = DailyContentTask(
        agent_id=agent_id,
        playbook_version_id=payload["playbook_version_id"],
        topic_id=payload.get("topic_id"),
        task_date=date.fromisoformat(payload["task_date"]),
        brief=payload["brief"].strip(),
        status=DailyTaskStatus.DRAFT.value,
        input_json=deepcopy(payload["input_json"]),
        generation_params_json=deepcopy(payload["generation_params_json"]),
        checkpoint_json={"stage": DailyTaskStatus.DRAFT.value, "completed_steps": []},
        retry_count=0,
    )
    db.add(task)
    await db.flush()

    targets = [
        DailyContentTaskTarget(
            task_id=task.id,
            agent_id=agent_id,
            matrix_identity_version_id=version.id,
            ordinal=ordinal,
            status=DailyTaskStatus.DRAFT.value,
            retry_count=0,
        )
        for ordinal, version in enumerate(identity_versions)
    ]
    knowledge_snapshots = [
        DailyTaskKnowledgeSnapshot(
            task_id=task.id,
            agent_id=agent_id,
            knowledge_base_id=base.id,
            knowledge_base_name=base.name,
            revision=base.revision,
        )
        for base in knowledge_bases
    ]
    db.add_all([*targets, *knowledge_snapshots])
    await db.flush()

    record.status = IdempotencyStatus.COMPLETED.value
    record.resource_type = "daily_content_task"
    record.resource_id = task.id
    record.response_json = {
        "task_id": task.id,
        "status": DailyTaskStatus.DRAFT.value,
        "actual_citation_count": 0,
    }
    task_id = task.id
    await db.commit()
    db.expire_all()

    bundle = await get_owned_daily_task_bundle(
        db,
        agent_id=agent_id,
        task_id=task_id,
    )
    if bundle is None:
        raise RuntimeError("Created daily content task could not be reloaded.")
    return bundle


async def queue_daily_content_task(
    db: AsyncSession,
    *,
    agent_id: int,
    task_id: int,
    idempotency_key: str,
    action: IdempotencyAction,
) -> DailyTaskBundle:
    if action not in {IdempotencyAction.EXECUTE_TASK, IdempotencyAction.RETRY_TASK}:
        raise ValueError("Daily tasks can only be queued or retried here.")
    make_idempotency_scope(
        authenticated_agent_id=agent_id,
        action=action,
        idempotency_key=idempotency_key,
    )
    normalized_key = idempotency_key.strip()
    request_fingerprint = _request_fingerprint({"task_id": task_id})
    existing = await _find_idempotency_record(
        db,
        agent_id=agent_id,
        action=action,
        idempotency_key=normalized_key,
    )
    if existing is not None:
        return await _resolve_existing_record(
            db,
            record=existing,
            agent_id=agent_id,
            request_fingerprint=request_fingerprint,
        )

    bundle = await get_owned_daily_task_bundle(db, agent_id=agent_id, task_id=task_id)
    if bundle is None:
        raise DailyTaskServiceError(
            ContractErrorCode.DAILY_TASK_NOT_FOUND,
            "Daily content task not found.",
            http_status=404,
        )
    allowed_statuses = (
        {DailyTaskStatus.DRAFT.value}
        if action == IdempotencyAction.EXECUTE_TASK
        else {DailyTaskStatus.FAILED.value, DailyTaskStatus.PARTIAL.value}
    )
    if bundle.task.status not in allowed_statuses:
        assert_task_transition(bundle.task.status, DailyTaskStatus.QUEUED)
        raise DailyTaskServiceError(
            ContractErrorCode.INVALID_TASK_TRANSITION,
            f"Action {action.value} is not valid for a {bundle.task.status} task.",
            http_status=422,
        )
    assert_task_transition(bundle.task.status, DailyTaskStatus.QUEUED)
    eligible_targets = [target for target in bundle.targets if target.status in allowed_statuses]
    if not eligible_targets:
        raise DailyTaskServiceError(
            ContractErrorCode.INVALID_TASK_TRANSITION,
            "The task has no targets eligible for this queue action.",
            http_status=409,
        )

    record = ContentIdempotencyRecord(
        agent_id=agent_id,
        action=action.value,
        idempotency_key=normalized_key,
        request_fingerprint=request_fingerprint,
        status=IdempotencyStatus.IN_PROGRESS.value,
        response_json={},
    )
    db.add(record)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        concurrent = await _find_idempotency_record(
            db,
            agent_id=agent_id,
            action=action,
            idempotency_key=normalized_key,
        )
        if concurrent is None:
            raise
        return await _resolve_existing_record(
            db,
            record=concurrent,
            agent_id=agent_id,
            request_fingerprint=request_fingerprint,
        )

    is_retry = action == IdempotencyAction.RETRY_TASK
    bundle.task.status = DailyTaskStatus.QUEUED.value
    checkpoint = deepcopy(bundle.task.checkpoint_json)
    checkpoint["stage"] = DailyTaskStatus.QUEUED.value
    bundle.task.checkpoint_json = checkpoint
    if is_retry:
        bundle.task.retry_count += 1
    for target in eligible_targets:
        target.status = DailyTaskStatus.QUEUED.value
        if is_retry:
            target.retry_count += 1

    record.status = IdempotencyStatus.COMPLETED.value
    record.resource_type = "daily_content_task"
    record.resource_id = bundle.task.id
    record.response_json = {
        "task_id": bundle.task.id,
        "status": DailyTaskStatus.QUEUED.value,
        "actual_citation_count": 0,
    }
    await db.commit()
    db.expire_all()
    queued = await get_owned_daily_task_bundle(db, agent_id=agent_id, task_id=task_id)
    if queued is None:
        raise RuntimeError("Queued daily content task could not be reloaded.")
    return queued


async def claim_queued_daily_content_task(
    db: AsyncSession,
    *,
    agent_id: int,
    task_id: int,
    current_step: str,
) -> DailyTaskBundle | None:
    normalized_current_step = current_step.strip()
    if not normalized_current_step or len(normalized_current_step) > 50:
        raise DailyTaskServiceError(
            ContractErrorCode.INVALID_TASK_TRANSITION,
            "Worker claims require a current step containing 1 to 50 characters.",
            http_status=422,
        )
    queued_targets = list(
        (
            await db.scalars(
                select(DailyContentTaskTarget).where(
                    DailyContentTaskTarget.task_id == task_id,
                    DailyContentTaskTarget.agent_id == agent_id,
                    DailyContentTaskTarget.status == DailyTaskStatus.QUEUED.value,
                )
            )
        ).all()
    )
    if not queued_targets:
        await db.rollback()
        return None

    claimed = await db.execute(
        update(DailyContentTask)
        .where(
            DailyContentTask.id == task_id,
            DailyContentTask.agent_id == agent_id,
            DailyContentTask.status == DailyTaskStatus.QUEUED.value,
        )
        .values(
            status=DailyTaskStatus.RUNNING.value,
            current_step=normalized_current_step,
            started_at=func.coalesce(
                DailyContentTask.started_at,
                datetime.now(timezone.utc),
            ),
        )
    )
    if claimed.rowcount != 1:
        await db.rollback()
        return None

    claimed_targets = await db.execute(
        update(DailyContentTaskTarget)
        .where(
            DailyContentTaskTarget.id.in_([target.id for target in queued_targets]),
            DailyContentTaskTarget.task_id == task_id,
            DailyContentTaskTarget.agent_id == agent_id,
            DailyContentTaskTarget.status == DailyTaskStatus.QUEUED.value,
        )
        .values(
            status=DailyTaskStatus.RUNNING.value,
            current_step=normalized_current_step,
        )
    )
    if claimed_targets.rowcount != len(queued_targets):
        await db.rollback()
        return None

    task = await db.scalar(
        select(DailyContentTask).where(
            DailyContentTask.id == task_id,
            DailyContentTask.agent_id == agent_id,
        )
    )
    if task is None:
        await db.rollback()
        return None
    checkpoint = deepcopy(task.checkpoint_json)
    checkpoint["stage"] = DailyTaskStatus.RUNNING.value
    task.checkpoint_json = checkpoint
    await db.commit()
    db.expire_all()
    return await get_owned_daily_task_bundle(db, agent_id=agent_id, task_id=task_id)


async def record_claimed_daily_task_failure(
    db: AsyncSession,
    *,
    agent_id: int,
    task_id: int,
    succeeded_target_ids: list[int],
    failed_target_ids: list[int],
    expected_task_retry_count: int,
    expected_target_retry_counts: dict[int, int],
    completed_steps: list[str],
    error_step: str,
    error_summary: str,
    partial_results: dict[str, Any] | None = None,
) -> DailyTaskBundle:
    bundle = await get_owned_daily_task_bundle(db, agent_id=agent_id, task_id=task_id)
    if bundle is None:
        raise DailyTaskServiceError(
            ContractErrorCode.DAILY_TASK_NOT_FOUND,
            "Daily content task not found.",
            http_status=404,
        )
    if bundle.task.status != DailyTaskStatus.RUNNING.value:
        raise DailyTaskServiceError(
            ContractErrorCode.INVALID_TASK_TRANSITION,
            "Only a running daily content task can record a worker failure.",
            http_status=409,
        )
    if bundle.task.retry_count != expected_task_retry_count:
        raise DailyTaskServiceError(
            ContractErrorCode.INVALID_TASK_TRANSITION,
            "The worker task attempt is stale.",
            http_status=409,
        )

    normalized_error_step = error_step.strip()
    normalized_error_summary = error_summary.strip()
    if not normalized_error_step or len(normalized_error_step) > 50 or not normalized_error_summary:
        raise DailyTaskServiceError(
            ContractErrorCode.INVALID_TASK_TRANSITION,
            "Worker failures require an error step and summary.",
            http_status=422,
        )
    if any(not step.strip() or len(step.strip()) > 50 for step in completed_steps):
        raise DailyTaskServiceError(
            ContractErrorCode.INVALID_TASK_TRANSITION,
            "Completed checkpoint steps must contain 1 to 50 characters.",
            http_status=422,
        )
    if partial_results is not None:
        validate_client_payload(partial_results)

    running_target_ids = {
        target.id for target in bundle.targets if target.status == DailyTaskStatus.RUNNING.value
    }
    succeeded_ids = set(succeeded_target_ids)
    failed_ids = set(failed_target_ids)
    current_target_retry_counts = {
        target.id: target.retry_count
        for target in bundle.targets
        if target.status == DailyTaskStatus.RUNNING.value
    }
    if (
        not failed_ids
        or succeeded_ids & failed_ids
        or succeeded_ids | failed_ids != running_target_ids
        or expected_target_retry_counts != current_target_retry_counts
    ):
        raise DailyTaskServiceError(
            ContractErrorCode.INVALID_TASK_TRANSITION,
            "Worker results must describe every running target exactly once.",
            http_status=409,
        )

    has_succeeded_target = bool(succeeded_ids) or any(
        target.status == DailyTaskStatus.SUCCEEDED.value for target in bundle.targets
    )
    final_status = DailyTaskStatus.PARTIAL if has_succeeded_target else DailyTaskStatus.FAILED
    assert_task_transition(bundle.task.status, final_status)
    checkpoint = deepcopy(bundle.task.checkpoint_json)
    existing_steps = checkpoint.get("completed_steps", [])
    checkpoint["stage"] = final_status.value
    checkpoint["completed_steps"] = list(
        dict.fromkeys([*existing_steps, *(step.strip() for step in completed_steps)])
    )
    if partial_results is not None:
        checkpoint["partial_results"] = deepcopy(partial_results)

    updated_task = await db.execute(
        update(DailyContentTask)
        .where(
            DailyContentTask.id == task_id,
            DailyContentTask.agent_id == agent_id,
            DailyContentTask.status == DailyTaskStatus.RUNNING.value,
            DailyContentTask.retry_count == expected_task_retry_count,
        )
        .values(
            status=final_status.value,
            checkpoint_json=checkpoint,
            current_step=normalized_error_step,
            error_step=normalized_error_step,
            error_summary=normalized_error_summary,
        )
    )
    if updated_task.rowcount != 1:
        await db.rollback()
        raise DailyTaskServiceError(
            ContractErrorCode.INVALID_TASK_TRANSITION,
            "The daily content task is no longer running.",
            http_status=409,
        )

    if succeeded_ids:
        succeeded_values: dict[str, Any] = {
            "status": DailyTaskStatus.SUCCEEDED.value,
            "error_summary": None,
        }
        if completed_steps:
            succeeded_values["current_step"] = completed_steps[-1].strip()
        for target_id in succeeded_ids:
            succeeded = await db.execute(
                update(DailyContentTaskTarget)
                .where(
                    DailyContentTaskTarget.id == target_id,
                    DailyContentTaskTarget.task_id == task_id,
                    DailyContentTaskTarget.agent_id == agent_id,
                    DailyContentTaskTarget.status == DailyTaskStatus.RUNNING.value,
                    DailyContentTaskTarget.retry_count == expected_target_retry_counts[target_id],
                )
                .values(**succeeded_values)
            )
            if succeeded.rowcount != 1:
                await db.rollback()
                raise DailyTaskServiceError(
                    ContractErrorCode.INVALID_TASK_TRANSITION,
                    "A succeeded target is no longer in the claimed attempt.",
                    http_status=409,
                )

    for target_id in failed_ids:
        failed = await db.execute(
            update(DailyContentTaskTarget)
            .where(
                DailyContentTaskTarget.id == target_id,
                DailyContentTaskTarget.task_id == task_id,
                DailyContentTaskTarget.agent_id == agent_id,
                DailyContentTaskTarget.status == DailyTaskStatus.RUNNING.value,
                DailyContentTaskTarget.retry_count == expected_target_retry_counts[target_id],
            )
            .values(
                status=DailyTaskStatus.FAILED.value,
                current_step=normalized_error_step,
                error_summary=normalized_error_summary,
            )
        )
        if failed.rowcount != 1:
            await db.rollback()
            raise DailyTaskServiceError(
                ContractErrorCode.INVALID_TASK_TRANSITION,
                "A failed target is no longer in the claimed attempt.",
                http_status=409,
            )

    await db.commit()
    db.expire_all()
    recorded = await get_owned_daily_task_bundle(db, agent_id=agent_id, task_id=task_id)
    if recorded is None:
        raise RuntimeError("Recorded daily content task could not be reloaded.")
    return recorded


def _invalid_worker_success(message: str, *, citation: bool = False) -> DailyTaskServiceError:
    return DailyTaskServiceError(
        ContractErrorCode.INVALID_CITATION
        if citation
        else ContractErrorCode.INVALID_TASK_TRANSITION,
        message,
        http_status=409,
    )


def _serialize_compliance(result: StructuredContentPackage) -> dict[str, Any]:
    return {
        "publishable": result.compliance.publishable,
        "status": result.compliance.status,
        "blocked_claims": [
            {
                "claim_key": claim.claim_key,
                "claim_text": claim.claim_text,
                "claim_type": claim.claim_type.value,
                "reason_code": claim.reason_code,
            }
            for claim in result.compliance.blocked_claims
        ],
        "actual_citations": [deepcopy(citation) for citation in result.actual_citations],
    }


async def _validate_success_citations(
    db: AsyncSession,
    *,
    agent_id: int,
    knowledge_snapshots: list[DailyTaskKnowledgeSnapshot],
    results_by_target_id: Mapping[
        int, StructuredContentPackage | RevisionResultCandidate | _ActualCitationFacts
    ],
) -> None:
    snapshot_revisions = {
        (snapshot.knowledge_base_id, snapshot.revision) for snapshot in knowledge_snapshots
    }
    citations: list[Mapping[str, Any]] = []
    for result in results_by_target_id.values():
        result_citations = list(result.actual_citations)
        try:
            validate_actual_citations(result_citations)
        except ValueError as exc:
            raise _invalid_worker_success(
                "A structured result contains an invalid actual citation.",
                citation=True,
            ) from exc

        generation_ids: set[str] = set()
        seen_chunks: set[tuple[str, int]] = set()
        for citation in result_citations:
            generation_id = citation.get("generation_id")
            source_label = citation.get("source_label")
            excerpt = citation.get("excerpt")
            integer_fields = (
                "knowledge_base_id",
                "knowledge_base_revision",
                "document_id",
                "chunk_id",
                "matched_fragment_count",
                "used_fragment_count",
            )
            if (
                not isinstance(generation_id, str)
                or not generation_id.strip()
                or len(generation_id) > 100
                or not isinstance(source_label, str)
                or not source_label.strip()
                or len(source_label) > 500
                or not isinstance(excerpt, str)
                or not excerpt.strip()
                or any(
                    not isinstance(citation.get(field), int)
                    or isinstance(citation.get(field), bool)
                    or citation[field] < 1
                    for field in integer_fields
                )
            ):
                raise _invalid_worker_success(
                    "Actual citation fields do not fit the frozen persistence contract.",
                    citation=True,
                )
            generation_ids.add(generation_id)
            snapshot_key = (
                citation["knowledge_base_id"],
                citation["knowledge_base_revision"],
            )
            if snapshot_key not in snapshot_revisions:
                raise _invalid_worker_success(
                    "An actual citation does not match the task knowledge snapshot.",
                    citation=True,
                )
            retrieval_key = (generation_id, citation["chunk_id"])
            if retrieval_key in seen_chunks:
                raise _invalid_worker_success(
                    "A content package cannot cite the same retrieval chunk twice.",
                    citation=True,
                )
            seen_chunks.add(retrieval_key)
            citations.append(citation)
        if len(generation_ids) > 1:
            raise _invalid_worker_success(
                "All citations in one content package must use one retrieval generation.",
                citation=True,
            )

    if not citations:
        return

    chunk_ids = {citation["chunk_id"] for citation in citations}
    owned_chunks = (
        await db.execute(
            select(
                KnowledgeChunk.id,
                KnowledgeChunk.knowledge_base_id,
                KnowledgeChunk.knowledge_document_id,
            )
            .join(
                KnowledgeDocument,
                KnowledgeDocument.id == KnowledgeChunk.knowledge_document_id,
            )
            .where(
                KnowledgeChunk.id.in_(chunk_ids),
                KnowledgeChunk.agent_id == agent_id,
                KnowledgeDocument.agent_id == agent_id,
                KnowledgeDocument.knowledge_base_id == KnowledgeChunk.knowledge_base_id,
            )
        )
    ).all()
    chunks_by_id = {
        row.id: (row.knowledge_base_id, row.knowledge_document_id) for row in owned_chunks
    }
    if any(
        chunks_by_id.get(citation["chunk_id"])
        != (citation["knowledge_base_id"], citation["document_id"])
        for citation in citations
    ):
        raise _invalid_worker_success(
            "An actual citation chunk is not owned by the agent and cited document.",
            citation=True,
        )


async def record_claimed_daily_task_success(
    db: AsyncSession,
    *,
    agent_id: int,
    task_id: int,
    results_by_target_id: Mapping[int, StructuredContentPackage],
    expected_task_retry_count: int,
    expected_target_retry_counts: Mapping[int, int],
    completed_steps: list[str],
) -> DailyTaskBundle:
    """Atomically persist one claimed attempt's complete structured results."""
    bundle = await get_owned_daily_task_bundle(db, agent_id=agent_id, task_id=task_id)
    if bundle is None:
        raise DailyTaskServiceError(
            ContractErrorCode.DAILY_TASK_NOT_FOUND,
            "Daily content task not found.",
            http_status=404,
        )
    if bundle.task.status != DailyTaskStatus.RUNNING.value:
        raise _invalid_worker_success("Only a running daily content task can complete.")
    if bundle.task.retry_count != expected_task_retry_count:
        raise _invalid_worker_success("The worker task attempt is stale.")
    if not completed_steps or any(
        not isinstance(step, str) or not step.strip() or len(step.strip()) > 50
        for step in completed_steps
    ):
        raise _invalid_worker_success(
            "Successful completion steps must contain 1 to 50 characters."
        )

    running_targets = {
        target.id: target
        for target in bundle.targets
        if target.status == DailyTaskStatus.RUNNING.value
    }
    other_targets = [
        target for target in bundle.targets if target.status != DailyTaskStatus.RUNNING.value
    ]
    result_target_ids = set(results_by_target_id)
    running_retry_counts = {
        target_id: target.retry_count for target_id, target in running_targets.items()
    }
    if (
        not running_targets
        or result_target_ids != set(running_targets)
        or expected_target_retry_counts != running_retry_counts
        or any(
            not isinstance(target_id, int) or isinstance(target_id, bool)
            for target_id in result_target_ids
        )
        or any(
            not isinstance(result, StructuredContentPackage)
            for result in results_by_target_id.values()
        )
        or any(target.status != DailyTaskStatus.SUCCEEDED.value for target in other_targets)
    ):
        raise _invalid_worker_success(
            "Worker results must cover every running target in the claimed attempt exactly once."
        )

    packages = list(
        (
            await db.scalars(
                select(MarketingContentPackage).where(
                    MarketingContentPackage.task_id == task_id,
                    MarketingContentPackage.agent_id == agent_id,
                )
            )
        ).all()
    )
    target_by_identity = {target.matrix_identity_version_id: target for target in bundle.targets}
    packages_by_identity: dict[int, list[MarketingContentPackage]] = {}
    for package in packages:
        if package.matrix_identity_version_id not in target_by_identity:
            raise _invalid_worker_success(
                "The task contains a content package for an unknown target."
            )
        packages_by_identity.setdefault(package.matrix_identity_version_id, []).append(package)

    for target in running_targets.values():
        if packages_by_identity.get(target.matrix_identity_version_id):
            raise _invalid_worker_success("A running target already has a content package.")
    for target in other_targets:
        historical_packages = packages_by_identity.get(target.matrix_identity_version_id, [])
        if (
            len(historical_packages) != 1
            or historical_packages[0].version != 1
            or historical_packages[0].generation_type != GenerationType.ORIGINAL.value
            or historical_packages[0].parent_package_id is not None
            or historical_packages[0].rewrite_type is not None
        ):
            raise _invalid_worker_success(
                "A succeeded target must retain exactly one original version-one package."
            )

    rotations_by_target_id = {}
    for target_id, result in results_by_target_id.items():
        target = running_targets[target_id]
        rotation = result.rotation
        if (
            rotation is None
            or all(attempt is not rotation for attempt in result.rotation_attempts)
            or rotation.requires_manual_review
            or rotation.agent_id != agent_id
            or rotation.task_id != task_id
            or rotation.matrix_identity_version_id != target.matrix_identity_version_id
            or rotation.task_date != bundle.task.task_date
        ):
            raise _invalid_worker_success(
                "Worker results require trusted rotation facts for the owned task target."
            )
        rotations_by_target_id[target_id] = rotation

    await _validate_success_citations(
        db,
        agent_id=agent_id,
        knowledge_snapshots=bundle.knowledge_snapshots,
        results_by_target_id=results_by_target_id,
    )

    checkpoint = deepcopy(bundle.task.checkpoint_json)
    existing_steps = checkpoint.get("completed_steps", [])
    normalized_steps = [step.strip() for step in completed_steps]
    checkpoint["stage"] = DailyTaskStatus.SUCCEEDED.value
    checkpoint["completed_steps"] = list(dict.fromkeys([*existing_steps, *normalized_steps]))
    completion_time = datetime.now(timezone.utc)
    completed_task = await db.execute(
        update(DailyContentTask)
        .where(
            DailyContentTask.id == task_id,
            DailyContentTask.agent_id == agent_id,
            DailyContentTask.status == DailyTaskStatus.RUNNING.value,
            DailyContentTask.retry_count == expected_task_retry_count,
        )
        .values(
            status=DailyTaskStatus.SUCCEEDED.value,
            checkpoint_json=checkpoint,
            current_step=normalized_steps[-1],
            error_step=None,
            error_summary=None,
            completed_at=completion_time,
        )
    )
    if completed_task.rowcount != 1:
        await db.rollback()
        raise _invalid_worker_success("The daily content task completion was already claimed.")

    try:
        new_packages: dict[int, MarketingContentPackage] = {}
        for target_id, result in results_by_target_id.items():
            target = running_targets[target_id]
            package = MarketingContentPackage(
                agent_id=agent_id,
                task_id=task_id,
                matrix_identity_version_id=target.matrix_identity_version_id,
                playbook_version_id=bundle.task.playbook_version_id,
                parent_package_id=None,
                script_id=None,
                version=1,
                generation_type=GenerationType.ORIGINAL.value,
                rewrite_type=None,
                status=result.status.value,
                content_json=deepcopy(result.platform_neutral_ir),
                generation_params_json=deepcopy(bundle.task.generation_params_json),
                compliance_json=_serialize_compliance(result),
                similarity_json={},
            )
            db.add(package)
            new_packages[target_id] = package
        await db.flush()

        for target_id, result in results_by_target_id.items():
            package = new_packages[target_id]
            db.add(
                ContentRotationRecord(
                    package_id=package.id,
                    **rotations_by_target_id[target_id].persistence_facts,
                )
            )
            db.add_all(
                [
                    ContentCitation(
                        package_id=package.id,
                        agent_id=agent_id,
                        generation_id=citation["generation_id"],
                        knowledge_base_id=citation["knowledge_base_id"],
                        knowledge_base_revision=citation["knowledge_base_revision"],
                        knowledge_document_id=citation["document_id"],
                        knowledge_chunk_id=citation["chunk_id"],
                        source_label=citation["source_label"],
                        excerpt=citation["excerpt"],
                        matched_fragment_count=citation["matched_fragment_count"],
                        used_fragment_count=citation["used_fragment_count"],
                        retrieval_json={},
                    )
                    for citation in result.actual_citations
                ]
            )
        await db.flush()

        for target_id, target in running_targets.items():
            completed_target = await db.execute(
                update(DailyContentTaskTarget)
                .where(
                    DailyContentTaskTarget.id == target_id,
                    DailyContentTaskTarget.task_id == task_id,
                    DailyContentTaskTarget.agent_id == agent_id,
                    DailyContentTaskTarget.status == DailyTaskStatus.RUNNING.value,
                    DailyContentTaskTarget.retry_count == expected_target_retry_counts[target_id],
                )
                .values(
                    status=DailyTaskStatus.SUCCEEDED.value,
                    current_step=normalized_steps[-1],
                    error_summary=None,
                )
            )
            if completed_target.rowcount != 1:
                raise _invalid_worker_success(
                    "A target is no longer in the claimed worker attempt."
                )
        await db.commit()
    except Exception:
        await db.rollback()
        raise

    db.expire_all()
    recorded = await get_owned_daily_task_bundle(db, agent_id=agent_id, task_id=task_id)
    if recorded is None:
        raise RuntimeError("Completed daily content task could not be reloaded.")
    return recorded
