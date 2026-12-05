"""Independent pure-service checks for the trusted BE-GEN rotation output."""

import sys
from datetime import date, timedelta
from pathlib import Path

import pytest


PROJECT = Path(__file__).parents[1]
sys.path.insert(0, str(PROJECT / "backend"))

from app.models import ContentRotationRecord  # noqa: E402
from app.services.matrix_generation import (  # noqa: E402
    GenerationRotationViolation,
    build_rotated_structured_content_package,
    build_structured_content_package,
)
from app.services.matrix_rotation import ROTATION_FIELDS, make_topic_fingerprint  # noqa: E402


TODAY = date(2026, 8, 3)


def candidate(**changes):
    value = {
        "generation_id": "gen-1",
        "agent_id": 7,
        "task_id": 12,
        "matrix_identity_version_id": 5,
        "topic": "trusted topic",
        "angle_key": "angle-a",
        "hook_key": "hook-a",
        "cta_key": "cta-a",
        "column_key": "column-a",
        "case_archetype": "case-a",
        "title_structure": "title-a",
    }
    value.update(changes)
    return value


def history(source=None, **changes):
    source = source or candidate()
    value = {
        "agent_id": 7,
        "task_date": TODAY - timedelta(days=1),
        "topic_fingerprint": make_topic_fingerprint(source["topic"]),
        **{field: source[field] for field in ROTATION_FIELDS},
    }
    value.update(changes)
    return value


def build(**changes):
    arguments = {
        "authenticated_agent_id": 7,
        "task_id": 12,
        "matrix_identity_version_id": 5,
        "task_date": TODAY,
        "content_generation_id": "gen-1",
        "rotation_candidates": [candidate()],
        "recent_rotation_records": [],
        "title": "client-looking angle_key=forged",
        "body_sections": ["client-looking hook_key=forged"],
    }
    arguments.update(changes)
    return build_rotated_structured_content_package(**arguments)


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        (
            {"rotation_candidates": [{**candidate(), "client_title": "forged"}]},
            "GENERATION_ROTATION_FACTS_INVALID",
        ),
        (
            {
                "rotation_candidates": [
                    {
                        key: value
                        for key, value in candidate().items()
                        if key != "hook_key"
                    }
                ]
            },
            "GENERATION_ROTATION_FACTS_INVALID",
        ),
        (
            {"recent_rotation_records": [{**history(), "body": "forged"}]},
            "GENERATION_ROTATION_FACTS_INVALID",
        ),
        (
            {
                "recent_rotation_records": [
                    {key: value for key, value in history().items() if key != "cta_key"}
                ]
            },
            "GENERATION_ROTATION_FACTS_INVALID",
        ),
        (
            {"rotation_candidates": [candidate(agent_id=8)]},
            "GENERATION_ROTATION_OWNERSHIP_INVALID",
        ),
        (
            {"recent_rotation_records": [history(agent_id=8)]},
            "GENERATION_ROTATION_OWNERSHIP_INVALID",
        ),
    ],
)
def test_strict_server_facts_and_agent_isolation(changes, code):
    with pytest.raises(GenerationRotationViolation) as rejected:
        build(**changes)
    assert rejected.value.code == code


def test_candidate_order_and_no_available_candidate():
    duplicate = candidate()
    replacement = candidate(
        generation_id="gen-2",
        topic="second trusted topic",
        angle_key="angle-b",
        hook_key="hook-b",
        cta_key="cta-b",
        column_key="column-b",
        case_archetype="case-b",
        title_structure="title-b",
    )
    selected = build(
        content_generation_id="gen-2",
        rotation_candidates=[duplicate, replacement],
        recent_rotation_records=[history(duplicate)],
    )
    assert [fact.generation_id for fact in selected.rotation_attempts] == [
        "gen-1",
        "gen-2",
    ]
    assert selected.rotation is selected.rotation_attempts[1]

    with pytest.raises(GenerationRotationViolation) as rejected:
        build(
            rotation_candidates=[duplicate],
            recent_rotation_records=[history(duplicate)],
        )
    assert rejected.value.code == "GENERATION_ROTATION_NO_AVAILABLE_CANDIDATE"


def test_body_is_not_rotation_fact_old_entry_is_untrusted_and_model_fields_match():
    result = build()
    assert result.rotation is not None
    assert result.rotation.angle_key == "angle-a"
    assert "title" not in result.rotation.persistence_facts
    assert "body_sections" not in result.rotation.persistence_facts

    old_result = build_structured_content_package(title="old", body_sections=["old"])
    assert old_result.rotation is None
    assert old_result.rotation_attempts == ()

    model_facts = set(ContentRotationRecord.__table__.columns.keys()) - {
        "id",
        "package_id",
        "created_at",
    }
    assert set(result.rotation.persistence_facts) == model_facts


def test_actual_citation_must_bind_to_selected_generation():
    fragment = {
        "generation_id": "other-generation",
        "knowledge_base_id": 7,
        "knowledge_base_revision": 12,
        "document_id": "doc-1",
        "chunk_id": "chunk-1",
        "source_label": "source",
        "excerpt": "actual",
        "matched_fragment_count": 1,
        "used_fragment_count": 1,
    }
    with pytest.raises(GenerationRotationViolation) as rejected:
        build(retrieval_fragments=[fragment])
    assert rejected.value.code == "GENERATION_ROTATION_CITATION_MISMATCH"
