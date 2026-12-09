import json

from tests.conftest import register_user


async def test_agent_can_feed_knowledge_and_use_it_for_topics(client):
    auth = await register_user(client, "13800000031", nickname="知识代理")
    headers = {"Authorization": f"Bearer {auth['access_token']}"}

    knowledge_base = await client.post(
        "/api/v1/knowledge-bases",
        json={"name": "产品资料", "description": "真实产品卖点"},
        headers=headers,
    )
    assert knowledge_base.status_code == 201, knowledge_base.text
    knowledge_base_id = knowledge_base.json()["id"]

    document = await client.post(
        f"/api/v1/knowledge-bases/{knowledge_base_id}/documents",
        json={
            "title": "夏季新品资料",
            "content": (
                "青柠气泡饮采用零蔗糖配方，每瓶容量为 330 毫升。\n\n"
                "目标人群是关注清爽口感的城市上班族，品牌主张是不负担的轻松一刻。"
            ),
            "source_type": "text",
            "source_label": "代理手工录入",
        },
        headers=headers,
    )
    assert document.status_code == 201, document.text
    assert document.json()["status"] == "ready"
    assert document.json()["chunk_count"] >= 1

    created_topic = await client.post(
        "/api/v1/topics",
        json={
            "raw_input": "为青柠气泡饮策划一条面向上班族的新品短视频",
            "source": "manual",
            "knowledge_base_ids": [knowledge_base_id],
        },
        headers=headers,
    )
    assert created_topic.status_code == 201, created_topic.text
    payload = created_topic.json()
    assert payload["knowledge_base_ids_json"] == [knowledge_base_id]
    assert payload["knowledge_usage_json"]["selected_base_count"] == 1
    assert payload["knowledge_usage_json"]["matched_fragment_count"] >= 1
    assert payload["knowledge_usage_json"]["used_fragment_count"] >= 1
    assert payload["knowledge_usage_json"]["generation_id"]
    assert payload["knowledge_usage_json"]["fragments"][0]["document_title"] == "夏季新品资料"

    chat = await client.post(
        f"/api/v1/topics/{payload['id']}/chat",
        json={"message": "结合产品资料生成一个60秒的视频方案"},
        headers=headers,
    )
    assert chat.status_code == 200
    events = [
        json.loads(line.removeprefix("data: "))
        for line in chat.text.splitlines()
        if line.startswith("data: ")
    ]
    meta = next(event for event in events if event["type"] == "meta")
    assert meta["knowledge_usage"]["selected_base_count"] == 1
    assert meta["knowledge_usage"]["matched_fragment_count"] >= 1
    assert meta["knowledge_usage"]["used_fragment_count"] >= 1


async def test_knowledge_bases_are_isolated_between_agents(client):
    first = await register_user(client, "13800000032", nickname="甲知识代理")
    first_headers = {"Authorization": f"Bearer {first['access_token']}"}
    created = await client.post(
        "/api/v1/knowledge-bases",
        json={"name": "甲方私有资料", "description": ""},
        headers=first_headers,
    )
    assert created.status_code == 201, created.text
    knowledge_base_id = created.json()["id"]
    assert created.json()["availability_status"] == "empty"
    assert created.json()["is_selectable"] is False

    second = await register_user(client, "13800000033", nickname="乙知识代理")
    second_headers = {"Authorization": f"Bearer {second['access_token']}"}
    forbidden_read = await client.get(
        f"/api/v1/knowledge-bases/{knowledge_base_id}",
        headers=second_headers,
    )
    assert forbidden_read.status_code == 404

    second_list = await client.get("/api/v1/knowledge-bases", headers=second_headers)
    assert second_list.status_code == 200
    # 只要求看不到对方私有库；全局公共库（含素材库）本来就对所有人可见，
    # 不能断言 total==0（用例间共享测试库，历史/并行用例可能已有全局库）
    listed_ids = [item["id"] for item in second_list.json()["items"]]
    assert knowledge_base_id not in listed_ids

    forbidden_topic = await client.post(
        "/api/v1/topics",
        json={
            "raw_input": "尝试使用其他代理知识库",
            "source": "manual",
            "knowledge_base_ids": [knowledge_base_id],
        },
        headers=second_headers,
    )
    assert forbidden_topic.status_code == 404

    forbidden_delete = await client.delete(
        f"/api/v1/knowledge-bases/{knowledge_base_id}",
        headers=second_headers,
    )
    assert forbidden_delete.status_code == 404
