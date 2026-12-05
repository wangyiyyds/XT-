"""Validate the explicitly synthetic TKT-AI-104 local-test fixture."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent
CITATION_FIELDS = {
    "generation_id",
    "knowledge_base_id",
    "knowledge_base_revision",
    "document_id",
    "chunk_id",
    "source_label",
    "excerpt",
    "matched_fragment_count",
    "used_fragment_count",
}
REWRITE_TYPES = {"condense", "stronger_hook", "audience_resonance", "refresh"}
PACKAGE_STATUSES = {
    "draft",
    "evidence_required",
    "compliance_blocked",
    "ready_for_review",
    "confirmed",
}
EXPECTED_SCENARIOS = {
    "agent_a_own_package_allowed",
    "agent_b_own_package_allowed",
    "cross_agent_package_hidden",
    "knowledge_selection_not_citation",
    "unused_retrieval_not_citation",
    "citation_generation_mismatch_rejected",
    "refresh_high_risk_blocked",
    "script_handoff_intent_only",
}
EXPECTED_HASH_FILES = {
    "README.md",
    "fixtures.json",
    "test_validate_fixture.py",
    "validate_fixture.py",
}
FORBIDDEN_KEYS = {
    "access_token",
    "api_key",
    "billing_id",
    "cookie",
    "password",
    "phone",
    "platform_account_id",
    "publish_now",
    "real_account_id",
    "secret",
}


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _require_synthetic(errors: list[str], path: str, value: Any) -> None:
    if not isinstance(value, dict) or value.get("synthetic") is not True:
        errors.append(f"{path}.synthetic must be true")


def _check_forbidden_keys(errors: list[str], value: Any, path: str = "fixture") -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            if key.lower() in FORBIDDEN_KEYS:
                errors.append(f"{path}.{key} is forbidden in a synthetic fixture")
            _check_forbidden_keys(errors, child, f"{path}.{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            _check_forbidden_keys(errors, child, f"{path}[{index}]")


def _validate_citation(
    errors: list[str], citation: Any, generation_id: str, path: str
) -> None:
    if not isinstance(citation, dict):
        errors.append(f"{path} must be an object")
        return
    if set(citation) != CITATION_FIELDS:
        errors.append(f"{path} must contain exactly the frozen citation fields")
    if citation.get("generation_id") != generation_id:
        errors.append(f"{path}.generation_id must match its package generation_id")
    matched = citation.get("matched_fragment_count")
    used = citation.get("used_fragment_count")
    if not _is_int(used) or used < 1:
        errors.append(f"{path}.used_fragment_count must be at least 1")
    if not _is_int(matched) or not _is_int(used) or matched < used:
        errors.append(f"{path}.matched_fragment_count must cover used fragments")
    if "SYNTHETIC" not in str(citation.get("source_label", "")):
        errors.append(f"{path}.source_label must be explicitly SYNTHETIC")
    if "SYNTHETIC" not in str(citation.get("excerpt", "")):
        errors.append(f"{path}.excerpt must be explicitly SYNTHETIC")


def _validate_packages(
    errors: list[str], payload: dict[str, Any], tasks: dict[int, dict[str, Any]]
) -> dict[int, dict[str, Any]]:
    packages = payload.get("packages")
    if not isinstance(packages, list):
        errors.append("packages must be a list")
        return {}

    indexed: dict[int, dict[str, Any]] = {}
    generation_ids: set[str] = set()
    for index, package in enumerate(packages):
        path = f"packages[{index}]"
        _require_synthetic(errors, path, package)
        if not isinstance(package, dict):
            continue
        package_id = package.get("id")
        if not _is_int(package_id) or package_id in indexed:
            errors.append(f"{path}.id must be a unique integer")
            continue
        indexed[package_id] = package

        generation_id = package.get("generation_id")
        if not isinstance(generation_id, str) or not generation_id.startswith(
            "synthetic-"
        ):
            errors.append(f"{path}.generation_id must be explicitly synthetic")
        elif generation_id in generation_ids:
            errors.append(f"{path}.generation_id must be unique")
        generation_ids.add(generation_id)

        task = tasks.get(package.get("task_id"))
        if task is None:
            errors.append(f"{path}.task_id must reference a synthetic task")
        else:
            ownership = (
                package.get("agent_id") == task.get("agent_id")
                and package.get("matrix_identity_agent_id") == task.get("agent_id")
                and package.get("matrix_identity_version_id")
                in task.get("matrix_identity_version_ids", [])
                and package.get("playbook_version_id")
                == task.get("playbook_version_id")
            )
            if not ownership:
                errors.append(
                    f"{path} ownership facts must match its task and identity"
                )

        generation_type = package.get("generation_type")
        rewrite_type = package.get("rewrite_type")
        if generation_type == "original":
            if rewrite_type is not None or package.get("parent_package_id") is not None:
                errors.append(
                    f"{path} original package cannot have rewrite or parent facts"
                )
            if package.get("version") != 1:
                errors.append(f"{path} original package version must be 1")
        elif generation_type == "rewrite":
            if rewrite_type not in REWRITE_TYPES:
                errors.append(
                    f"{path}.rewrite_type is not one of the frozen four types"
                )
        else:
            errors.append(f"{path}.generation_type must be original or rewrite")

        status = package.get("status")
        if status not in PACKAGE_STATUSES:
            errors.append(f"{path}.status is invalid")
        if status == "confirmed" and not package.get("confirmed_at"):
            errors.append(f"{path}.confirmed_at is required for confirmed content")
        if status != "confirmed" and package.get("confirmed_at") is not None:
            errors.append(f"{path}.confirmed_at must be null unless confirmed")
        if package.get("script_id") is not None:
            errors.append(
                f"{path}.script_id must remain null in a pure handoff fixture"
            )

        content = package.get("content_json")
        if not isinstance(content, dict):
            errors.append(f"{path}.content_json must be an object")
        else:
            title = content.get("title")
            sections = content.get("body_sections")
            if not isinstance(title, str) or "SYNTHETIC" not in title:
                errors.append(f"{path}.content_json.title must be explicitly SYNTHETIC")
            if (
                not isinstance(sections, list)
                or not sections
                or not all(
                    isinstance(section, str) and "SYNTHETIC" in section
                    for section in sections
                )
            ):
                errors.append(
                    f"{path}.content_json.body_sections must be synthetic text"
                )

        compliance = package.get("compliance_json")
        citations = package.get("actual_citations")
        if not isinstance(compliance, dict):
            errors.append(f"{path}.compliance_json must be an object")
        elif compliance.get("actual_citations") != citations:
            errors.append(
                f"{path}.actual_citations must equal compliance citation facts"
            )
        if not isinstance(citations, list):
            errors.append(f"{path}.actual_citations must be a list")
        else:
            for citation_index, citation in enumerate(citations):
                _validate_citation(
                    errors,
                    citation,
                    generation_id,
                    f"{path}.actual_citations[{citation_index}]",
                )

        if rewrite_type == "refresh":
            blocked = (
                status == "compliance_blocked"
                and isinstance(compliance, dict)
                and compliance.get("publishable") is False
                and bool(compliance.get("blocked_claims"))
            )
            if not blocked:
                errors.append(
                    f"{path} refresh high-risk evidence gate must remain blocked"
                )

    for package_id, package in indexed.items():
        if package.get("generation_type") != "rewrite":
            continue
        parent = indexed.get(package.get("parent_package_id"))
        if parent is None:
            errors.append(f"package {package_id} parent chain is missing")
            continue
        immutable_facts = (
            "task_id",
            "agent_id",
            "matrix_identity_version_id",
            "matrix_identity_agent_id",
            "playbook_version_id",
        )
        if any(package.get(key) != parent.get(key) for key in immutable_facts):
            errors.append(
                f"package {package_id} parent chain changes immutable ownership facts"
            )
        if package.get("version") != parent.get("version", 0) + 1:
            errors.append(
                f"package {package_id} parent chain version is not contiguous"
            )

        seen = {package_id}
        cursor = package
        while cursor.get("parent_package_id") is not None:
            parent_id = cursor.get("parent_package_id")
            if parent_id in seen:
                errors.append(f"package {package_id} parent chain contains a cycle")
                break
            seen.add(parent_id)
            cursor = indexed.get(parent_id, {})
            if not cursor:
                break

    return indexed


def _validate_knowledge_boundary(errors: list[str], payload: dict[str, Any]) -> None:
    boundary = payload.get("knowledge_boundary")
    _require_synthetic(errors, "knowledge_boundary", boundary)
    if not isinstance(boundary, dict):
        return
    _require_synthetic(
        errors,
        "knowledge_boundary.knowledge_selection",
        boundary.get("knowledge_selection"),
    )
    expected = boundary.get("expected_boundary", {})
    if expected != {
        "knowledge_selection_is_citation": False,
        "used_fragment_is_actual_citation": True,
        "unused_fragment_is_actual_citation": False,
    }:
        errors.append(
            "knowledge boundary must distinguish selection, used, and unused facts"
        )
    fragments = boundary.get("retrieval_fragments")
    if not isinstance(fragments, list) or len(fragments) != 2:
        errors.append(
            "knowledge boundary must contain one used and one unused fragment"
        )
        return
    actual_count = 0
    unused_count = 0
    for index, fragment in enumerate(fragments):
        path = f"knowledge_boundary.retrieval_fragments[{index}]"
        _require_synthetic(errors, path, fragment)
        if not isinstance(fragment, dict):
            continue
        facts = fragment.get("citation_facts", {})
        used = facts.get("used_fragment_count")
        expected_actual = fragment.get("expected_actual_citation")
        if expected_actual is True and _is_int(used) and used >= 1:
            actual_count += 1
            _validate_citation(
                errors, facts, facts.get("generation_id"), f"{path}.citation_facts"
            )
        elif expected_actual is False and used == 0:
            unused_count += 1
        else:
            errors.append(
                f"{path} actual-citation expectation conflicts with used count"
            )
    if actual_count != 1 or unused_count != 1:
        errors.append(
            "knowledge boundary must have exactly one actual and one unused fragment"
        )


def _validate_revision_cases(
    errors: list[str], payload: dict[str, Any], packages: dict[int, dict[str, Any]]
) -> None:
    cases = payload.get("revision_cases")
    if not isinstance(cases, list):
        errors.append("revision_cases must be a list")
        return
    if {
        case.get("rewrite_type") for case in cases if isinstance(case, dict)
    } != REWRITE_TYPES:
        errors.append("revision_cases must cover exactly the frozen four rewrite types")
    for index, case in enumerate(cases):
        path = f"revision_cases[{index}]"
        _require_synthetic(errors, path, case)
        if not isinstance(case, dict):
            continue
        parent = packages.get(case.get("parent_package_id"))
        result = packages.get(case.get("result_package_id"))
        valid = (
            parent is not None
            and result is not None
            and result.get("parent_package_id") == parent.get("id")
            and result.get("generation_type") == "rewrite"
            and result.get("rewrite_type") == case.get("rewrite_type")
            and result.get("status") == case.get("expected_status")
            and case.get("expected_parent_unchanged") is True
        )
        if not valid:
            errors.append(
                f"{path} does not match its typed immutable parent/result facts"
            )
        if (
            case.get("rewrite_type") == "refresh"
            and case.get("expected_high_risk_bypass_prevented") is not True
        ):
            errors.append(f"{path} refresh must explicitly prevent high-risk bypass")


def _validate_script_handoffs(
    errors: list[str],
    payload: dict[str, Any],
    packages: dict[int, dict[str, Any]],
    tasks: dict[int, dict[str, Any]],
) -> None:
    handoffs = payload.get("script_handoffs")
    if not isinstance(handoffs, list) or len(handoffs) != 1:
        errors.append("script_handoffs must contain one pure intent")
        return
    for index, handoff in enumerate(handoffs):
        path = f"script_handoffs[{index}]"
        _require_synthetic(errors, path, handoff)
        if not isinstance(handoff, dict):
            continue
        package = packages.get(handoff.get("package_id"))
        task = tasks.get(handoff.get("task_id"))
        eligible = (
            package is not None
            and task is not None
            and package.get("task_id") == task.get("id")
            and package.get("agent_id") == handoff.get("authenticated_agent_id")
            and package.get("status") == "confirmed"
            and bool(package.get("confirmed_at"))
            and package.get("script_id") is None
        )
        if not eligible:
            errors.append(
                f"{path} script handoff source must be confirmed and agent-owned"
            )
            continue
        content = package.get("content_json", {})
        expected_intent = {
            "package_id": package.get("id"),
            "task_id": task.get("id"),
            "topic_id": task.get("topic_id"),
            "matrix_identity_version_id": package.get("matrix_identity_version_id"),
            "title": content.get("title"),
            "body_sections": content.get("body_sections"),
            "requires_script_plan": True,
        }
        if handoff.get("expected_intent") != expected_intent:
            errors.append(
                f"{path} script handoff intent does not match frozen source facts"
            )
        side_effects = handoff.get("expected_side_effects")
        if side_effects != {
            "script_created": False,
            "video_task_created": False,
            "model_called": False,
            "charged": False,
            "published": False,
        }:
            errors.append(f"{path} script handoff must have zero side effects")


def validate_payload(payload: Any) -> list[str]:
    """Return all structural errors; an empty list means the fixture is valid."""
    errors: list[str] = []
    if not isinstance(payload, dict):
        return ["fixture must be a JSON object"]
    if payload.get("schema_version") != 1:
        errors.append("schema_version must be 1")
    _require_synthetic(errors, "fixture", payload)
    notice = payload.get("synthetic_notice")
    if not isinstance(notice, str) or "SYNTHETIC TEST DATA ONLY" not in notice:
        errors.append("synthetic_notice must explicitly identify test-only data")
    _check_forbidden_keys(errors, payload)

    agents = payload.get("agents")
    agent_ids: set[int] = set()
    if not isinstance(agents, list) or len(agents) != 2:
        errors.append("agents must contain exactly synthetic A and B")
    else:
        for index, agent in enumerate(agents):
            _require_synthetic(errors, f"agents[{index}]", agent)
            if isinstance(agent, dict) and _is_int(agent.get("id")):
                agent_ids.add(agent["id"])
        if len(agent_ids) != 2 or {agent.get("key") for agent in agents} != {
            "agent_a",
            "agent_b",
        }:
            errors.append("agents must be distinct agent_a and agent_b records")

    tasks_payload = payload.get("tasks")
    tasks: dict[int, dict[str, Any]] = {}
    if not isinstance(tasks_payload, list) or len(tasks_payload) != 2:
        errors.append("tasks must contain exactly one task per synthetic agent")
    else:
        for index, task in enumerate(tasks_payload):
            path = f"tasks[{index}]"
            _require_synthetic(errors, path, task)
            if not isinstance(task, dict):
                continue
            task_id = task.get("id")
            if not _is_int(task_id) or task_id in tasks:
                errors.append(f"{path}.id must be a unique integer")
                continue
            tasks[task_id] = task
            if task.get("agent_id") not in agent_ids:
                errors.append(
                    f"{path}.agent_id must reference an included synthetic agent"
                )
            if task.get("status") != "succeeded":
                errors.append(f"{path}.status must be succeeded")
            identities = task.get("matrix_identity_version_ids")
            if (
                not isinstance(identities, list)
                or len(identities) != 1
                or not _is_int(identities[0])
            ):
                errors.append(
                    f"{path} must bind exactly one synthetic identity version"
                )
        if {task.get("agent_id") for task in tasks.values()} != agent_ids:
            errors.append("tasks must preserve A/B agent isolation")

    _validate_knowledge_boundary(errors, payload)
    packages = _validate_packages(errors, payload, tasks)
    _validate_revision_cases(errors, payload, packages)
    _validate_script_handoffs(errors, payload, packages, tasks)

    expected_results = payload.get("expected_results")
    if not isinstance(expected_results, list):
        errors.append("expected_results must be a list")
    else:
        for index, result in enumerate(expected_results):
            _require_synthetic(errors, f"expected_results[{index}]", result)
        scenario_ids = {
            result.get("scenario_id")
            for result in expected_results
            if isinstance(result, dict)
        }
        if scenario_ids != EXPECTED_SCENARIOS or len(expected_results) != len(
            EXPECTED_SCENARIOS
        ):
            errors.append(
                "expected_results must cover exactly the required eight scenarios"
            )
    return errors


def validate_sha_manifest(path: Path) -> list[str]:
    errors: list[str] = []
    if not path.is_file():
        return [f"SHA manifest is missing: {path.name}"]
    entries: dict[str, str] = {}
    for line_number, line in enumerate(
        path.read_text(encoding="utf-8").splitlines(), 1
    ):
        parts = line.split("  ", 1)
        if len(parts) != 2 or len(parts[0]) != 64:
            errors.append(f"SHA manifest line {line_number} is malformed")
            continue
        digest, filename = parts
        if any(character not in "0123456789abcdef" for character in digest):
            errors.append(f"SHA manifest line {line_number} has a non-hex digest")
        if filename in entries:
            errors.append(f"SHA manifest repeats {filename}")
        entries[filename] = digest
    if set(entries) != EXPECTED_HASH_FILES:
        errors.append("SHA manifest must list exactly the four package source files")
        return errors
    for filename, expected_digest in entries.items():
        file_path = ROOT / filename
        if not file_path.is_file():
            errors.append(f"SHA file is missing: {filename}")
            continue
        actual_digest = hashlib.sha256(file_path.read_bytes()).hexdigest()
        if actual_digest != expected_digest:
            errors.append(f"SHA mismatch: {filename}")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=ROOT / "fixtures.json")
    parser.add_argument("--sha", type=Path, default=ROOT / "SHA256SUMS.txt")
    parser.add_argument("--skip-sha", action="store_true")
    args = parser.parse_args()
    try:
        payload = json.loads(args.data.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"INVALID: {exc}")
        return 1
    errors = validate_payload(payload)
    if not args.skip_sha:
        errors.extend(validate_sha_manifest(args.sha))
    if errors:
        for error in errors:
            print(f"INVALID: {error}")
        return 1
    print(f"VALID: {payload['fixture_id']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
