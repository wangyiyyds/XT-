import ast
import hashlib
from copy import deepcopy
from dataclasses import FrozenInstanceError, replace
from pathlib import Path

import pytest

from app.services.content_marketing_contract import ContentPackageStatus, RewriteType
from app.services.matrix_revisions import (
    RevisionIntentViolation,
    build_revision_result_candidate,
    create_revision_intent,
)


ROOT = Path(__file__).resolve().parents[1]
FROZEN = {
    "backend/app/services/matrix_revisions.py": "129CFD19C631197130D1F5301E1A461637390C0A379AF336FA1F2A09E27E3369",
    "backend/tests/test_matrix_revisions.py": "826B4FE7637C197AE9C84CDDEA51611CD5B5CFFBDBDFACE22C8E0C487898DCFD",
}
PARENT = {
    "id": 401,
    "agent_id": 71,
    "task_id": 91,
    "matrix_identity_version_id": 81,
    "playbook_version_id": 61,
    "version": 4,
    "generation_type": "rewrite",
    "parent_package_id": 301,
    "status": "confirmed",
}
CITATION = {
    "generation_id": "qa-revision-generation-1",
    "knowledge_base_id": 2,
    "knowledge_base_revision": 5,
    "document_id": 7,
    "chunk_id": 11,
    "source_label": "QA retrieved source",
    "excerpt": "This fragment was actually used by the revision.",
    "matched_fragment_count": 1,
    "used_fragment_count": 1,
}


def _intent(rewrite_type: RewriteType = RewriteType.CONDENSE):
    return create_revision_intent(
        parent_package=PARENT,
        rewrite_type=rewrite_type,
        request={"instruction": "Apply the selected revision without changing trusted facts."},
    )


def _candidate(**overrides):
    arguments = {
        "intent": _intent(),
        "parent_package": PARENT,
        "authenticated_agent_id": 71,
        "content_generation_id": "qa-revision-generation-1",
        "title": "QA revised title",
        "body_sections": ["QA revised body."],
        "retrieval_fragments": [CITATION],
    }
    arguments.update(overrides)
    return build_revision_result_candidate(**arguments)


def test_gate_c_frozen_files_and_pure_import_boundary_match() -> None:
    for relative, expected in FROZEN.items():
        actual = hashlib.sha256((ROOT / relative).read_bytes()).hexdigest().upper()
        assert actual == expected, f"{relative}: {actual} != {expected}"

    source = (ROOT / "backend/app/services/matrix_revisions.py").read_text(encoding="utf-8")
    imports = {
        node.module
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.ImportFrom) and node.module
    }
    assert imports <= {
        "__future__",
        "collections.abc",
        "dataclasses",
        "typing",
        "app.services.content_marketing_contract",
        "app.services.matrix_compliance",
        "app.services.matrix_generation",
    }
    for forbidden_runtime in (
        "async def ",
        "await ",
        "SessionLocal(",
        "select(",
        "update(",
        "httpx.",
        "requests.",
        "delay(",
        "apply_async(",
    ):
        assert forbidden_runtime not in source


@pytest.mark.parametrize("rewrite_type", list(RewriteType))
def test_all_four_types_rebuild_trusted_structure_citations_and_compliance(rewrite_type) -> None:
    parent_before = deepcopy(PARENT)
    candidate = _candidate(intent=_intent(rewrite_type))

    assert candidate.rewrite_type is rewrite_type
    assert candidate.status is ContentPackageStatus.READY_FOR_REVIEW
    assert candidate.actual_citations == (CITATION,)
    assert candidate.persistence_facts["content_json"] == {
        "title": "QA revised title",
        "body_sections": ["QA revised body."],
    }
    assert candidate.persistence_facts["compliance_json"]["publishable"] is True
    assert PARENT == parent_before
    with pytest.raises(FrozenInstanceError):
        candidate.title = "overwrite"  # type: ignore[misc]


def test_refresh_blocks_high_risk_claim_but_keeps_real_generation_bound_citation() -> None:
    candidate = _candidate(
        intent=_intent(RewriteType.REFRESH),
        body_sections=["完成课程即可包就业。"],
    )

    assert candidate.status is ContentPackageStatus.COMPLIANCE_BLOCKED
    assert candidate.compliance.publishable is False
    assert candidate.compliance.blocked_claims
    assert candidate.actual_citations == (CITATION,)
    assert candidate.persistence_facts["generation_id"] == CITATION["generation_id"]


@pytest.mark.parametrize(
    ("change", "expected_code"),
    [
        ({"authenticated_agent_id": 72}, "REVISION_RESULT_OWNERSHIP_INVALID"),
        ({"intent": replace(_intent(), task_id=92)}, "REVISION_RESULT_PARENT_MISMATCH"),
        ({"intent": replace(_intent(), parent_package_id=402)}, "REVISION_RESULT_PARENT_MISMATCH"),
        (
            {"retrieval_fragments": [{**CITATION, "generation_id": "foreign-generation"}]},
            "REVISION_RESULT_CITATION_GENERATION_MISMATCH",
        ),
    ],
)
def test_ab_intent_parent_and_generation_mismatches_fail_closed(change, expected_code) -> None:
    with pytest.raises(RevisionIntentViolation) as error:
        _candidate(**change)
    assert error.value.code == expected_code


@pytest.mark.parametrize(
    "client_field",
    [
        {"agent_id": 999},
        {"publish_now": True},
        {"content_json": {"title": "client overwrite"}},
        {"parent_package_id": 999},
    ],
)
def test_client_identity_publish_and_overwrite_fields_fail_closed(client_field) -> None:
    with pytest.raises(RevisionIntentViolation) as error:
        _candidate(**client_field)
    assert error.value.code == "REVISION_RESULT_CLIENT_FIELDS_FORBIDDEN"


def test_expected_parent_version_is_only_cas_fact_not_child_version() -> None:
    candidate = _candidate()
    facts = candidate.persistence_facts

    assert facts["expected_parent_version"] == PARENT["version"] == 4
    assert "version" not in facts
    assert "child_package_id" not in facts
    assert not hasattr(candidate, "version")
