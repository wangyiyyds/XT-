import hashlib
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


QA_DIR = Path(__file__).resolve().parent
GATE_PATH = QA_DIR / "gate.py"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def load_gate():
    if not GATE_PATH.is_file():
        raise AssertionError(f"independent gate is missing: {GATE_PATH.name}")
    spec = importlib.util.spec_from_file_location("tkt_ai_104_gate", GATE_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class InputShaGateTests(unittest.TestCase):
    def make_root(self):
        temp = tempfile.TemporaryDirectory()
        project = Path(temp.name) / "ai-content-marketing-platform"
        candidate = project / "local-test" / "TKT-AI-104"
        candidate.mkdir(parents=True)
        self.addCleanup(temp.cleanup)
        return project, candidate

    @staticmethod
    def contract(*inputs):
        return {
            "schema_version": 1,
            "forbidden_project_paths": ["backend/.local/test.db"],
            "inputs": list(inputs),
        }

    @staticmethod
    def input_spec(name="backend", ticket_id="TKT-AI-104-BE"):
        return {
            "name": name,
            "ticket_id": ticket_id,
            "producer_dir": name,
            "manifest": f"{name}/manifest.json",
            "allowed_source_prefixes": ["backend/"],
            "min_artifacts": 1,
            "min_sources": 1,
        }

    @staticmethod
    def write_manifest(candidate: Path, spec: dict, artifacts=None, sources=None):
        manifest = candidate / spec["manifest"]
        manifest.parent.mkdir(parents=True, exist_ok=True)
        manifest.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "ticket_id": spec["ticket_id"],
                    "status": "Review",
                    "artifacts": artifacts or [],
                    "sources": sources or [],
                }
            ),
            encoding="utf-8",
        )

    def test_missing_manifests_block_without_checking_files(self):
        gate = load_gate()
        _, candidate = self.make_root()
        specs = [
            self.input_spec("backend", "TKT-AI-104-BE"),
            self.input_spec("fixtures", "TKT-AI-104-FIXTURE"),
        ]

        result = gate.evaluate(candidate, self.contract(*specs))

        self.assertEqual("BLOCKED_BY_GATE", result["status"])
        self.assertEqual(
            ["backend/manifest.json", "fixtures/manifest.json"], result["missing"]
        )
        self.assertEqual(0, result["checked_files"])
        self.assertEqual([], result["violations"])

    def test_matching_artifact_and_frozen_source_make_input_ready(self):
        gate = load_gate()
        project, candidate = self.make_root()
        spec = self.input_spec()
        artifact = candidate / "backend" / "runbook.md"
        artifact.parent.mkdir(parents=True)
        artifact.write_text("local only", encoding="utf-8")
        source = project / "backend" / "app" / "main.py"
        source.parent.mkdir(parents=True)
        source.write_text("frozen", encoding="utf-8")
        self.write_manifest(
            candidate,
            spec,
            artifacts=[{"path": "runbook.md", "sha256": sha256(artifact)}],
            sources=[{"path": "backend/app/main.py", "sha256": sha256(source)}],
        )

        result = gate.evaluate(candidate, self.contract(spec))

        self.assertEqual("INPUTS_READY", result["status"])
        self.assertEqual([], result["missing"])
        self.assertEqual([], result["violations"])
        self.assertEqual(2, result["checked_files"])

    def test_empty_delivered_manifest_revises_instead_of_becoming_ready(self):
        gate = load_gate()
        _, candidate = self.make_root()
        spec = self.input_spec()
        self.write_manifest(candidate, spec)

        result = gate.evaluate(candidate, self.contract(spec))

        self.assertEqual("REVISE", result["status"])
        self.assertIn("backend: artifacts requires at least 1 entry", result["violations"])
        self.assertIn("backend: sources requires at least 1 entry", result["violations"])

    def test_sha_mismatch_revises_delivered_input(self):
        gate = load_gate()
        _, candidate = self.make_root()
        spec = self.input_spec()
        artifact = candidate / "backend" / "runbook.md"
        artifact.parent.mkdir(parents=True)
        artifact.write_text("changed", encoding="utf-8")
        self.write_manifest(
            candidate,
            spec,
            artifacts=[{"path": "runbook.md", "sha256": "0" * 64}],
        )

        result = gate.evaluate(candidate, self.contract(spec))

        self.assertEqual("REVISE", result["status"])
        self.assertIn("backend: artifact SHA mismatch: runbook.md", result["violations"])

    def test_candidate_path_escape_revises_without_reading_target(self):
        gate = load_gate()
        _, candidate = self.make_root()
        spec = self.input_spec()
        self.write_manifest(
            candidate,
            spec,
            artifacts=[{"path": "../frontend/secret.txt", "sha256": "0" * 64}],
        )

        result = gate.evaluate(candidate, self.contract(spec))

        self.assertEqual("REVISE", result["status"])
        self.assertIn(
            "backend: artifact path escapes producer directory: ../frontend/secret.txt",
            result["violations"],
        )
        self.assertEqual(0, result["checked_files"])

    def test_default_database_source_is_rejected_without_reading_it(self):
        gate = load_gate()
        _, candidate = self.make_root()
        spec = self.input_spec()
        self.write_manifest(
            candidate,
            spec,
            sources=[
                {"path": "backend/.local/test.db", "sha256": "0" * 64},
            ],
        )

        result = gate.evaluate(candidate, self.contract(spec))

        self.assertEqual("REVISE", result["status"])
        self.assertIn(
            "backend: forbidden source path: backend/.local/test.db",
            result["violations"],
        )
        self.assertEqual(0, result["checked_files"])


if __name__ == "__main__":
    unittest.main()
