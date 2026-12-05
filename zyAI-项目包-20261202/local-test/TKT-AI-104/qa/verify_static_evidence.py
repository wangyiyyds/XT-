from __future__ import annotations

import hashlib
import json
from pathlib import Path


QA_ROOT = Path(__file__).resolve().parent
PACKAGE_ROOT = QA_ROOT.parent
PROJECT_ROOT = PACKAGE_ROOT.parent.parent
FRONTEND_ROOT = PROJECT_ROOT / "frontend"
FRONTEND_CANDIDATE = PACKAGE_ROOT / "frontend"
UI_CANDIDATE = PACKAGE_ROOT / "ui"
QA_BUILD = QA_ROOT / "runtime" / "frontend-build"
OUTPUT = QA_ROOT / "evidence" / "static-evidence.json"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def read_hash_list(path: Path) -> dict[str, str]:
    entries: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        digest, relative = line.split(maxsplit=1)
        entries[relative.replace("\\", "/")] = digest.upper()
    return entries


def hash_tree(root: Path, prefix: str = "") -> dict[str, str]:
    return {
        f"{prefix}{path.relative_to(root).as_posix()}": sha256(path)
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def main() -> int:
    source_before = read_hash_list(FRONTEND_CANDIDATE / "manifests" / "source-before.sha256")
    source_after = read_hash_list(FRONTEND_CANDIDATE / "manifests" / "source-after.sha256")
    require(source_before == source_after, "frontend source-before/source-after drift")
    actual_sources = {relative: sha256(FRONTEND_ROOT / relative) for relative in source_after}
    require(actual_sources == source_after, "authoritative frontend source hash drift")

    frozen_dist = read_hash_list(FRONTEND_CANDIDATE / "manifests" / "dist.sha256")
    candidate_dist = hash_tree(FRONTEND_CANDIDATE / "dist", "dist/")
    qa_build = hash_tree(QA_BUILD, "dist/")
    require(candidate_dist == frozen_dist, "candidate dist hash drift")
    require(qa_build == frozen_dist, "isolated QA build differs from frozen candidate dist")

    frontend_measurements_path = (
        FRONTEND_CANDIDATE / "evidence" / "frontend-responsive-measurements.json"
    )
    frontend_measurements = json.loads(frontend_measurements_path.read_text(encoding="utf-8-sig"))
    frontend_result = frontend_measurements["result"]
    require(frontend_result["widths_checked"] == [375, 390, 428], "FE widths incomplete")
    for key, value in frontend_result.items():
        if key != "widths_checked":
            require(value is True, f"FE responsive assertion failed: {key}")
    for width in ("375", "390", "428"):
        for state, expected_type in (("initial", "password"), ("shown", "text"), ("restored", "password")):
            snapshot = frontend_measurements["widths"][width][state]
            require(snapshot["document"]["scrollWidth"] == int(width), f"FE {width}/{state} overflow")
            require(snapshot["document"]["bodyScrollWidth"] == int(width), f"FE {width}/{state} body overflow")
            require(snapshot["outside"] == [], f"FE {width}/{state} outside elements")
            require(snapshot["fixed"] == [], f"FE {width}/{state} fixed elements")
            require(snapshot["passwordType"] == expected_type, f"FE {width}/{state} password type")
            toggle = snapshot["toggle"]
            require(toggle["width"] >= 44 and toggle["height"] >= 44, f"FE {width}/{state} touch target")
            require(toggle["role"] == "button" and toggle["type"] == "button", f"FE {width}/{state} semantics")
            require(toggle["tabIndex"] == 0, f"FE {width}/{state} keyboard order")

    ui_measurements_path = UI_CANDIDATE / "r1" / "evidence" / "r1-password-toggle-measurements.json"
    ui_measurements = json.loads(ui_measurements_path.read_text(encoding="utf-8-sig"))
    require(ui_measurements["decision"] == "APPROVE", "UI R1 decision is not APPROVE")
    require(
        ui_measurements["candidate"]["frontend_manifest_sha256"].upper()
        == sha256(FRONTEND_CANDIDATE / "manifest.json"),
        "UI evidence does not bind frozen FE manifest",
    )
    for key, value in ui_measurements["result"].items():
        require(value is True, f"UI responsive assertion failed: {key}")
    screenshot_hashes: dict[str, str] = {}
    for width in ("375", "390", "428"):
        measurement = ui_measurements["widths"][width]
        require(measurement["document_scroll_width"] == measurement["document_client_width"], f"UI {width} overflow")
        require(measurement["body_scroll_width"] == int(width), f"UI {width} body overflow")
        require(measurement["outside_elements"] == 0, f"UI {width} outside elements")
        toggle = measurement["toggle"]
        require(toggle["tag"] == "BUTTON" and toggle["type"] == "button", f"UI {width} semantics")
        require(toggle["width"] >= 44 and toggle["height"] >= 44, f"UI {width} touch target")
        require(toggle["tab_index"] == 0, f"UI {width} keyboard order")
        require(toggle["initial_aria_label"] != toggle["activated_aria_label"], f"UI {width} dynamic label")
        require(toggle["initial_password_type"] == "password", f"UI {width} initial password type")
        require(toggle["activated_password_type"] == "text", f"UI {width} activated password type")
        require(toggle["restored_password_type"] == "password", f"UI {width} restored password type")
        screenshot = measurement["screenshot"]
        actual = sha256(UI_CANDIDATE / screenshot["path"])
        require(actual == screenshot["sha256"].upper(), f"UI {width} screenshot hash drift")
        screenshot_hashes[width] = actual

    result = {
        "ticket_id": "TKT-AI-104-QA",
        "status": "passed",
        "source_files_checked": len(source_after),
        "dist_files_checked": len(frozen_dist),
        "isolated_build_matches_frozen_dist": True,
        "frontend_measurements_sha256": sha256(frontend_measurements_path),
        "ui_measurements_sha256": sha256(ui_measurements_path),
        "ui_screenshot_sha256": screenshot_hashes,
        "widths": [375, 390, 428],
        "responsive": {
            "horizontal_overflow": False,
            "outside_elements": 0,
            "fixed_obstruction": False,
            "minimum_touch_target": "44x44",
            "native_button": True,
            "tab_index_zero": True,
            "dynamic_accessible_name": True,
            "password_toggle_and_restore": True,
        },
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
