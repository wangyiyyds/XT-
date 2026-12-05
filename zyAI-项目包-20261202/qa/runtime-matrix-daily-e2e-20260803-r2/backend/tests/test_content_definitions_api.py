from tests.conftest import register_user


PLAYBOOK_RULES = {
    "contract_version": 1,
    "output_fields": ["title", "short_script"],
    "evidence_policy": {"unsupported_claim_action": "block"},
}

IDENTITY_PROFILE = {
    "positioning": "AI就业知识讲解",
    "persona": "重视事实核验的职业规划老师",
    "tone": "克制、清楚",
    "audience": "希望了解AI岗位的转行人群",
    "columns": ["岗位拆解", "学习路径"],
    "ctas": ["查看资料清单"],
}


async def test_playbook_versions_preset_status_and_agent_isolation(client):
    first = await register_user(client, "13800000061", nickname="矩阵甲")
    first_headers = {"Authorization": f"Bearer {first['access_token']}"}
    second = await register_user(client, "13800000062", nickname="矩阵乙")
    second_headers = {"Authorization": f"Bearer {second['access_token']}"}

    for rules_json, expected_code in (
        (
            {"delivery": {"auto_publish": True}},
            "CONTENT_REAL_PUBLISH_FIELD_FORBIDDEN",
        ),
        (
            {"credentials": {"access_token": "must-not-be-stored"}},
            "CONTENT_REAL_PUBLISH_FIELD_FORBIDDEN",
        ),
        (
            {"steps": [{"context": {"agent_id": second["user"]["id"]}}]},
            "CONTENT_CLIENT_OWNERSHIP_FIELD_FORBIDDEN",
        ),
    ):
        rejected = await client.post(
            "/api/v1/content-marketing/playbooks",
            json={"name": f"嵌套禁传-{expected_code}", "rules_json": rules_json},
            headers=first_headers,
        )
        assert rejected.status_code == 422
        assert rejected.json()["detail"]["code"] == expected_code

    forged_owner = await client.post(
        "/api/v1/content-marketing/playbooks",
        json={
            "agent_id": second["user"]["id"],
            "name": "伪造归属",
            "rules_json": PLAYBOOK_RULES,
        },
        headers=first_headers,
    )
    assert forged_owner.status_code == 422

    created = await client.post(
        "/api/v1/content-marketing/playbooks",
        json={
            "name": "通用职教矩阵",
            "description": "自定义规则",
            "industry_key": "education",
            "rules_json": PLAYBOOK_RULES,
        },
        headers=first_headers,
    )
    assert created.status_code == 201, created.text
    playbook = created.json()
    playbook_id = playbook["id"]
    first_version_id = playbook["latest_version"]["id"]
    assert playbook["status"] == "draft"
    assert playbook["latest_version"]["version"] == 1

    blocked_version = await client.post(
        f"/api/v1/content-marketing/playbooks/{playbook_id}/versions",
        json={
            "rules_json": {"delivery": {"auto_publish": True}},
            "change_summary": "不得写入",
        },
        headers=first_headers,
    )
    assert blocked_version.status_code == 422
    assert blocked_version.json()["detail"]["code"] == "CONTENT_REAL_PUBLISH_FIELD_FORBIDDEN"

    second_version = await client.post(
        f"/api/v1/content-marketing/playbooks/{playbook_id}/versions",
        json={
            "rules_json": {
                **PLAYBOOK_RULES,
                "output_fields": ["cover_copy", "title", "short_script"],
            },
            "change_summary": "增加封面文案",
        },
        headers=first_headers,
    )
    assert second_version.status_code == 201, second_version.text
    assert second_version.json()["version"] == 2

    versions = await client.get(
        f"/api/v1/content-marketing/playbooks/{playbook_id}/versions",
        headers=first_headers,
    )
    assert versions.status_code == 200
    assert [item["version"] for item in versions.json()] == [2, 1]
    assert versions.json()[1]["rules_json"] == PLAYBOOK_RULES

    other_agent_version = await client.get(
        f"/api/v1/content-marketing/playbooks/{playbook_id}/versions/{first_version_id}",
        headers=second_headers,
    )
    assert other_agent_version.status_code == 404

    overwrite_history = await client.patch(
        f"/api/v1/content-marketing/playbooks/{playbook_id}/versions/{first_version_id}",
        json={"change_summary": "覆盖历史"},
        headers=first_headers,
    )
    assert overwrite_history.status_code == 405

    activated = await client.patch(
        f"/api/v1/content-marketing/playbooks/{playbook_id}/status",
        json={"status": "active"},
        headers=first_headers,
    )
    assert activated.status_code == 200
    assert activated.json()["status"] == "active"

    disabled = await client.patch(
        f"/api/v1/content-marketing/playbooks/{playbook_id}/status",
        json={"status": "inactive"},
        headers=first_headers,
    )
    assert disabled.status_code == 200
    assert disabled.json()["status"] == "inactive"
    reactivated = await client.patch(
        f"/api/v1/content-marketing/playbooks/{playbook_id}/status",
        json={"status": "active"},
        headers=first_headers,
    )
    assert reactivated.status_code == 200

    archived = await client.patch(
        f"/api/v1/content-marketing/playbooks/{playbook_id}/status",
        json={"status": "archived"},
        headers=first_headers,
    )
    assert archived.status_code == 200
    reactivate = await client.patch(
        f"/api/v1/content-marketing/playbooks/{playbook_id}/status",
        json={"status": "active"},
        headers=first_headers,
    )
    assert reactivate.status_code == 409
    assert reactivate.json()["detail"]["code"] == "CONTENT_DEFINITION_INVALID_TRANSITION"

    preset = await client.post(
        "/api/v1/content-marketing/playbooks/presets/xianting-education",
        json={"name": "先霆教育预设副本"},
        headers=first_headers,
    )
    assert preset.status_code == 201, preset.text
    preset_payload = preset.json()
    assert preset_payload["status"] == "draft"
    assert preset_payload["preset_key"] == "xianting_education"
    preset_rules = preset_payload["latest_version"]["rules_json"]
    assert preset_rules["evidence_policy"]["unsupported_claim_action"] == "block"
    assert "facts" not in preset_rules
    assert "salary_amount" not in preset_rules
    assert "employment_rate" not in preset_rules
    assert "success_cases" not in preset_rules

    for method, path, body in (
        ("GET", f"/api/v1/content-marketing/playbooks/{playbook_id}", None),
        (
            "GET",
            f"/api/v1/content-marketing/playbooks/{playbook_id}/versions",
            None,
        ),
        (
            "POST",
            f"/api/v1/content-marketing/playbooks/{playbook_id}/versions",
            {"rules_json": PLAYBOOK_RULES, "change_summary": "越权版本"},
        ),
        (
            "PATCH",
            f"/api/v1/content-marketing/playbooks/{playbook_id}/status",
            {"status": "inactive"},
        ),
    ):
        forbidden = await client.request(method, path, json=body, headers=second_headers)
        assert forbidden.status_code == 404, forbidden.text

    second_list = await client.get("/api/v1/content-marketing/playbooks", headers=second_headers)
    assert second_list.status_code == 200
    assert second_list.json() == {"items": [], "total": 0}

    first_list = await client.get("/api/v1/content-marketing/playbooks", headers=first_headers)
    assert first_list.status_code == 200
    assert first_list.json()["total"] == 2


