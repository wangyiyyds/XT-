from tests.conftest import register_user


async def test_workspace_exposes_only_topic_and_script_stages(client):
    auth = await register_user(client, "13800000896", nickname="文案代理")
    headers = {"Authorization": f"Bearer {auth['access_token']}"}

    response = await client.get("/api/v1/workspace/summary", headers=headers)

    assert response.status_code == 200, response.text
    stages = response.json()["route_stages"]
    assert [stage["key"] for stage in stages] == ["topic", "script"]
    assert not {"video", "publish", "interaction"} & {
        stage["key"] for stage in stages
    }
