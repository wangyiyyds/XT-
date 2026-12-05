import json

from sqlalchemy import delete

from app.config import settings
from app.database import SessionLocal
from app.models import SystemParameter
from app.services.llm import QwenLLMProvider
from app.services.system_parameters import (
    DEFAULT_PERFORMANCE_FORMULA,
    DEFAULT_SYS_PROMPT,
    PERFORMANCE_FORMULA_PARAMETER_KEY,
    get_performance_formula,
    get_system_prompt,
)
from tests.conftest import register_user


CONFIG_PASSWORD = "TestSensitiveConfig123!"


def _text_pdf(text: str) -> bytes:
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>"
        ),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
    ]
    payload = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for index, body in enumerate(objects, start=1):
        offsets.append(len(payload))
        payload.extend(f"{index} 0 obj\n".encode())
        payload.extend(body)
        payload.extend(b"\nendobj\n")
    xref_offset = len(payload)
    payload.extend(f"xref\n0 {len(objects) + 1}\n".encode())
    payload.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        payload.extend(f"{offset:010d} 00000 n \n".encode())
    payload.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref_offset}\n%%EOF\n".encode()
    )
    return bytes(payload)


async def test_admin_can_manage_sys_prompt_and_generation_uses_it(client):
    admin_phone = "13800000911"
    original_admin_phones = settings.admin_phones
    settings.admin_phones = admin_phone
    try:
        admin = await register_user(client, admin_phone, nickname="参数管理员")
        admin_headers = {"Authorization": f"Bearer {admin['access_token']}"}
        ordinary = await register_user(client, "13800000912", nickname="普通代理")
        ordinary_headers = {"Authorization": f"Bearer {ordinary['access_token']}"}

        denied = await client.get("/api/v1/system/parameters", headers=ordinary_headers)
        assert denied.status_code == 403

        current = await client.get("/api/v1/system/parameters", headers=admin_headers)
        assert current.status_code == 200, current.text
        parameter = next(item for item in current.json()["items"] if item["key"] == "sys_prompt")
        assert parameter["value"] == DEFAULT_SYS_PROMPT

        async with SessionLocal() as db:
            db.add(
                SystemParameter(
                    key=PERFORMANCE_FORMULA_PARAMETER_KEY,
                    value=json.dumps(
                        {
                            "weights": {
                                "view": 10,
                                "share": 30,
                                "like": 30,
                                "comment": 30,
                                "private_message": 0,
                            },
                            "thresholds": DEFAULT_PERFORMANCE_FORMULA["thresholds"],
                            "auto_import_enabled": True,
                        }
                    ),
                    description="旧版共享权重测试配置",
                )
            )
            await db.commit()

        public_formula = await client.get(
            "/api/v1/system/performance-formula",
            headers=ordinary_headers,
        )
        assert public_formula.status_code == 200, public_formula.text
        assert public_formula.json() == DEFAULT_PERFORMANCE_FORMULA

        formula_update = {
            "weights": {
                "view": 50,
                "share": 125,
                "like": 75,
                "comment": 100,
                "private_message": 200,
            },
            "thresholds": {
                "view": 10_000,
                "share": 100,
                "like": 100,
                "comment": 80,
                "private_message": 5,
            },
            "total_score_threshold": 50_000,
            "auto_import_enabled": True,
            "config_password": CONFIG_PASSWORD,
        }
        denied_formula_update = await client.put(
            "/api/v1/system/performance-formula",
            json=formula_update,
            headers=ordinary_headers,
        )
        assert denied_formula_update.status_code == 403
        invalid_formula_update = {
            **formula_update,
            "weights": {**formula_update["weights"], "view": 1_001},
        }
        invalid_formula = await client.put(
            "/api/v1/system/performance-formula",
            json=invalid_formula_update,
            headers=admin_headers,
        )
        assert invalid_formula.status_code == 422
        invalid_total_score = await client.put(
            "/api/v1/system/performance-formula",
            json={**formula_update, "total_score_threshold": -1},
            headers=admin_headers,
        )
        assert invalid_total_score.status_code == 422
        updated_formula = await client.put(
            "/api/v1/system/performance-formula",
            json=formula_update,
            headers=admin_headers,
        )
        assert updated_formula.status_code == 200, updated_formula.text
        assert updated_formula.json()["weights"]["private_message"] == 200
        assert updated_formula.json()["total_score_threshold"] == 50_000
        async with SessionLocal() as db:
            assert (await get_performance_formula(db))["weights"]["private_message"] == 200

        custom_prompt = "你是教育行业合规短视频编剧，先核验事实，再输出结构化方案。"
        wrong_password = await client.put(
            "/api/v1/system/parameters/sys_prompt",
            json={"value": custom_prompt, "config_password": "wrong-password"},
            headers=admin_headers,
        )
        assert wrong_password.status_code == 403
        async with SessionLocal() as db:
            assert await get_system_prompt(db) == DEFAULT_SYS_PROMPT

        updated = await client.put(
            "/api/v1/system/parameters/sys_prompt",
            json={"value": custom_prompt, "config_password": CONFIG_PASSWORD},
            headers=admin_headers,
        )
        assert updated.status_code == 200, updated.text
        assert updated.json()["value"] == custom_prompt

        async with SessionLocal() as db:
            assert await get_system_prompt(db) == custom_prompt

        provider = QwenLLMProvider(api_key="test-key", system_prompt=custom_prompt)
        captured: list[dict[str, str]] = []

        async def fake_completion(messages, *, response_format=None):
            del response_format
            captured.extend(messages)
            return json.dumps(
                {
                    "title": "合规方案",
                    "total_duration": 15,
                    "target_platform": "douyin",
                    "scenes": [
                        {
                            "index": 1,
                            "duration": 15,
                            "narration": "理性了解课程信息。",
                            "visual_description": "教师介绍课程边界。",
                            "text_overlay": "理性选择",
                        }
                    ],
                    "bgm_suggestion": "舒缓纯音乐",
                    "hashtags": ["#教育"],
                },
                ensure_ascii=False,
            )

        provider._completion = fake_completion  # type: ignore[method-assign]
        await provider.generate_plan("课程介绍", "生成15秒方案", [], compliance_context="禁止承诺保过")
        assert captured[0] == {"role": "system", "content": custom_prompt}
        assert "禁止承诺保过" in captured[-1]["content"]
        assert "合规自检" in captured[-1]["content"]
    finally:
        async with SessionLocal() as db:
            await db.execute(delete(SystemParameter))
            await db.commit()
        settings.admin_phones = original_admin_phones


