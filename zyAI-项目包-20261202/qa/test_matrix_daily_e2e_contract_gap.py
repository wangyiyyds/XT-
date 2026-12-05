import os
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
QA_DB = ROOT / "qa/evidence/TKT-AI-101-E2E/matrix-daily-e2e.db"
os.environ["ENVIRONMENT"] = "test"
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{QA_DB.as_posix()}"
os.environ["SMS_PROVIDER"] = "console"
os.environ["LLM_PROVIDER"] = "mock"
os.environ["JWT_SECRET"] = "qa-e2e-local-secret-with-thirty-two-characters"

from app.main import app  # noqa: E402


def test_trusted_revision_persistence_is_reachable_through_http() -> None:
    """The final E2E cannot substitute a direct service call for an HTTP step."""
    routes = {
        (method, route.path) for route in app.routes for method in getattr(route, "methods", set())
    }
    preflight = (
        "POST",
        "/api/v1/content-marketing/tasks/{task_id}/packages/{package_id}/revision-preflight",
    )
    assert preflight in routes

    persistence_routes = sorted(
        (method, path)
        for method, path in routes
        if method == "POST"
        and "/packages/{package_id}/" in path
        and "revision" in path
        and not path.endswith("/revision-preflight")
    )
    assert persistence_routes, (
        "Missing authenticated HTTP route for trusted revision-result persistence; "
        "the only revision route is zero-side-effect revision-preflight, while "
        "persist_owned_daily_content_revision_result is callable only from service tests."
    )
