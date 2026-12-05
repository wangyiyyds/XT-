import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath


QA_DIR = Path(__file__).resolve().parent
DEFAULT_CANDIDATE_ROOT = QA_DIR.parent
DEFAULT_CONTRACT = QA_DIR / "input-contract.json"


def _normal_relative(value):
    if not isinstance(value, str) or not value:
        return None
    path = PurePosixPath(value.replace("\\", "/"))
    if path.is_absolute() or ".." in path.parts or ":" in value:
        return None
    return path.as_posix()


def _sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _valid_sha(value):
    if not isinstance(value, str) or len(value) != 64:
        return False
    return all(character in "0123456789abcdefABCDEF" for character in value)


def evaluate(candidate_root, contract):
    candidate_root = Path(candidate_root).resolve()
    project_root = candidate_root.parent.parent.resolve()
    missing = []
    violations = []
    checked_files = 0
    seen = set()

    forbidden_paths = {
        value.replace("\\", "/")
        for value in contract.get("forbidden_project_paths", [])
        if isinstance(value, str)
    }
    forbidden_prefixes = tuple(
        value.replace("\\", "/")
        for value in contract.get("forbidden_project_prefixes", [])
        if isinstance(value, str)
    )

    for spec in contract.get("inputs", []):
        name = spec.get("name", "unknown")
        producer_rel = _normal_relative(spec.get("producer_dir"))
        manifest_rel = _normal_relative(spec.get("manifest"))
        if producer_rel is None or manifest_rel is None:
            violations.append(f"{name}: invalid input contract path")
            continue

        producer_root = (candidate_root / producer_rel).resolve()
        manifest = (candidate_root / manifest_rel).resolve()
        if not manifest.is_relative_to(candidate_root):
            violations.append(f"{name}: manifest path escapes candidate root")
            continue
        if not manifest.is_file():
            missing.append(manifest_rel)
            continue

        try:
            payload = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as error:
            violations.append(f"{name}: invalid manifest: {error.__class__.__name__}")
            continue

        if not isinstance(payload, dict) or payload.get("schema_version") != 1:
            violations.append(f"{name}: manifest schema_version must be 1")
            continue
        if payload.get("ticket_id") != spec.get("ticket_id"):
            violations.append(f"{name}: manifest ticket_id mismatch")
        if payload.get("status") != "Review":
            violations.append(f"{name}: manifest status must be Review")

        artifacts = payload.get("artifacts")
        if not isinstance(artifacts, list):
            violations.append(f"{name}: artifacts must be an array")
            artifacts = []
        minimum = spec.get("min_artifacts", 1)
        if len(artifacts) < minimum:
            violations.append(f"{name}: artifacts requires at least {minimum} entry")
        for entry in artifacts:
            rel = _normal_relative(entry.get("path") if isinstance(entry, dict) else None)
            if rel is None:
                shown = entry.get("path") if isinstance(entry, dict) else entry
                violations.append(f"{name}: artifact path escapes producer directory: {shown}")
                continue
            key = (name, "artifact", rel)
            if key in seen:
                violations.append(f"{name}: duplicate artifact path: {rel}")
                continue
            seen.add(key)
            expected = entry.get("sha256")
            if not _valid_sha(expected):
                violations.append(f"{name}: invalid artifact SHA256: {rel}")
                continue
            target = (producer_root / rel).resolve()
            if not target.is_relative_to(producer_root):
                violations.append(f"{name}: artifact path escapes producer directory: {rel}")
                continue
            if not target.is_file():
                violations.append(f"{name}: artifact missing: {rel}")
                continue
            actual = _sha256(target)
            checked_files += 1
            if actual != expected.upper():
                violations.append(f"{name}: artifact SHA mismatch: {rel}")

        allowed_prefixes = tuple(
            value.replace("\\", "/")
            for value in spec.get("allowed_source_prefixes", [])
            if isinstance(value, str)
        )
        sources = payload.get("sources")
        if not isinstance(sources, list):
            violations.append(f"{name}: sources must be an array")
            sources = []
        minimum = spec.get("min_sources", 1)
        if len(sources) < minimum:
            violations.append(f"{name}: sources requires at least {minimum} entry")
        for entry in sources:
            rel = _normal_relative(entry.get("path") if isinstance(entry, dict) else None)
            if rel is None:
                shown = entry.get("path") if isinstance(entry, dict) else entry
                violations.append(f"{name}: source path escapes project root: {shown}")
                continue
            if rel in forbidden_paths or rel.startswith(forbidden_prefixes):
                violations.append(f"{name}: forbidden source path: {rel}")
                continue
            if not allowed_prefixes or not rel.startswith(allowed_prefixes):
                violations.append(f"{name}: source path outside frozen boundary: {rel}")
                continue
            key = (name, "source", rel)
            if key in seen:
                violations.append(f"{name}: duplicate source path: {rel}")
                continue
            seen.add(key)
            expected = entry.get("sha256")
            if not _valid_sha(expected):
                violations.append(f"{name}: invalid source SHA256: {rel}")
                continue
            target = (project_root / rel).resolve()
            if not target.is_relative_to(project_root):
                violations.append(f"{name}: source path escapes project root: {rel}")
                continue
            if not target.is_file():
                violations.append(f"{name}: source missing: {rel}")
                continue
            actual = _sha256(target)
            checked_files += 1
            if actual != expected.upper():
                violations.append(f"{name}: source SHA mismatch: {rel}")

    status = "REVISE" if violations else "BLOCKED_BY_GATE" if missing else "INPUTS_READY"
    return {
        "ticket_id": "TKT-AI-104-QA",
        "status": status,
        "checked_files": checked_files,
        "missing": sorted(missing),
        "violations": sorted(violations),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="TKT-AI-104 local candidate SHA gate")
    parser.add_argument("--candidate-root", type=Path, default=DEFAULT_CANDIDATE_ROOT)
    parser.add_argument("--contract", type=Path, default=DEFAULT_CONTRACT)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    contract = json.loads(args.contract.read_text(encoding="utf-8"))
    result = evaluate(args.candidate_root, contract)
    rendered = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        output = args.output.resolve()
        if not output.is_relative_to(QA_DIR):
            raise SystemExit("output must stay inside the TKT-AI-104 QA directory")
        output.write_text(rendered, encoding="utf-8")
    print(rendered, end="")
    return {"INPUTS_READY": 0, "REVISE": 1, "BLOCKED_BY_GATE": 2}[result["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
