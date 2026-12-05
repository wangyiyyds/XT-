from datetime import date, timedelta

import pytest

from app.services import matrix_generation
from app.services.matrix_generation import build_structured_content_package
from app.services.matrix_rotation import ROTATION_FIELDS, make_topic_fingerprint


TODAY = date(2026, 8, 3)


def _rotation_candidate(**overrides):
    candidate = {
        "generation_id": "gen-1",
        "agent_id": 7,
        "task_id": 12,
        "matrix_identity_version_id": 5,
        "topic": "AI 内容营销入门",
        "angle_key": "beginner-guide",
        "hook_key": "three-mistakes",
        "cta_key": "save-and-follow",
        "column_key": "daily-tips",
        "case_archetype": "new-operator",
        "title_structure": "number-question",
    }
    candidate.update(overrides)
    return candidate


def _rotation_history(candidate=None, **overrides):
    candidate = candidate or _rotation_candidate()
    record = {
        "agent_id": 7,
        "task_date": TODAY - timedelta(days=1),
        "topic_fingerprint": make_topic_fingerprint(candidate["topic"]),
        **{field: candidate[field] for field in ROTATION_FIELDS},
    }
    record.update(overrides)
    return record


def _used_fragment():
    return {
        "generation_id": "gen-1",
        "knowledge_base_id": 7,
        "knowledge_base_revision": 12,
        "document_id": "doc-1",
        "chunk_id": "chunk-1",
        "source_label": "课程说明",
        "excerpt": "课程包含基础知识和实践演练。",
        "matched_fragment_count": 2,
        "used_fragment_count": 1,
    }


def _build_rotated(**overrides):
    arguments = {
        "authenticated_agent_id": 7,
        "task_id": 12,
        "matrix_identity_version_id": 5,
        "task_date": TODAY,
        "content_generation_id": "gen-1",
        "rotation_candidates": [_rotation_candidate()],
        "recent_rotation_records": [],
        "title": "AI 学习从哪里开始",
        "body_sections": ["先明确学习目标。"],
        "retrieval_fragments": [_used_fragment()],
    }
    arguments.update(overrides)
    return matrix_generation.build_rotated_structured_content_package(**arguments)


def test_first_generation_returns_frozen_persistable_rotation_facts():
    result = _build_rotated()

    assert result.rotation is result.rotation_attempts[0]
    assert result.rotation.generation_id == "gen-1"
    assert result.rotation.candidate_ordinal == 1
    assert result.rotation.topic_fingerprint == make_topic_fingerprint("AI 内容营销入门")
    assert result.rotation.requires_manual_review is False
    assert result.rotation.reason_codes == ()
    assert result.rotation.persistence_facts == {
        "task_id": 12,
        "agent_id": 7,
        "matrix_identity_version_id": 5,
        "task_date": TODAY,
        "topic_fingerprint": make_topic_fingerprint("AI 内容营销入门"),
        "angle_key": "beginner-guide",
        "hook_key": "three-mistakes",
        "cta_key": "save-and-follow",
        "column_key": "daily-tips",
        "case_archetype": "new-operator",
        "title_structure": "number-question",
        "similarity_score_minor": 0,
        "requires_manual_review": False,
    }
    assert result.actual_citations == (_used_fragment(),)


def test_historical_duplicate_is_rejected_and_replaced_by_next_generated_candidate():
    duplicate = _rotation_candidate()
    replacement = _rotation_candidate(
        generation_id="gen-2",
        topic="AI 内容合规检查",
        angle_key="compliance-check",
        hook_key="risk-first",
        cta_key="review-before-use",
        column_key="compliance-tips",
        case_archetype="content-reviewer",
        title_structure="checklist",
    )

    result = _build_rotated(
        content_generation_id="gen-2",
        rotation_candidates=[duplicate, replacement],
        recent_rotation_records=[_rotation_history(duplicate)],
        retrieval_fragments=[],
    )

    assert result.rotation.generation_id == "gen-2"
    assert [attempt.requires_manual_review for attempt in result.rotation_attempts] == [True, False]
    assert "RECENT_HIGH_SIMILARITY" in result.rotation_attempts[0].reason_codes


