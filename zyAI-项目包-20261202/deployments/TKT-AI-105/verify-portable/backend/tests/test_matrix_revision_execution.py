from dataclasses import asdict

import pytest

from app.config import settings
from app.services.matrix_revisions import create_revision_intent


PARENT = {
    "id": 31,
    "agent_id": 7,
    "task_id": 11,
    "matrix_identity_version_id": 13,
    "playbook_version_id": 17,
    "parent_package_id": None,
    "version": 1,
    "generation_type": "original",
    "status": "confirmed",
}

CITATION = {
    "generation_id": "parent-generation",
    "knowledge_base_id": 19,
    "knowledge_base_revision": 3,
    "document_id": 23,
    "chunk_id": 29,
    "source_label": "Owned source",
    "excerpt": "A fact used by the confirmed parent.",
    "matched_fragment_count": 2,
    "used_fragment_count": 1,
}


def test_mock_revision_candidate_is_deterministic_and_reuses_server_facts():
    from app.services.matrix_revision_execution import build_mock_revision_result_candidate

    intent = create_revision_intent(
        parent_package=PARENT,
        rewrite_type="refresh",
        request={"instruction": "Refresh without changing facts."},
    )
    arguments = {
        "agent_id": 7,
        "parent_package": PARENT,
        "intent": intent,
        "expected_parent_version": 1,
        "idempotency_key": "stable-revision-key",
        "title": "Confirmed title",
        "body_sections": ["Confirmed body."],
        "citations": [CITATION],
    }

    first = build_mock_revision_result_candidate(**arguments)
    replay = build_mock_revision_result_candidate(**arguments)

    assert asdict(first) == asdict(replay)
    assert first.title == "Confirmed title"
    assert first.body_sections == ("Confirmed body.",)
    assert first.generation_id.startswith("mock-revision-")
    assert len(first.actual_citations) == 1
    assert first.actual_citations[0] == {
        **CITATION,
        "generation_id": first.generation_id,
    }


async def test_nonmock_revision_execution_fails_before_database_access(monkeypatch):
    from app.services.matrix_revision_execution import (
        RevisionExecutionViolation,
        execute_owned_daily_content_revision,
    )

    class ForbiddenDatabase:
        def __getattribute__(self, name):
            raise AssertionError(f"Database access is forbidden for a live provider: {name}")

    monkeypatch.setattr(settings, "llm_provider", "qwen")
    with pytest.raises(RevisionExecutionViolation) as error:
        await execute_owned_daily_content_revision(
            ForbiddenDatabase(),
            agent_id=7,
            task_id=11,
            package_id=31,
            revision_type="refresh",
            instruction="Refresh without changing facts.",
            expected_parent_version=1,
            idempotency_key="live-provider-rejected",
        )

    assert error.value.code == "REVISION_EXECUTION_PROVIDER_UNAVAILABLE"
    assert error.value.http_status == 409
