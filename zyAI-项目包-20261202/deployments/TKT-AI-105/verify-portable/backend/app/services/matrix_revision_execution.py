"""Local-only revision execution orchestration.

This adapter never calls an LLM, queues work, charges an account, or publishes.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import hashlib
import json
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.services.content_daily_tasks import (
    DailyContentPackageDetail,
    DailyTaskServiceError,
    get_owned_daily_content_package,
    persist_owned_daily_content_revision_result,
    preflight_owned_daily_content_revision,
)
from app.services.content_marketing_contract import (
    ContractErrorCode,
    IdempotencyAction,
    make_idempotency_scope,
)
from app.services.matrix_revisions import (
    RevisionIntent,
    RevisionIntentViolation,
    RevisionResultCandidate,
    build_revision_result_candidate,
)


class RevisionExecutionViolation(ValueError):
    def __init__(self, code: str, message: str, *, http_status: int = 409):
        super().__init__(message)
        self.code = code
        self.http_status = http_status


def build_mock_revision_result_candidate(
    *,
    agent_id: int,
    parent_package: Mapping[str, Any],
    intent: RevisionIntent,
    expected_parent_version: int,
    idempotency_key: str,
    title: str,
    body_sections: Sequence[str],
    citations: Sequence[Mapping[str, Any]],
) -> RevisionResultCandidate:
    if parent_package.get("version") != expected_parent_version:
        raise RevisionExecutionViolation(
            "REVISION_EXECUTION_PARENT_VERSION_CONFLICT",
            "The confirmed parent no longer matches expected_parent_version.",
        )
    seed = json.dumps(
        {
            "agent_id": agent_id,
            "task_id": intent.task_id,
            "parent_package_id": intent.parent_package_id,
            "expected_parent_version": expected_parent_version,
            "revision_type": intent.rewrite_type.value,
            "instruction": intent.instruction,
            "idempotency_key": idempotency_key,
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    generation_id = f"mock-revision-{hashlib.sha256(seed.encode('utf-8')).hexdigest()}"
    retrieval_fragments = [
        {**dict(citation), "generation_id": generation_id} for citation in citations
    ]
    return build_revision_result_candidate(
        intent=intent,
        parent_package=parent_package,
        authenticated_agent_id=agent_id,
        content_generation_id=generation_id,
        title=title,
        body_sections=body_sections,
        retrieval_fragments=retrieval_fragments,
    )


async def execute_owned_daily_content_revision(
    db: AsyncSession,
    *,
    agent_id: int,
    task_id: int,
    package_id: int,
    revision_type: str,
    instruction: str,
    expected_parent_version: int,
    idempotency_key: str,
) -> DailyContentPackageDetail:
    make_idempotency_scope(
        authenticated_agent_id=agent_id,
        action=IdempotencyAction.REWRITE_PACKAGE,
        idempotency_key=idempotency_key,
    )
    if settings.llm_provider != "mock":
        raise RevisionExecutionViolation(
            "REVISION_EXECUTION_PROVIDER_UNAVAILABLE",
            "Revision execution is authorized only for the local mock provider.",
        )

    intent = await preflight_owned_daily_content_revision(
        db,
        agent_id=agent_id,
        task_id=task_id,
        package_id=package_id,
        revision_type=revision_type,
        instruction=instruction,
    )
    detail = await get_owned_daily_content_package(
        db,
        agent_id=agent_id,
        task_id=task_id,
        package_id=package_id,
    )
    parent = detail.node.package
    if parent.version != expected_parent_version:
        raise DailyTaskServiceError(
            ContractErrorCode.INVALID_PACKAGE_TRANSITION,
            "The confirmed parent no longer matches expected_parent_version.",
            http_status=409,
        )

    content = parent.content_json
    parent_facts = {
        "id": parent.id,
        "agent_id": parent.agent_id,
        "task_id": parent.task_id,
        "matrix_identity_version_id": parent.matrix_identity_version_id,
        "playbook_version_id": parent.playbook_version_id,
        "parent_package_id": parent.parent_package_id,
        "version": parent.version,
        "generation_type": parent.generation_type,
        "status": parent.status,
    }
    citations = [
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
    ]
    try:
        candidate = build_mock_revision_result_candidate(
            agent_id=agent_id,
            parent_package=parent_facts,
            intent=intent,
            expected_parent_version=expected_parent_version,
            idempotency_key=idempotency_key.strip(),
            title=content.get("title") if isinstance(content, dict) else "",
            body_sections=content.get("body_sections", ()) if isinstance(content, dict) else (),
            citations=citations,
        )
    except (RevisionIntentViolation, TypeError, ValueError) as exc:
        if isinstance(exc, RevisionExecutionViolation):
            raise
        raise RevisionExecutionViolation(
            "REVISION_EXECUTION_FROZEN_FACTS_INVALID",
            "The confirmed parent does not contain valid frozen revision facts.",
        ) from exc

    return await persist_owned_daily_content_revision_result(
        db,
        agent_id=agent_id,
        task_id=task_id,
        package_id=package_id,
        idempotency_key=idempotency_key,
        candidate=candidate,
    )
