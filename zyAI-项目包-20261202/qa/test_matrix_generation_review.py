from app.services.matrix_generation import build_structured_content_package


def test_high_risk_body_cannot_bypass_compliance_when_claims_are_omitted():
    package = build_structured_content_package(
        title="就业信息说明",
        body_sections=["完成课程即可包就业。"],
    )

    assert package.status == "compliance_blocked"


def test_supported_claim_cannot_mask_a_second_unsupported_risk_type():
    package = build_structured_content_package(
        title="就业信息说明",
        body_sections=["月薪可达一万元，完成课程即可包就业。"],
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

    assert package.status == "compliance_blocked"
    assert any(
        claim.claim_type.value == "employment_promise"
        for claim in package.compliance.blocked_claims
    )