async def test_matrix_identity_versions_validate_social_account_owner(client):
    first = await register_user(client, "13800000063", nickname="身份甲")
    first_headers = {"Authorization": f"Bearer {first['access_token']}"}
    second = await register_user(client, "13800000064", nickname="身份乙")
    second_headers = {"Authorization": f"Bearer {second['access_token']}"}

    first_account = await client.post(
        "/api/v1/social-accounts/manual",
        json={
            "platform": "wechat",
            "platform_uid": "matrix-owner-a",
            "platform_nickname": "甲的视频号",
        },
        headers=first_headers,
    )
    assert first_account.status_code == 200, first_account.text
    first_account_id = first_account.json()["id"]
    second_account = await client.post(
        "/api/v1/social-accounts/manual",
        json={
            "platform": "wechat",
            "platform_uid": "matrix-owner-b",
            "platform_nickname": "乙的视频号",
        },
        headers=second_headers,
    )
    assert second_account.status_code == 200, second_account.text
    second_account_id = second_account.json()["id"]

    other_owner_account = await client.post(
        "/api/v1/content-marketing/identities",
        json={
            "name": "借用乙账号",
            "platform": "wechat",
            "social_account_id": second_account_id,
            "profile": IDENTITY_PROFILE,
        },
        headers=first_headers,
    )
    assert other_owner_account.status_code == 404

    mismatch = await client.post(
        "/api/v1/content-marketing/identities",
        json={
            "name": "平台不匹配",
            "platform": "douyin",
            "social_account_id": first_account_id,
            "profile": IDENTITY_PROFILE,
        },
        headers=first_headers,
    )
    assert mismatch.status_code == 422

    created = await client.post(
        "/api/v1/content-marketing/identities",
        json={
            "name": "AI岗位讲解主号",
            "platform": "wechat",
            "social_account_id": first_account_id,
            "profile": IDENTITY_PROFILE,
        },
        headers=first_headers,
    )
    assert created.status_code == 201, created.text
    identity = created.json()
    identity_id = identity["id"]
    first_version_id = identity["latest_version"]["id"]
    snapshot = identity["latest_version"]["account_snapshot_json"]
    assert snapshot["social_account_id"] == first_account_id
    assert snapshot["platform_nickname"] == "甲的视频号"
    assert "access_token" not in snapshot
    assert "refresh_token" not in snapshot

    new_version = await client.post(
        f"/api/v1/content-marketing/identities/{identity_id}/versions",
        json={
            "platform": "wechat",
            "social_account_id": first_account_id,
            "profile": {
                **IDENTITY_PROFILE,
                "tone": "更简洁但不承诺结果",
            },
        },
        headers=first_headers,
    )
    assert new_version.status_code == 201, new_version.text
    assert new_version.json()["version"] == 2

    versions = await client.get(
        f"/api/v1/content-marketing/identities/{identity_id}/versions",
        headers=first_headers,
    )
    assert versions.status_code == 200
    assert [item["version"] for item in versions.json()] == [2, 1]
    assert versions.json()[1]["profile_json"] == IDENTITY_PROFILE

    activated = await client.patch(
        f"/api/v1/content-marketing/identities/{identity_id}/status",
        json={"status": "active"},
        headers=first_headers,
    )
    assert activated.status_code == 200
    disabled = await client.patch(
        f"/api/v1/content-marketing/identities/{identity_id}/status",
        json={"status": "inactive"},
        headers=first_headers,
    )
    assert disabled.status_code == 200
    assert disabled.json()["status"] == "inactive"

    other_agent_version = await client.get(
        f"/api/v1/content-marketing/identities/{identity_id}/versions/{first_version_id}",
        headers=second_headers,
    )
    assert other_agent_version.status_code == 404

    overwrite_history = await client.patch(
        f"/api/v1/content-marketing/identities/{identity_id}/versions/{first_version_id}",
        json={"profile": IDENTITY_PROFILE},
        headers=first_headers,
    )
    assert overwrite_history.status_code == 405

    for method, path, body in (
        ("GET", f"/api/v1/content-marketing/identities/{identity_id}", None),
        (
            "GET",
            f"/api/v1/content-marketing/identities/{identity_id}/versions",
            None,
        ),
        (
            "POST",
            f"/api/v1/content-marketing/identities/{identity_id}/versions",
            {
                "platform": "wechat",
                "social_account_id": second_account_id,
                "profile": IDENTITY_PROFILE,
            },
        ),
        (
            "PATCH",
            f"/api/v1/content-marketing/identities/{identity_id}/status",
            {"status": "active"},
        ),
    ):
        forbidden = await client.request(method, path, json=body, headers=second_headers)
        assert forbidden.status_code == 404, forbidden.text

    second_list = await client.get("/api/v1/content-marketing/identities", headers=second_headers)
    assert second_list.status_code == 200
    assert second_list.json() == {"items": [], "total": 0}


