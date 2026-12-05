import ast
import hashlib
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
QA_BACKEND = ROOT / "qa/runtime-revision-persistence-20260803/backend"
FROZEN = {
    "backend/app/services/content_daily_tasks.py": "0079843C8DC1D3697C9D7E53659A409DEBAC99B8B551EA1A2FAF76D77AF27055",
    "backend/tests/test_content_daily_tasks.py": "0F336262F5CE7801E7B376DED92AAAFA9211C62A830F918FA83C9759F9079CD8",
    "backend/app/schemas.py": "1D675703E35B7F7BF952CD6A8FDC3C4DDE5AC5F05B45E99128EEE1D7C31D11CF",
    "backend/app/api/routes/content_marketing.py": "01DA6C438A7E2A2A02FDDE8532402A6F86E1859D5797E92A9B298127BBF6A8ED",
    "backend/app/services/matrix_revisions.py": "129CFD19C631197130D1F5301E1A461637390C0A379AF336FA1F2A09E27E3369",
    "backend/uv.lock": "7FE3F3B8D5192B213E79050E796C7FF59D05DD1300AE1CDFAF45B9A28129DDAA",
}


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def _function_source(path: Path, name: str) -> str:
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source)
    node = next(
        item
        for item in ast.walk(tree)
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name == name
    )
    segment = ast.get_source_segment(source, node)
    assert segment is not None
    return segment


def test_frozen_authoritative_files_and_preserved_qa_copy_match() -> None:
    assert QA_BACKEND.is_dir(), "The preserved QA backend copy is required for isolated execution."
    for relative, expected in FROZEN.items():
        authoritative = ROOT / relative
        copied = QA_BACKEND / Path(relative).relative_to("backend")
        assert _sha(authoritative) == expected, relative
        assert _sha(copied) == expected, f"QA copy drifted: {copied}"


def test_transaction_uses_owned_parent_server_version_and_expected_parent_cas() -> None:
    service = ROOT / "backend/app/services/content_daily_tasks.py"
    body = _function_source(service, "persist_owned_daily_content_revision_result")

    required = (
        "get_owned_daily_content_package(",
        "_require_owned_package_task(",
        "parent.status != ContentPackageStatus.CONFIRMED.value",
        "parent.confirmed_at is None",
        'facts.get("expected_parent_version") != parent.version',
        "MarketingContentPackage.version == candidate.parent_version",
        "MarketingContentPackage.status == ContentPackageStatus.CONFIRMED.value",
        "MarketingContentPackage.confirmed_at.is_not(None)",
        ".values(version=candidate.parent_version)",
        "if parent_cas.rowcount != 1:",
        "child_version = candidate.parent_version + 1",
        "version=child_version",
        "parent_package_id=parent.id",
    )
    for fragment in required:
        assert fragment in body, fragment
    assert 'facts.get("version")' not in body
    assert "candidate.child_version" not in body


def test_idempotency_replay_and_all_failure_paths_are_fail_closed() -> None:
    service = ROOT / "backend/app/services/content_daily_tasks.py"
    body = _function_source(service, "persist_owned_daily_content_revision_result")
    resolver = _function_source(service, "_resolve_existing_revision_result")

    for fragment in (
        '"task_id": task_id',
        '"parent_package_id": package_id',
        '"result": facts',
        "ContentIdempotencyRecord(",
        "status=IdempotencyStatus.IN_PROGRESS.value",
        "record.status = IdempotencyStatus.COMPLETED.value",
        'record.resource_type = "marketing_content_package"',
        "await db.commit()",
        "except IntegrityError",
        "await db.rollback()",
        "except Exception:",
    ):
        assert fragment in body, fragment
    for fragment in (
        "record.request_fingerprint != request_fingerprint",
        "ContractErrorCode.IDEMPOTENCY_CONFLICT",
        "record.status != IdempotencyStatus.COMPLETED.value",
        "ContractErrorCode.IDEMPOTENCY_IN_PROGRESS",
        "package.parent_package_id != parent_package_id",
        "package.generation_type != GenerationType.REWRITE.value",
    ):
        assert fragment in resolver, fragment


