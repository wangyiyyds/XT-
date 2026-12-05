import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def _function_source(path: Path, name: str) -> str:
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source)
    function = next(
        node
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == name
    )
    return ast.get_source_segment(source, function) or ""


def test_confirmation_write_is_server_owned_and_narrow() -> None:
    schemas = (ROOT / "backend/app/schemas.py").read_text(encoding="utf-8")
    route = _function_source(
        ROOT / "backend/app/api/routes/content_marketing.py",
        "confirm_daily_content_package",
    )
    service = _function_source(
        ROOT / "backend/app/services/content_daily_tasks.py",
        "confirm_owned_daily_content_package",
    )

    assert 'model_config = ConfigDict(extra="forbid")' in schemas
    assert (
        "class MarketingContentPackageConfirmRequest(StrictRequestModel):\n    pass"
        in schemas
    )
    assert "_payload: MarketingContentPackageConfirmRequest" in route
    assert "response_model=MarketingContentPackageDetailResponse" in (
        ROOT / "backend/app/api/routes/content_marketing.py"
    ).read_text(encoding="utf-8")
    assert "agent_id=current_agent.id" in route
    assert "datetime.now(timezone.utc)" in service
    for condition in (
        "MarketingContentPackage.id == package_id",
        "MarketingContentPackage.agent_id == agent_id",
        "MarketingContentPackage.task_id == task_id",
        "MarketingContentPackage.status == ContentPackageStatus.READY_FOR_REVIEW.value",
        "MarketingContentPackage.confirmed_at.is_(None)",
        "status=ContentPackageStatus.CONFIRMED.value",
        "confirmed_at=confirmation_time",
    ):
        assert condition in service
    assert "await db.commit()" in service
    assert service.count("await db.rollback()") >= 2
    for forbidden_write in (
        "ContentCitation(",
        "ContentRotationRecord(",
        "ContentClaimEvidence(",
        "DailyContentTask(",
        "DailyContentTaskTarget(",
    ):
        assert forbidden_write not in service


def test_owner_tests_cover_confirmation_contract_and_zero_side_effects() -> None:
    tests = ROOT / "backend/tests/test_content_daily_tasks.py"
    success = _function_source(
        tests,
        "test_package_confirm_is_concurrent_idempotent_and_preserves_package_facts",
    )
    scope = _function_source(
        tests,
        "test_package_confirm_requires_empty_body_and_hides_foreign_packages",
    )
    invalid = _function_source(
        tests,
        "test_package_confirm_rejects_invalid_state_and_compliance_without_changes",
    )
    corrupt = _function_source(
        tests,
        "test_package_confirm_fails_closed_on_corrupt_parent_tree",
    )

    for token in (
        "asyncio.gather",
        "json={}",
        "responses[0].json() == responses[1].json() == replay.json()",
        'confirmed["confirmed_at"] is not None',
        '"content_json"',
        '"citations"',
        "_all_table_row_counts() == before_counts",
        "rotation_before",
        "task_after.updated_at == task_updated_at",
    ):
        assert token in success
    for token in (
        "missing_body.status_code == 422",
        "client_owned.status_code == 422",
        "unauthenticated.status_code == 401",
        "cross_agent.status_code == 404",
        "cross_task.status_code == 404",
        "missing_package.status_code == 404",
        "_all_table_row_counts() == before_counts",
    ):
        assert token in scope
    for token in (
        '("draft", "evidence_required", "compliance_blocked")',
        '"confirm-ready-with-time"',
        '"confirm-confirmed-without-time"',
        '"publishable": False',
        'invalid_task_row.status = "draft"',
        'invalid_target_row.status = "failed"',
        "response.status_code == 409",
        "_all_table_row_counts() == before_counts",
    ):
        assert token in invalid
    for token in (
        "package.parent_package_id = foreign_parent_id",
        "response.status_code == 409",
        'package_after.status == "ready_for_review"',
        "package_after.confirmed_at is None",
        "_all_table_row_counts() == before_counts",
    ):
        assert token in corrupt