async def test_knowledge_revision_increments_with_document_transaction(client):
    auth = await register_user(client, "13800000065", nickname="知识版本代理")
    headers = {"Authorization": f"Bearer {auth['access_token']}"}
    created_base = await client.post(
        "/api/v1/knowledge-bases",
        json={"name": "版本知识库", "description": ""},
        headers=headers,
    )
    assert created_base.status_code == 201
    knowledge_base_id = created_base.json()["id"]
    assert created_base.json()["revision"] == 1

    created_document = await client.post(
        f"/api/v1/knowledge-bases/{knowledge_base_id}/documents",
        json={
            "title": "第一版",
            "content": "这是用于验证知识库版本递增的真实测试文本。",
            "source_type": "text",
            "source_label": "测试输入",
        },
        headers=headers,
    )
    assert created_document.status_code == 201
    document_id = created_document.json()["id"]
    after_create = await client.get(f"/api/v1/knowledge-bases/{knowledge_base_id}", headers=headers)
    assert after_create.json()["revision"] == 2

    updated_document = await client.patch(
        f"/api/v1/knowledge-bases/{knowledge_base_id}/documents/{document_id}",
        json={"title": "第二版"},
        headers=headers,
    )
    assert updated_document.status_code == 200
    after_update = await client.get(f"/api/v1/knowledge-bases/{knowledge_base_id}", headers=headers)
    assert after_update.json()["revision"] == 3

    deleted_document = await client.delete(
        f"/api/v1/knowledge-bases/{knowledge_base_id}/documents/{document_id}",
        headers=headers,
    )
    assert deleted_document.status_code == 200
    after_delete = await client.get(f"/api/v1/knowledge-bases/{knowledge_base_id}", headers=headers)
    assert after_delete.json()["revision"] == 4
