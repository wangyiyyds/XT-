import pytest

from app.services.content_marketing_contract import ACTUAL_CITATION_FIELDS
from app.services.matrix_compliance import (
    HighRiskClaimType,
    build_actual_citations,
    evaluate_compliance,
)


@pytest.mark.parametrize(
    ("claim_text", "expected_type"),
    [
        ("毕业后月薪可达两万元", HighRiskClaimType.SALARY),
        ("本期学员就业率达到98%", HighRiskClaimType.EMPLOYMENT_RATE),
        ("完成课程即可包就业", HighRiskClaimType.EMPLOYMENT_PROMISE),
        ("合作企业提供300个招聘岗位", HighRiskClaimType.JOB_COUNT),
        ("已有上千个成功案例", HighRiskClaimType.SUCCESS_CASE),
        ("本周仅剩10个限时名额", HighRiskClaimType.LIMITED_AVAILABILITY),
    ],
)
def test_unsupported_high_risk_claims_are_stably_blocked(claim_text, expected_type):
    result = evaluate_compliance(
        claims=[{"claim_key": "claim-1", "claim_text": claim_text}],
    )

    assert result.publishable is False
    assert result.status == "compliance_blocked"
    assert len(result.blocked_claims) == 1
    assert result.blocked_claims[0].claim_type == expected_type
    assert result.blocked_claims[0].reason_code == "EVIDENCE_REQUIRED"


def test_selected_knowledge_is_not_evidence_or_actual_citation():
    result = evaluate_compliance(
        claims=[
            {
                "claim_key": "salary-1",
                "claim_text": "结业后月薪可达两万元",
            }
        ],
        knowledge_selection={"knowledge_base_id": 7, "revision": 12},
    )

    assert result.publishable is False
    assert result.actual_citations == ()


def test_only_complete_matched_and_used_fragments_become_actual_citations():
    used = {
        "generation_id": "gen-1",
        "knowledge_base_id": 7,
        "knowledge_base_revision": 12,
        "document_id": "doc-1",
        "chunk_id": "chunk-1",
        "source_label": "就业报告",
        "excerpt": "经核验的原文片段",
        "matched_fragment_count": 2,
        "used_fragment_count": 1,
        "retrieval_score": 0.98,
        "selected_only": False,
    }
    matched_but_unused = {
        **used,
        "chunk_id": "chunk-2",
        "excerpt": "检索命中但生成未使用",
        "used_fragment_count": 0,
    }
    incomplete = {
        **used,
        "chunk_id": "chunk-3",
        "source_label": "",
    }

    citations = build_actual_citations([used, matched_but_unused, incomplete])

    assert citations == ({field: used[field] for field in ACTUAL_CITATION_FIELDS},)
    assert set(citations[0]) == set(ACTUAL_CITATION_FIELDS)
    assert "retrieval_score" not in citations[0]
    assert "selected_only" not in citations[0]


def test_verified_evidence_supports_only_the_linked_claim():
    result = evaluate_compliance(
        claims=[
            {"claim_key": "salary-1", "claim_text": "月薪可达两万元"},
            {"claim_key": "jobs-1", "claim_text": "现有300个招聘岗位"},
        ],
        claim_evidence=[
            {
                "claim_key": "salary-1",
                "verification_status": "verified",
                "source": "经授权薪资报告",
                "excerpt": "对应岗位的薪资区间原文",
            }
        ],
    )

    assert [claim.claim_key for claim in result.blocked_claims] == ["jobs-1"]


def test_unverified_or_source_free_evidence_does_not_release_claim():
    result = evaluate_compliance(
        claims=[{"claim_key": "case-1", "claim_text": "已有大量成功案例"}],
        claim_evidence=[
            {
                "claim_key": "case-1",
                "verification_status": "pending",
                "source": "待核验材料",
                "excerpt": "尚未确认",
            },
            {
                "claim_key": "case-1",
                "verification_status": "verified",
                "source": "",
                "excerpt": "没有来源",
            },
        ],
    )

    assert result.publishable is False
    assert result.blocked_claims[0].claim_key == "case-1"


@pytest.mark.parametrize("risk_level", ["high", "critical"])
def test_explicit_high_risk_level_is_blocked_without_a_known_claim_type(risk_level):
    result = evaluate_compliance(
        claims=[
            {
                "claim_key": "other-risk-1",
                "claim_text": "完成全部安排后即可获得预期结果",
                "risk_level": risk_level,
            }
        ],
    )

    assert result.publishable is False
    assert result.blocked_claims[0].claim_type == HighRiskClaimType.UNCLASSIFIED


def test_low_risk_copy_without_claims_can_enter_review():
    result = evaluate_compliance(
        claims=[{"claim_key": "intro-1", "claim_text": "今天介绍课程学习流程"}],
    )

    assert result.publishable is True
    assert result.status == "ready_for_review"
    assert result.blocked_claims == ()
