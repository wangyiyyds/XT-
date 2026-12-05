import json

from app.schemas import ScriptPlan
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