def test_all_duplicate_candidates_fail_closed_without_a_package():
    duplicate = _rotation_candidate()

    with pytest.raises(matrix_generation.GenerationRotationViolation) as error:
        _build_rotated(
            rotation_candidates=[duplicate],
            recent_rotation_records=[_rotation_history(duplicate)],
        )

    assert error.value.code == "GENERATION_ROTATION_NO_AVAILABLE_CANDIDATE"


@pytest.mark.parametrize(
    ("candidate_update", "history_update"),
    [({"agent_id": 8}, {}), ({}, {"agent_id": 8})],
)
def test_rotation_candidate_and_history_are_isolated_by_authenticated_agent(
    candidate_update, history_update
):
    with pytest.raises(matrix_generation.GenerationRotationViolation) as error:
        _build_rotated(
            rotation_candidates=[_rotation_candidate(**candidate_update)],
            recent_rotation_records=[_rotation_history(**history_update)],
        )

    assert error.value.code == "GENERATION_ROTATION_OWNERSHIP_INVALID"


@pytest.mark.parametrize(
    ("overrides", "expected_code"),
    [
        (
            {"rotation_candidates": [_rotation_candidate(title="伪造客户端标题")]},
            "GENERATION_ROTATION_FACTS_INVALID",
        ),
        (
            {"content_generation_id": "gen-other"},
            "GENERATION_ROTATION_CONTENT_MISMATCH",
        ),
        (
            {
                "content_generation_id": "gen-2",
                "rotation_candidates": [_rotation_candidate(generation_id="gen-2")],
            },
            "GENERATION_ROTATION_CITATION_MISMATCH",
        ),
    ],
)
def test_forged_candidate_or_unlinked_content_and_citations_fail_closed(overrides, expected_code):
    with pytest.raises(matrix_generation.GenerationRotationViolation) as error:
        _build_rotated(**overrides)

    assert error.value.code == expected_code


def test_builds_platform_neutral_package_with_only_actual_citations():
    result = build_structured_content_package(
        title="  AI 学习从哪里开始  ",
        body_sections=["  先明确学习目标。  ", "", "再安排实践演练。"],
        claims=[{"claim_key": "intro-1", "claim_text": "介绍课程学习流程"}],
        retrieval_fragments=[
            _used_fragment(),
            {**_used_fragment(), "chunk_id": "chunk-2", "used_fragment_count": 0},
        ],
        knowledge_selection={"knowledge_base_id": 7, "revision": 12},
    )

    assert result.title == "AI 学习从哪里开始"
    assert result.body_sections == ("先明确学习目标。", "再安排实践演练。")
    assert result.status == "ready_for_review"
    assert result.actual_citations == (
        {
            "generation_id": "gen-1",
            "knowledge_base_id": 7,
            "knowledge_base_revision": 12,
            "document_id": "doc-1",
            "chunk_id": "chunk-1",
            "source_label": "课程说明",
            "excerpt": "课程包含基础知识和实践演练。",
            "matched_fragment_count": 2,
            "used_fragment_count": 1,
        },
    )
    assert result.platform_neutral_ir == {
        "title": "AI 学习从哪里开始",
        "body_sections": ["先明确学习目标。", "再安排实践演练。"],
    }
    assert set(result.platform_neutral_ir) == {"title", "body_sections"}


def test_unsupported_high_risk_claim_keeps_package_compliance_blocked():
    result = build_structured_content_package(
        title="就业信息说明",
        body_sections=["完成课程即可包就业。"],
        claims=[{"claim_key": "promise-1", "claim_text": "完成课程即可包就业"}],
    )

    assert result.status == "compliance_blocked"
    assert result.compliance.publishable is False
    assert [claim.claim_key for claim in result.compliance.blocked_claims] == ["promise-1"]
    assert result.actual_citations == ()


