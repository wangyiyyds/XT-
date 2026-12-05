import json

from app.schemas import ScriptPlan
from app.api.routes import topics as topic_routes
from tests.conftest import register_user


async def test_topic_data_is_isolated_between_agents(client):
    first = await register_user(client, "13800000011", nickname="甲代理")
    first_headers = {"Authorization": f"Bearer {first['access_token']}"}
    created = await client.post(
        "/api/v1/topics",
        json={"raw_input": "为本地餐饮品牌策划夏季短视频", "source": "manual"},
        headers=first_headers,
    )
    assert created.status_code == 201, created.text
    topic_id = created.json()["id"]
    assert len(created.json()["candidates_json"]) == 3

    second = await register_user(client, "13800000012", nickname="乙代理")
    second_headers = {"Authorization": f"Bearer {second['access_token']}"}
    forbidden_read = await client.get(f"/api/v1/topics/{topic_id}", headers=second_headers)
    assert forbidden_read.status_code == 404

    second_list = await client.get("/api/v1/topics", headers=second_headers)
    assert second_list.status_code == 200
    assert second_list.json()["total"] == 0


async def test_chat_stream_creates_valid_script(client):
    auth = await register_user(client, "13800000013")
    headers = {"Authorization": f"Bearer {auth['access_token']}"}
    topic = await client.post(
        "/api/v1/topics",
        json={"raw_input": "解释人工智能如何帮助小微企业", "source": "manual"},
        headers=headers,
    )
    topic_id = topic.json()["id"]

    response = await client.post(
        f"/api/v1/topics/{topic_id}/chat",
        json={"message": "生成一个60秒的视频方案"},
        headers=headers,
    )
    assert response.status_code == 200
    events = [
        json.loads(line.removeprefix("data: "))
        for line in response.text.splitlines()
        if line.startswith("data: ")
    ]
    script_event = next(event for event in events if event["type"] == "script")
    plan = ScriptPlan.model_validate(script_event["content"])
    assert plan.total_duration == 60
    assert sum(scene.duration for scene in plan.scenes) == 60

    scripts = await client.get("/api/v1/scripts", headers=headers)
    assert scripts.status_code == 200
    assert scripts.json()["total"] == 1


async def test_explicit_script_generation_creates_copy_without_magic_keyword(client):
    auth = await register_user(client, "13800000014")
    headers = {"Authorization": f"Bearer {auth['access_token']}"}
    topic = await client.post(
        "/api/v1/topics",
        json={"raw_input": "介绍人工智能视觉设计职业", "source": "manual"},
        headers=headers,
    )

    response = await client.post(
        f"/api/v1/topics/{topic.json()['id']}/chat",
        json={
            "message": "请生成一篇约60秒的完整文案",
            "generation_type": "script",
        },
        headers=headers,
    )

    assert response.status_code == 200
    events = [
        json.loads(line.removeprefix("data: "))
        for line in response.text.splitlines()
        if line.startswith("data: ")
    ]
    assert any(event["type"] == "script" for event in events)
    scripts = await client.get("/api/v1/scripts", headers=headers)
    assert scripts.json()["total"] == 1

    conversations = await client.get(
        f"/api/v1/topics/{topic.json()['id']}/conversations",
        headers=headers,
    )
    assert conversations.json()[0]["messages_json"][-1]["generation_type"] == "script"
    current_script_id = conversations.json()[0]["current_script_id"]
    assert current_script_id is not None

    latest_script = await client.get(
        f"/api/v1/topics/{topic.json()['id']}/latest-script",
        headers=headers,
    )
    assert latest_script.status_code == 200
    assert latest_script.json()["id"] == current_script_id


async def test_explicit_chat_does_not_create_copy_when_message_mentions_plan(client):
    auth = await register_user(client, "13800000015")
    headers = {"Authorization": f"Bearer {auth['access_token']}"}
    topic = await client.post(
        "/api/v1/topics",
        json={"raw_input": "介绍人工智能视觉设计职业", "source": "manual"},
        headers=headers,
    )

    response = await client.post(
        f"/api/v1/topics/{topic.json()['id']}/chat",
        json={"message": "解释一下这个方案的作用", "generation_type": "chat"},
        headers=headers,
    )

    assert response.status_code == 200
    scripts = await client.get("/api/v1/scripts", headers=headers)
    assert scripts.json()["total"] == 0
    conversations = await client.get(
        f"/api/v1/topics/{topic.json()['id']}/conversations",
        headers=headers,
    )
    assert conversations.json()[0]["messages_json"][-1]["generation_type"] == "chat"


def test_script_plan_rejects_invalid_duration_sum():
    try:
        ScriptPlan.model_validate(
            {
                "title": "错误方案",
                "total_duration": 60,
                "target_platform": "douyin",
                "scenes": [
                    {
                        "index": 1,
                        "duration": 10,
                        "narration": "示例",
                        "visual_description": "示例",
                        "text_overlay": "示例",
                    }
                ],
                "bgm_suggestion": "无",
                "hashtags": [],
            }
        )
    except ValueError as exc:
        assert "误差不能超过 5 秒" in str(exc)
    else:
        raise AssertionError("无效的时长结构应被拒绝")


async def test_script_generation_hides_internal_validation_details(client, monkeypatch):
    auth = await register_user(client, "13800000016")
    headers = {"Authorization": f"Bearer {auth['access_token']}"}
    topic = await client.post(
        "/api/v1/topics",
        json={"raw_input": "测试错误提示", "source": "manual"},
        headers=headers,
    )

    class InvalidPlanProvider:
        mode = "live"

        async def generate_plan(self, *args, **kwargs):
            raise ValueError("1 validation error for ScriptPlan: internal detail")

    async def fake_generation_model(db):
        return "qwen", "qwen-max", "test-key"

    monkeypatch.setattr(topic_routes, "get_generation_model", fake_generation_model)
    monkeypatch.setattr(
        topic_routes,
        "get_llm_provider",
        lambda *args, **kwargs: InvalidPlanProvider(),
    )

    response = await client.post(
        f"/api/v1/topics/{topic.json()['id']}/chat",
        json={"message": "生成60秒文案", "generation_type": "script"},
        headers=headers,
    )
    events = [
        json.loads(line.removeprefix("data: "))
        for line in response.text.splitlines()
        if line.startswith("data: ")
    ]
    error_event = next(event for event in events if event["type"] == "error")

    assert error_event["code"] == "script_generation_failed"
    assert error_event["message"] == "本次文案结构生成失败，系统未保存，请重新生成。"
    assert "validation error" not in error_event["message"]
