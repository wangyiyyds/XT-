"""Minimal independent gate for the frozen PACKAGE-READ frontend contract."""

import hashlib
import json
import re
from pathlib import Path


PROJECT = Path(__file__).parents[1]
FRONTEND = PROJECT / "frontend/src"
EVIDENCE = PROJECT / "frontend/evidence/TKT-AI-101-FE"
SCREENSHOTS = {
    "package-detail-375.png": "DD2D2149249B80128AA9C40ED29A7FDBB8902A89AB586C2491A41798C9D429D7",
    "package-blocked-390.png": "75BCEFD6B70BD8C3F3AB4AB6D25670ECCF180A374711F6D2EC54181BBF42E920",
    "package-list-428.png": "C710F309EBFCBAC6944B0F095CC552557A1C5136E5C93A77B80D4AB519782BCE",
}


def _read(relative: str) -> str:
    return (FRONTEND / relative).read_text(encoding="utf-8")


def test_frontend_consumes_the_frozen_package_read_contract():
    api = _read("api/contentMarketing.ts")
    types = _read("types/contentMarketing.ts")
    task_view = _read("views/content/MatrixDailyTaskView.vue")

    assert re.search(r"tasks/\$\{taskId\}/packages[`?]", api), "package list API is not wired"
    assert re.search(
        r"tasks/\$\{taskId\}/packages/\$\{packageId\}", api
    ), "package detail API is not wired"
    assert re.search(r'citation_state\??:\s*"not_loaded"', types)
    assert re.search(r"citations\??:\s*null", types)
    assert re.search(r"actual_citation_count\??:\s*null", types)
    assert re.search(r'citation_state\??:\s*"loaded"', types)
    assert "parent_package_id" in types and "version" in types
    assert "citations" in task_view and "actual_citation_count" in task_view
    assert "knowledge_snapshots" in task_view, "knowledge snapshots must remain distinct"
    assert all(state in task_view for state in ("loading", "empty", "failed", "partial"))


def test_runtime_evidence_covers_reverse_paths_and_three_widths():
    manifest_path = EVIDENCE / "package-read-measurements.json"
    assert manifest_path.is_file(), "PACKAGE-READ runtime evidence has not been delivered"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    assert manifest["production_data_used"] is False
    assert "one-time SQLite" in manifest["environment"]
    measurements = manifest["measurements"]
    assert [row["viewport_width"] for row in measurements] == [375, 390, 428]
    for row in measurements:
        assert row["scroll_width"] <= row["client_width"]
        assert row["main_scroll_width"] <= row["main_client_width"]
        assert row["fixed_content_bottom_count"] == 0
        assert row["minimum_visible_button_height"] >= 44
        assert row.get("visible_text_complete", row.get("row_overflow_count") == 0) is True
        screenshot = EVIDENCE / row["screenshot"]
        assert screenshot.is_file()
        actual_hash = hashlib.sha256(screenshot.read_bytes()).hexdigest().upper()
        assert actual_hash == SCREENSHOTS[row["screenshot"]]

    detail, blocked, listing = measurements
    assert detail["actual_citation_count"] == 1
    assert blocked["parent_package_visible"] is True
    assert blocked["actual_citation_count"] == 0
    assert listing["package_rows"] == 2
    assert listing["task_citation_state"] == "not_loaded"
    assert listing["detail_initially_absent"] is True
