from copy import deepcopy
from dataclasses import replace

import pytest

import app.services.matrix_revisions as revisions
from app.services.content_marketing_contract import (
    ContentContractViolation,
    ContentPackageStatus,
    GenerationType,
    RewriteType,
)
from app.services.matrix_revisions import (
    RevisionIntentViolation,
    create_revision_intent,
)


PARENT_PACKAGE = {
    "id": 41,
    "task_id": 12,
    "matrix_identity_version_id": 7,
    "playbook_version_id": 3,
    "content_json": {
        "title": "原稿标题",
        "body_sections": ["原稿第一段", "原稿第二段"],
    },
    "citations": [{"generation_id": "gen-original"}],
}

TRUSTED_PARENT_PACKAGE = {
    **PARENT_PACKAGE,
    "agent_id": 7,
    "version": 1,
    "generation_type": "original",
    "parent_package_id": None,
    "status": "confirmed",
}
ACTUAL_CITATION = {
    "generation_id": "gen-rewrite-1",
    "knowledge_base_id": 2,
    "knowledge_base_revision": 4,
    "document_id": 5,
    "chunk_id": 6,
    "source_label": "retrieved-source",
    "excerpt": "A fragment actually used by this rewrite.",
    "matched_fragment_count": 2,
    "used_fragment_count": 1,
}


def _trusted_intent(rewrite_type=RewriteType.CONDENSE):
    return create_revision_intent(
        parent_package=TRUSTED_PARENT_PACKAGE,
        rewrite_type=rewrite_type,
        request={"instruction": "Rewrite without changing ownership or evidence."},
    )


def _build_result(**overrides):
    arguments = {
        "intent": _trusted_intent(),
        "parent_package": TRUSTED_PARENT_PACKAGE,
        "authenticated_agent_id": 7,
        "content_generation_id": "gen-rewrite-1",
        "title": "Rewritten title",
        "body_sections": ["Rewritten body."],
        "retrieval_fragments": [ACTUAL_CITATION],
    }
    arguments.update(overrides)
    return revisions.build_revision_result_candidate(**arguments)


@pytest.mark.parametrize("rewrite_type", list(RewriteType))
def test_each_rewrite_type_creates_only_a_new_child_version_intent(rewrite_type):
    original = deepcopy(PARENT_PACKAGE)

    intent = create_revision_intent(
        parent_package=PARENT_PACKAGE,
        rewrite_type=rewrite_type,
        request={"instruction": "请按该类型调整"},
    )

    assert intent.parent_package_id == PARENT_PACKAGE["id"]
    assert intent.matrix_identity_version_id == PARENT_PACKAGE["matrix_identity_version_id"]
    assert intent.rewrite_type == rewrite_type
    assert intent.generation_type == GenerationType.REWRITE
    assert intent.status == ContentPackageStatus.DRAFT
    assert PARENT_PACKAGE == original
    assert not hasattr(intent, "content_json")
    assert not hasattr(intent, "citations")


def test_unknown_rewrite_type_is_rejected():
    with pytest.raises(RevisionIntentViolation) as error:
        create_revision_intent(
            parent_package=PARENT_PACKAGE,
            rewrite_type="polish",
            request={"instruction": "润色"},
        )

    assert error.value.code == "REVISION_TYPE_INVALID"


@pytest.mark.parametrize("missing_field", ["id", "matrix_identity_version_id"])
def test_missing_parent_or_account_fact_is_rejected(missing_field):
    parent = deepcopy(PARENT_PACKAGE)
    del parent[missing_field]

    with pytest.raises(RevisionIntentViolation) as error:
        create_revision_intent(
            parent_package=parent,
            rewrite_type=RewriteType.CONDENSE,
            request={"instruction": "精简"},
        )

    assert error.value.code == "REVISION_PARENT_FACTS_INCOMPLETE"


@pytest.mark.parametrize(
    "payload",
    [
        {"instruction": "覆盖原稿", "content_json": {"title": "伪造新标题"}},
        {"instruction": "覆盖父版本", "options": {"parent_package_id": 99}},
        {"instruction": "夹带计费", "options": [{"billing": {"charge": 100}}]},
    ],
)
def test_original_overwrite_or_billing_fields_are_rejected_at_any_depth(payload):
    with pytest.raises(RevisionIntentViolation) as error:
        create_revision_intent(
            parent_package=PARENT_PACKAGE,
            rewrite_type=RewriteType.REFRESH,
            request=payload,
        )

    assert error.value.code == "REVISION_FIELD_FORBIDDEN"


@pytest.mark.parametrize(
    "payload",
    [
        {"instruction": "夹带身份", "options": {"agent_id": 999}},
        {"instruction": "夹带发布", "steps": [{"publish_now": True}]},
    ],
)
def test_identity_or_publication_fields_reuse_contract_rejection(payload):
    with pytest.raises(ContentContractViolation):
        create_revision_intent(
            parent_package=PARENT_PACKAGE,
            rewrite_type=RewriteType.STRONGER_HOOK,
            request=payload,
        )


