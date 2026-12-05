from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parent
FIXTURE_PATH = ROOT / "fixtures.json"
VALIDATOR_PATH = ROOT / "validate_fixture.py"


def load_payload():
    return json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))


def load_validator():
    assert VALIDATOR_PATH.is_file(), "validator entrypoint is missing"
    spec = importlib.util.spec_from_file_location("fixture_validator", VALIDATOR_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class FixtureValidationTests(unittest.TestCase):
    def test_complete_fixture_is_valid(self):
        self.assertEqual(load_validator().validate_payload(load_payload()), [])

    def test_missing_synthetic_marker_is_rejected(self):
        payload = load_payload()
        payload["agents"][0]["synthetic"] = False

        errors = load_validator().validate_payload(payload)

        self.assertTrue(any("synthetic" in error for error in errors), errors)

    def test_cross_agent_package_ownership_is_rejected(self):
        payload = load_payload()
        payload["packages"][0]["agent_id"] = 91002

        errors = load_validator().validate_payload(payload)

        self.assertTrue(any("ownership" in error for error in errors), errors)

    def test_citation_generation_mismatch_is_rejected(self):
        payload = load_payload()
        payload["packages"][1]["actual_citations"][0]["generation_id"] = "forged"

        errors = load_validator().validate_payload(payload)

        self.assertTrue(any("generation_id" in error for error in errors), errors)

    def test_refresh_compliance_bypass_is_rejected(self):
        payload = load_payload()
        refresh = next(
            package
            for package in payload["packages"]
            if package["rewrite_type"] == "refresh"
        )
        refresh["status"] = "ready_for_review"
        refresh["compliance_json"]["publishable"] = True

        errors = load_validator().validate_payload(payload)

        self.assertTrue(any("refresh" in error for error in errors), errors)

    def test_script_handoff_from_unconfirmed_package_is_rejected(self):
        payload = deepcopy(load_payload())
        package = next(
            package for package in payload["packages"] if package["id"] == 97004
        )
        package["status"] = "draft"

        errors = load_validator().validate_payload(payload)

        self.assertTrue(any("script handoff" in error for error in errors), errors)


if __name__ == "__main__":
    unittest.main()
