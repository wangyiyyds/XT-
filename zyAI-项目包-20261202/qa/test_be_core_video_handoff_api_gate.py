import ast
import hashlib
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
FROZEN = {
    "backend/app/schemas.py": "1D675703E35B7F7BF952CD6A8FDC3C4DDE5AC5F05B45E99128EEE1D7C31D11CF",
    "backend/app/services/content_daily_tasks.py": "43DAD0E3D34CFBD675E7F3A1030D3C2C7C7E3FB4B3AB61F2959146F70761B5DF",
    "backend/app/api/routes/content_marketing.py": "01DA6C438A7E2A2A02FDDE8532402A6F86E1859D5797E92A9B298127BBF6A8ED",
    "backend/tests/test_content_daily_tasks.py": "7EF082BA4FD7EED21162DF1411E552F60B7953D86E8FA0FAF74D579761F44507",
}


def _source(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def _function_source(path: str, name: str) -> str:
    source = _source(path)
    tree = ast.parse(source)
    function = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name
    )
    return ast.get_source_segment(source, function) or ""


def test_gate_a_frozen_files_match_exactly() -> None:
    for relative, expected in FROZEN.items():
        actual = hashlib.sha256((ROOT / relative).read_bytes()).hexdigest().upper()
        assert actual == expected, f"{relative}: {actual} != {expected}"


def test_video_handoff_route_and_service_are_authenticated_read_only_intent() -> None:
    schemas = _source("backend/app/schemas.py")
    route = _function_source(
        "backend/app/api/routes/content_marketing.py",
        "get_daily_content_video_handoff_intent",
    )
    service = _function_source(
        "backend/app/services/content_daily_tasks.py",
        "get_owned_daily_content_video_handoff_intent",
    )

    for field in (
        'handoff_state: Literal["intent_ready"]',
        "persisted: Literal[False] = False",
        "script_created: Literal[False] = False",
        "video_task_created: Literal[False] = False",
        "queued: Literal[False] = False",
        "generated: Literal[False] = False",
        "requires_script_plan: Literal[True] = True",
    ):
        assert field in schemas
    assert "current_agent: CurrentAgent" in route
    assert "agent_id=current_agent.id" in route
    assert "MarketingContentVideoHandoffIntentResponse(" in route

    for required in (
        "get_owned_daily_content_package(",
        "_require_owned_package_task(",
        "DailyTaskStatus.PARTIAL.value",
        "DailyTaskStatus.SUCCEEDED.value",
        "target.status != DailyTaskStatus.SUCCEEDED.value",
        '"matrix_identity_agent_id": agent_id',
        '"parent_chain": [',
        '"status": package.status',
        '"confirmed_at": package.confirmed_at',
        '"script_id": package.script_id',
        "build_video_handoff_intent(",
        "authenticated_agent_id=agent_id",
        "http_status=409",
    ):
        assert required in service
    for forbidden_write in (
        "await db.commit(",
        "await db.flush(",
        "await db.execute(",
        "db.add(",
        "db.delete(",
        "Script(",
        "VideoTask(",
    ):
        assert forbidden_write not in service


def test_owner_dynamic_cases_cover_scope_corruption_repeat_and_all_table_zero_write() -> None:
    tests = "backend/tests/test_content_daily_tasks.py"
    repeat = _function_source(
        tests,
        "test_video_handoff_intent_is_repeatable_and_has_zero_database_side_effects",
    )
    scope = _function_source(
        tests,
        "test_video_handoff_intent_requires_auth_and_hides_foreign_packages",
    )
    invalid = _function_source(
        tests,
        "test_video_handoff_intent_rejects_unconfirmed_or_incomplete_server_facts",
    )
    corrupt = _function_source(
        tests,
        "test_video_handoff_intent_fails_closed_on_corrupt_parent_tree",
    )

    for token in (
        "for _ in range(2)",
        '"persisted": False',
        '"script_created": False',
        '"video_task_created": False',
        '"queued": False',
        '"generated": False',
        '"requires_script_plan": True',
        "responses[0].json() == expected",
        "responses[1].json() == expected",
        "_all_table_rows() == database_before",
    ):
        assert token in repeat
    for token in (
        "unauthenticated.status_code == 401",
        "cross_agent.status_code == 404",
        "cross_task.status_code == 404",
        "missing_package.status_code == 404",
        "_all_table_rows() == database_before",
    ):
        assert token in scope
    for token in (
        'package_status="ready_for_review"',
        'package_status="confirmed"',
        "incomplete_target.status = \"failed\"",
        "invalid_identity_package.matrix_identity_version_id",
        "response.status_code == 409",
        "_all_table_rows() == database_before",
    ):
        assert token in invalid
    for token in (
        "package.parent_package_id = foreign_parent_id",
        "response.status_code == 409",
        '"CONTENT_TASK_INVALID_TRANSITION"',
        "_all_table_rows() == database_before",
    ):
        assert token in corrupt