async def test_compliance_pdf_is_parsed_and_applied_to_copy_generation(client):
    admin_phone = "13800000913"
    original_admin_phones = settings.admin_phones
    settings.admin_phones = admin_phone
    base_id = None
    admin_headers = None
    try:
        admin = await register_user(client, admin_phone, nickname="合规管理员")
        admin_headers = {"Authorization": f"Bearer {admin['access_token']}"}
        created = await client.post(
            "/api/v1/knowledge-bases",
            json={
                "name": "教育广告合规红线",
                "description": "教育培训广告禁用词",
                "scope": "global",
                "category": "compliance",
                "is_default": True,
            },
            headers=admin_headers,
        )
        assert created.status_code == 201, created.text
        base_id = created.json()["id"]

        invalid_pdf = await client.post(
            f"/api/v1/knowledge-bases/{base_id}/documents/upload",
            files={"file": ("broken.pdf", b"not a pdf", "application/pdf")},
            headers=admin_headers,
        )
        assert invalid_pdf.status_code == 422, invalid_pdf.text

        uploaded = await client.post(
            f"/api/v1/knowledge-bases/{base_id}/documents/upload",
            files={"file": ("education-compliance.pdf", _text_pdf("Never promise guaranteed pass"), "application/pdf")},
            headers=admin_headers,
        )
        assert uploaded.status_code == 201, uploaded.text
        assert uploaded.json()["source_type"] == "pdf_file"
        assert "guaranteed pass" in uploaded.json()["content"]

        agent = await register_user(client, "13800000914", nickname="文案代理")
        headers = {"Authorization": f"Bearer {agent['access_token']}"}
        topic = await client.post(
            "/api/v1/topics",
            json={"raw_input": "介绍暑期培训课程", "knowledge_base_ids": []},
            headers=headers,
        )
        assert topic.status_code == 201, topic.text
        assert topic.json()["knowledge_usage_json"]["selected_base_count"] == 0

        chat = await client.post(
            f"/api/v1/topics/{topic.json()['id']}/chat",
            json={"message": "生成一个60秒视频方案"},
            headers=headers,
        )
        assert chat.status_code == 200, chat.text
        events = [
            json.loads(line.removeprefix("data: "))
            for line in chat.text.splitlines()
            if line.startswith("data: ")
        ]
        meta = next(event for event in events if event["type"] == "meta")
        assert meta["compliance"] == {
            "applied": True,
            "knowledge_base_count": 1,
            "document_count": 1,
        }
        assert any(event["type"] == "script" for event in events)
    finally:
        if admin_headers is not None and base_id is not None:
            await client.delete(f"/api/v1/knowledge-bases/{base_id}", headers=admin_headers)
        settings.admin_phones = original_admin_phones