@pytest.mark.parametrize(
    ("title", "body_sections", "implicit_key"),
    [
        ("包就业说明", ["介绍课程安排。"], "implicit-title"),
        ("就业信息说明", ["完成课程即可包就业。"], "implicit-body-1"),
    ],
)
def test_title_or_body_cannot_bypass_compliance_when_claims_are_omitted(
    title, body_sections, implicit_key
):
    result = build_structured_content_package(
        title=title,
        body_sections=body_sections,
    )

    assert result.status == "compliance_blocked"
    assert [claim.claim_key for claim in result.compliance.blocked_claims] == [implicit_key]


def test_explicit_supported_claim_covers_matching_body_without_duplicate_block():
    result = build_structured_content_package(
        title="就业信息说明",
        body_sections=["完成课程即可包就业。"],
        claims=[{"claim_key": "promise-1", "claim_text": "完成课程即可包就业"}],
        claim_evidence=[
            {
                "claim_key": "promise-1",
                "verification_status": "verified",
                "source": "经授权就业政策",
                "excerpt": "对应承诺的可核验原文",
            }
        ],
    )

    assert result.status == "ready_for_review"
    assert result.compliance.blocked_claims == ()


@pytest.mark.parametrize(
    ("title", "body_sections", "implicit_key"),
    [
        ("月薪可达一万元，完成课程即可包就业", ["介绍课程安排。"], "implicit-title"),
        ("就业信息说明", ["月薪可达一万元，完成课程即可包就业。"], "implicit-body-1"),
    ],
)
def test_supported_claim_cannot_mask_an_unsupported_risk_type_in_the_same_text(
    title, body_sections, implicit_key
):
    result = build_structured_content_package(
        title=title,
        body_sections=body_sections,
        claims=[{"claim_key": "salary-1", "claim_text": "月薪可达一万元"}],
        claim_evidence=[
            {
                "claim_key": "salary-1",
                "verification_status": "verified",
                "source": "经授权薪资报告",
                "excerpt": "月薪可达一万元",
            }
        ],
    )

    assert result.status == "compliance_blocked"
    assert [claim.claim_key for claim in result.compliance.blocked_claims] == [implicit_key]
    assert [claim.claim_type.value for claim in result.compliance.blocked_claims] == [
        "employment_promise"
    ]


def test_vague_explicit_claim_does_not_cover_high_risk_body_text():
    result = build_structured_content_package(
        title="就业信息说明",
        body_sections=["完成课程即可包就业。"],
        claims=[{"claim_key": "intro-1", "claim_text": "课程"}],
    )

    assert result.status == "compliance_blocked"
    assert [claim.claim_key for claim in result.compliance.blocked_claims] == ["implicit-body-1"]


def test_unlinked_evidence_cannot_preapprove_an_implicit_claim_key():
    result = build_structured_content_package(
        title="就业信息说明",
        body_sections=["完成课程即可包就业。"],
        claim_evidence=[
            {
                "claim_key": "implicit-body-1",
                "verification_status": "verified",
                "source": "未关联声明的材料",
                "excerpt": "不得直接支持自动发现的声明",
            }
        ],
    )

    assert result.status == "compliance_blocked"
    assert [claim.claim_key for claim in result.compliance.blocked_claims] == ["implicit-body-1"]


def test_explicit_claim_key_collision_cannot_release_a_different_implicit_claim():
    result = build_structured_content_package(
        title="就业信息说明",
        body_sections=["完成课程即可包就业。"],
        claims=[{"claim_key": "implicit-body-1", "claim_text": "月薪可达一万元"}],
        claim_evidence=[
            {
                "claim_key": "implicit-body-1",
                "verification_status": "verified",
                "source": "经授权薪资报告",
                "excerpt": "对应薪资主张的可核验原文",
            }
        ],
    )

    assert result.status == "compliance_blocked"
    assert [claim.claim_key for claim in result.compliance.blocked_claims] == ["implicit-body-1-2"]


@pytest.mark.parametrize(
    ("title", "body_sections"),
    [
        ("", ["有效正文"]),
        ("x" * 201, ["有效正文"]),
        ("有效标题", ["", "  "]),
    ],
)
def test_rejects_content_that_cannot_form_the_frozen_intermediate_representation(
    title, body_sections
):
    with pytest.raises(ValueError):
        build_structured_content_package(title=title, body_sections=body_sections, claims=[])