def test_persisted_facts_are_exactly_inherited_without_rotation_recalculation() -> None:
    service = ROOT / "backend/app/services/content_daily_tasks.py"
    body = _function_source(service, "persist_owned_daily_content_revision_result")

    for fragment in (
        'content_json=deepcopy(facts["content_json"])',
        "compliance_json=deepcopy(compliance)",
        "similarity_json={}",
        "topic_fingerprint=parent_rotation.topic_fingerprint",
        "angle_key=parent_rotation.angle_key",
        "hook_key=parent_rotation.hook_key",
        "cta_key=parent_rotation.cta_key",
        "column_key=parent_rotation.column_key",
        "case_archetype=parent_rotation.case_archetype",
        "title_structure=parent_rotation.title_structure",
        "similarity_score_minor=parent_rotation.similarity_score_minor",
        'generation_id=citation["generation_id"]',
        'knowledge_chunk_id=citation["chunk_id"]',
        'claim_key=claim["claim_key"]',
        'claim_text=claim["claim_text"]',
        '"claim_type": claim["claim_type"]',
        '"reason_code": claim["reason_code"]',
    ):
        assert fragment in body, fragment

    for forbidden in (
        "select_rotation",
        "choose_rotation",
        "build_topic_fingerprint",
        "calculate_similarity",
        "compute_similarity",
        "Script(",
        "VideoTask(",
        "enqueue",
        "apply_async",
        "httpx.",
        "requests.",
    ):
        assert forbidden not in body, forbidden


def test_owner_eight_cases_cover_reverse_and_zero_residue_contracts() -> None:
    tests = ROOT / "backend/tests/test_content_daily_tasks.py"
    expected = {
        "test_revision_result_persists_exact_child_facts_once_and_replays_same_package": (
            "parent_before",
            "rotation_before",
            "assert await _all_table_rows() == rows_after_first",
            'assert child.generation_type == "rewrite"',
            "candidate.persistence_facts",
        ),
        "test_revision_result_same_key_different_fingerprint_conflicts_without_changes": (
            'replace(candidate, title="Different child")',
            'error.value.code.value == "CONTENT_IDEMPOTENCY_CONFLICT"',
            "assert await _all_table_rows() == database_before",
        ),
        "test_revision_result_hides_cross_agent_and_task_and_rejects_unconfirmed_parent": (
            "agent_id=other",
            "task_id=other_task",
            "cross_agent.value.http_status == 404",
            "cross_task.value.http_status == 404",
            "unconfirmed.value.http_status == 409",
            "assert await _all_table_rows() == database_before",
        ),
        "test_revision_result_rejects_all_candidate_fact_mismatches_without_writes": (
            "agent_id=candidate.agent_id + 1",
            "task_id=candidate.task_id + 1",
            "parent_version=candidate.parent_version + 1",
            'generation_id="wrong-generation"',
            "assert await _all_table_rows() == database_before",
        ),
        "test_revision_result_rejects_task_target_identity_playbook_date_and_parent_corruption": (
            'task.status = "draft"',
            'target.status = "failed"',
            "package.matrix_identity_version_id = second_identity_id",
            "package.playbook_version_id = other_playbook_version_id",
            "rotation.task_date += timedelta(days=1)",
            "package.parent_package_id = foreign_parent_id",
            "assert await _all_table_rows() == database_before",
        ),
        "test_revision_result_same_key_concurrency_returns_one_stable_child": (
            "asyncio.gather(",
            "assert outcomes[0].node.package.id == outcomes[1].node.package.id",
            "assert len(children) == 1",
        ),
        "test_revision_result_cas_race_allows_one_child_and_no_loser_residue": (
            'idempotency_key="revision-cas-race-a"',
            'idempotency_key="revision-cas-race-b"',
            "assert len(successes) == 1",
            "assert len(children) == 1",
            "assert len(rewrite_records) == 1",
        ),
        "test_revision_result_constraint_failure_rolls_back_every_new_row": (
            'status="draft"',
            'version=parent_facts["version"] + 1',
            "assert error.value.http_status == 409",
            "assert await _all_table_rows() == database_before",
        ),
    }
    for name, fragments in expected.items():
        body = _function_source(tests, name)
        for fragment in fragments:
            assert fragment in body, f"{name}: {fragment}"
