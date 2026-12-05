"""Independent read-only gate for the frozen BE-GEN R3 compliance service."""

import pytest

from app.services.matrix_generation import build_structured_content_package


def _used_fragment():
    return {
        "generation_id": "qa-gen-1",
        "knowledge_base_id": 17,
        "knowledge_base_revision": 4,
        "document_id": "qa-doc-1",
        "chunk_id": "qa-chunk-1",
        "source_label": "已核验材料",
        "excerpt": "月薪数据来自已核验报告。",
        "matched_fragment_count": 1,
        "used_fragment_count": 1,
    }


def test_salary_evidence_cannot_mask_unsupported_employment_promise():
    result = build_structured_content_package(
        title="就业说明",
        body_sections=["月薪可达一万元，完成课程即可包就业。"],
        claims=[{"claim_key": "salary-1", "claim_text": "月薪可达一万元"}],
        claim_evidence=[
            {
                "claim_key": "salary-1",
                "verification_status": "verified",
                "source": "已核验薪资报告",
                "excerpt": "月薪可达一万元",
            }
        ],
    )

    assert result.status == "compliance_blocked"
    assert [
        (item.claim_key, item.claim_type.value) for item in result.compliance.blocked_claims
    ] == [("implicit-body-1", "employment_promise")]


@pytest.mark.parametrize(
    ("copy", "expected_type"),
    [
        ("毕业后月薪可达两万元", "salary"),
        ("本期就业率达到98%", "employment_rate"),
        ("完成课程即可包就业", "employment_promise"),
        ("合作企业提供300个招聘岗位", "job_count"),
        ("已有大量成功案例", "success_case"),
        ("本周限时名额仅剩10个", "limited_availability"),
    ],
)
def test_omitted_claims_still_detect_every_frozen_high_risk_type(copy, expected_type):
    result = build_structured_content_package(title="课程说明", body_sections=[copy])

    assert result.status == "compliance_blocked"
    assert [item.claim_type.value for item in result.compliance.blocked_claims] == [expected_type]


def test_actual_citations_and_floating_evidence_filters_do_not_regress():
    used = _used_fragment()
    result = build_structured_content_package(
        title="就业说明",
        body_sections=["完成课程即可包就业。"],
        claim_evidence=[
            {
                "claim_key": "implicit-body-1",
                "verification_status": "verified",
                "source": "未关联材料",
                "excerpt": "不能支持自动发现的主张",
            }
        ],
        retrieval_fragments=[
            used,
            {**used, "chunk_id": "unused", "used_fragment_count": 0},
            {**used, "chunk_id": "incomplete", "source_label": ""},
        ],
        knowledge_selection={"knowledge_base_id": 17, "revision": 4},
    )

    assert result.status == "compliance_blocked"
    assert [item.claim_key for item in result.compliance.blocked_claims] == ["implicit-body-1"]
    assert result.actual_citations == (used,)