@pytest.mark.parametrize(
    "payload",
    [
        {"instruction": "精简", "extra": True},
        {"instruction": "精简", "options": {"mode": "silent"}},
        {"instruction_typo": "精简"},
        {},
    ],
)
def test_request_requires_exact_instruction_only_whitelist(payload):
    with pytest.raises(RevisionIntentViolation) as error:
        create_revision_intent(
            parent_package=PARENT_PACKAGE,
            rewrite_type=RewriteType.CONDENSE,
            request=payload,
        )

    assert error.value.code == "REVISION_REQUEST_FIELDS_INVALID"


@pytest.mark.parametrize("rewrite_type", list(RewriteType))
def test_each_rewrite_result_returns_strict_trusted_child_facts_without_mutating_parent(
    rewrite_type,
):
    parent_before = deepcopy(TRUSTED_PARENT_PACKAGE)
    intent = _trusted_intent(rewrite_type)

    candidate = _build_result(intent=intent)

    assert candidate.agent_id == 7
    assert candidate.parent_package_id == 41
    assert candidate.parent_version == 1
    assert candidate.generation_id == "gen-rewrite-1"
    assert candidate.instruction == intent.instruction
    assert candidate.rewrite_type == rewrite_type
    assert candidate.generation_type == GenerationType.REWRITE
    assert candidate.status == ContentPackageStatus.READY_FOR_REVIEW
    assert candidate.actual_citations == (ACTUAL_CITATION,)
    assert set(candidate.persistence_facts) == {
        "agent_id",
        "task_id",
        "matrix_identity_version_id",
        "playbook_version_id",
        "parent_package_id",
        "expected_parent_version",
        "generation_id",
        "instruction",
        "generation_type",
        "rewrite_type",
        "status",
        "content_json",
        "compliance_json",
        "actual_citations",
    }
    assert candidate.persistence_facts["content_json"] == {
        "title": "Rewritten title",
        "body_sections": ["Rewritten body."],
    }
    assert candidate.persistence_facts["compliance_json"] == {
        "publishable": True,
        "status": "ready_for_review",
        "blocked_claims": [],
        "actual_citations": [ACTUAL_CITATION],
    }
    assert TRUSTED_PARENT_PACKAGE == parent_before


@pytest.mark.parametrize(
    ("parent_update", "authenticated_agent_id"),
    [
        ({"agent_id": 8}, 7),
        ({}, 8),
        ({"agent_id": True}, 1),
    ],
)
def test_cross_agent_parent_or_authenticated_agent_is_rejected(
    parent_update,
    authenticated_agent_id,
):
    with pytest.raises(RevisionIntentViolation) as error:
        _build_result(
            parent_package={**TRUSTED_PARENT_PACKAGE, **parent_update},
            authenticated_agent_id=authenticated_agent_id,
        )

    assert error.value.code == "REVISION_RESULT_OWNERSHIP_INVALID"


@pytest.mark.parametrize(
    "intent_update",
    [
        {"parent_package_id": 99},
        {"task_id": 99},
        {"matrix_identity_version_id": 99},
        {"playbook_version_id": 99},
    ],
)
def test_intent_and_parent_chain_binding_mismatch_is_rejected(intent_update):
    with pytest.raises(RevisionIntentViolation) as error:
        _build_result(intent=replace(_trusted_intent(), **intent_update))

    assert error.value.code == "REVISION_RESULT_PARENT_MISMATCH"


@pytest.mark.parametrize(
    "parent_update",
    [
        {"version": 2, "parent_package_id": None},
        {"version": 1, "parent_package_id": 30},
        {"version": 2, "parent_package_id": 41},
        {"status": "draft"},
    ],
)
def test_missing_or_self_referencing_parent_link_is_rejected(parent_update):
    with pytest.raises(RevisionIntentViolation) as error:
        _build_result(parent_package={**TRUSTED_PARENT_PACKAGE, **parent_update})

    assert error.value.code == "REVISION_RESULT_PARENT_CHAIN_INVALID"


def test_citation_from_another_generation_is_rejected():
    with pytest.raises(RevisionIntentViolation) as error:
        _build_result(
            retrieval_fragments=[{**ACTUAL_CITATION, "generation_id": "gen-another-rewrite"}]
        )

    assert error.value.code == "REVISION_RESULT_CITATION_GENERATION_MISMATCH"


def test_refresh_rechecks_high_risk_claims_and_keeps_real_citations_when_blocked():
    candidate = _build_result(
        intent=_trusted_intent(RewriteType.REFRESH),
        body_sections=["完成课程即可包就业。"],
    )

    assert candidate.status == ContentPackageStatus.COMPLIANCE_BLOCKED
    assert candidate.compliance.publishable is False
    assert [claim.claim_key for claim in candidate.compliance.blocked_claims] == ["implicit-body-1"]
    assert candidate.actual_citations == (ACTUAL_CITATION,)
    assert candidate.persistence_facts["status"] == "compliance_blocked"


@pytest.mark.parametrize(
    "client_fields",
    [
        {"agent_id": 99},
        {"publish_now": True},
        {"content_json": {"title": "overwrite"}},
        {"parent_package_id": 99},
    ],
)
def test_client_identity_publication_or_overwrite_fields_are_rejected(client_fields):
    with pytest.raises(RevisionIntentViolation) as error:
        _build_result(**client_fields)

    assert error.value.code == "REVISION_RESULT_CLIENT_FIELDS_FORBIDDEN"
