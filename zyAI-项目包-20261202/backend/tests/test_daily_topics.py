import asyncio
from datetime import date, timedelta

from sqlalchemy import func, select

from app.database import SessionLocal
from app.models import (
    Agent,
    Conversation,
    PublishRecord,
    Script,
    Topic,
    UsageLog,
    VideoTask,
)
from app.services.daily_topics import (
    DAILY_MATRIX,
    dedupe_candidates,
    generate_daily_topics_for_agent,
    normalize_topic_key,
    shanghai_today,
)
from tests.conftest import register_user


def _today() -> date:
    return shanghai_today()


async def _agent_id_by_phone(phone: str) -> int:
    async with SessionLocal() as db:
        return await db.scalar(select(Agent.id).where(Agent.phone == phone))


async def _agent_used_quota(agent_id: int) -> int:
    async with SessionLocal() as db:
        agent = await db.get(Agent, agent_id)
        return int(agent.used_quota or 0)


async def _daily_rows(agent_id: int, task_date: date) -> list[Topic]:
    async with SessionLocal() as db:
        return list(
            (
                await db.scalars(
                    select(Topic)
                    .where(
                        Topic.agent_id == agent_id,
                        Topic.source == "daily",
                        Topic.task_date == task_date,
                    )
                    .order_by(Topic.id)
                )
            ).all()
        )


class RecordingProvider:
    mode = "fake"

    def __init__(self, batches: list[list[dict[str, str]]]) -> None:
        self.batches = batches
        self.calls: list[dict] = []

    async def suggest_daily_topics(self, **kwargs) -> list[dict[str, str]]:
        self.calls.append(kwargs)
        index = min(len(self.calls) - 1, len(self.batches) - 1)
        return [dict(item) for item in self.batches[index]]


def test_daily_matrix_matches_weekday_rotation():
    assert DAILY_MATRIX[0].name == "痛点型短视频"
    assert DAILY_MATRIX[1].name == "认知型短视频"
    assert DAILY_MATRIX[2].name == "趋势型短视频"
    assert DAILY_MATRIX[3].name == "案例型短视频"
    assert DAILY_MATRIX[4].name == "专业型短视频"
    # 2026-12-05 是周六
    assert date(2026, 12, 5).weekday() == 5
    assert DAILY_MATRIX[date(2026, 12, 5).weekday()].name == "实力型短视频"
    assert DAILY_MATRIX[6].name == "方案型短视频"


def test_normalize_topic_key_ignores_punctuation_and_case():
    assert normalize_topic_key("AI 招生技巧！") == normalize_topic_key("ai 招生技巧")
    assert normalize_topic_key("完全、不同的标题") != normalize_topic_key("完全不同的标题2")
    assert normalize_topic_key("！！！") == ""


def test_dedupe_candidates_drops_history_and_batch_duplicates():
    history = {normalize_topic_key("旧选题")}
    kept, dropped = dedupe_candidates(
        [
            {"title": "旧选题", "angle": "a"},
            {"title": "旧选题！", "angle": "b"},
            {"title": "新选题一", "angle": "c"},
            {"title": "新选题一", "angle": "d"},
            {"title": "  ", "angle": "e"},
        ],
        history,
    )
    assert [item["title"] for item in kept] == ["新选题一"]
    assert dropped == 4


async def test_generate_creates_daily_topics_without_touching_quota(client, monkeypatch):
    auth = await register_user(client, "13910000101")
    agent_id = await _agent_id_by_phone("13910000101")
    quota_before = await _agent_used_quota(agent_id)
    task_date = date(2026, 12, 5)  # 周六 → 实力型

    async with SessionLocal() as db:
        result = await generate_daily_topics_for_agent(db, agent_id, task_date=task_date)
    assert result["status"] == "generated"

    rows = await _daily_rows(agent_id, task_date)
    assert len(rows) == 3
    assert all(row.source == "daily" for row in rows)
    assert all(row.video_type == "实力型短视频" for row in rows)
    assert all(row.candidates_json and row.candidates_json[0]["title"] == row.title for row in rows)
    assert all(row.status == "draft" for row in rows)

    assert await _agent_used_quota(agent_id) == quota_before
    async with SessionLocal() as db:
        logs = (
            await db.scalars(
                select(UsageLog).where(
                    UsageLog.agent_id == agent_id,
                    UsageLog.detail["action"].as_string() == "daily_topic_generation",
                )
            )
        ).all()
    assert len(logs) == 1


async def test_same_day_rerun_skips_and_force_rebuilds(client, monkeypatch):
    auth = await register_user(client, "13910000102")
    agent_id = await _agent_id_by_phone("13910000102")
    task_date = date(2026, 12, 7)  # 周一 → 痛点型

    async with SessionLocal() as db:
        first = await generate_daily_topics_for_agent(db, agent_id, task_date=task_date)
        second = await generate_daily_topics_for_agent(db, agent_id, task_date=task_date)
    assert first["status"] == "generated"
    assert second["status"] == "skipped"
    assert len(await _daily_rows(agent_id, task_date)) == 3

    async with SessionLocal() as db:
        forced = await generate_daily_topics_for_agent(db, agent_id, task_date=task_date, force=True)
    assert forced["status"] == "generated"
    rows = await _daily_rows(agent_id, task_date)
    assert len(rows) == 3


async def test_seven_day_dedup_excludes_recent_titles_and_refills(client, monkeypatch):
    auth = await register_user(client, "13910000103")
    agent_id = await _agent_id_by_phone("13910000103")
    day_one = date(2026, 12, 1)
    day_two = day_one + timedelta(days=1)

    async with SessionLocal() as db:
        await generate_daily_topics_for_agent(db, agent_id, task_date=day_one)
    history_titles = [row.title for row in await _daily_rows(agent_id, day_one)]
    assert len(history_titles) == 3

    from app.services import daily_topics as daily_service

    fake = RecordingProvider(
        [
            [
                {"title": history_titles[0], "angle": "重复的历史题"},
                {"title": "本周新选题·甲", "angle": "甲角度"},
                {"title": "本周新选题·甲！", "angle": "批内近重复"},
            ],
            [
                {"title": "本周新选题·甲", "angle": "与已接收重复"},
                {"title": "本周新选题·乙", "angle": "乙角度"},
                {"title": "本周新选题·丙", "angle": "丙角度"},
                {"title": "本周新选题·丁", "angle": "丁角度"},
            ],
        ]
    )
    monkeypatch.setattr(daily_service, "get_llm_provider", lambda *args, **kwargs: fake)

    async with SessionLocal() as db:
        result = await generate_daily_topics_for_agent(db, agent_id, task_date=day_two)

    assert result["status"] == "generated"
    # 第一次调用就收到了昨日标题的排除清单
    assert set(history_titles).issubset(set(fake.calls[0]["exclude_titles"]))
    # 去重后不足 3 个，触发补调用，且补调用携带了已接收标题
    assert len(fake.calls) == 2
    assert "本周新选题·甲" in fake.calls[1]["exclude_titles"]
    titles = [row.title for row in await _daily_rows(agent_id, day_two)]
    assert titles == ["本周新选题·甲", "本周新选题·乙", "本周新选题·丙"]


async def test_daily_endpoint_shapes_and_isolation(client):
    auth = await register_user(client, "13910000104")
    headers = {"Authorization": f"Bearer {auth['access_token']}"}
    other = await register_user(client, "13910000105")
    other_headers = {"Authorization": f"Bearer {other['access_token']}"}
    agent_id = await _agent_id_by_phone("13910000104")
    task_date = date(2026, 12, 3)  # 周四 → 案例型

    empty = await client.get("/api/v1/topics/daily", params={"date": task_date.isoformat()}, headers=headers)
    assert empty.status_code == 200
    body = empty.json()
    assert body["generated"] is False
    assert body["items"] == []
    assert body["video_type"] == "案例型短视频"
    assert body["goal"] == "让客户相信结果"

    async with SessionLocal() as db:
        await generate_daily_topics_for_agent(db, agent_id, task_date=task_date)

    generated = await client.get("/api/v1/topics/daily", params={"date": task_date.isoformat()}, headers=headers)
    assert generated.status_code == 200
    body = generated.json()
    assert body["generated"] is True
    assert len(body["items"]) == 3
    assert body["items"][0]["topic_id"] > 0
    assert body["items"][0]["angle"]

    # 未生成过的其他账号看不到别人的日更
    foreign = await client.get("/api/v1/topics/daily", params={"date": task_date.isoformat()}, headers=other_headers)
    assert foreign.json()["generated"] is False

    invalid = await client.get("/api/v1/topics/daily", params={"date": "2026-13-45"}, headers=headers)
    assert invalid.status_code == 422


async def test_daily_items_flag_published_topics(client):
    """链路里存在 published 发布记录的选题，日更接口逐条带 published=True（工作台据此置灰）。"""
    auth = await register_user(client, "13910000197")
    headers = {"Authorization": f"Bearer {auth['access_token']}"}
    agent_id = await _agent_id_by_phone("13910000197")
    task_date = date(2026, 12, 3)
    async with SessionLocal() as db:
        await generate_daily_topics_for_agent(db, agent_id, task_date=task_date)
        rows = list(
            await db.scalars(
                select(Topic)
                .where(Topic.agent_id == agent_id, Topic.task_date == task_date)
                .order_by(Topic.id)
            )
        )
        topic = rows[0]
        conversation = Conversation(topic_id=topic.id, agent_id=agent_id, messages_json=[])
        db.add(conversation)
        await db.flush()
        script = Script(
            topic_id=topic.id, conversation_id=conversation.id, agent_id=agent_id,
            title=topic.title, content_json={"title": topic.title, "total_duration": 10, "scenes": []},
            total_duration=10, version=1, status="video_ready",
        )
        db.add(script)
        await db.flush()
        video = VideoTask(
            script_id=script.id, agent_id=agent_id, settings_json={},
            status="completed", progress=100, video_url="https://media.test/v.mp4",
        )
        db.add(video)
        await db.flush()
        db.add(
            PublishRecord(
                video_task_id=video.id, agent_id=agent_id, platform="douyin",
                title=topic.title, hashtags="", status="published",
            )
        )
        await db.commit()

    body = (
        await client.get(
            "/api/v1/topics/daily", params={"date": task_date.isoformat()}, headers=headers
        )
    ).json()
    flags = {item["topic_id"]: item["published"] for item in body["items"]}
    assert flags[topic.id] is True
    assert sum(1 for value in flags.values() if value) == 1


async def test_regenerate_endpoint_inline_flow(client):
    auth = await register_user(client, "13910000106")
    headers = {"Authorization": f"Bearer {auth['access_token']}"}

    trigger = await client.post("/api/v1/topics/daily/generate", headers=headers)
    assert trigger.status_code == 200
    assert trigger.json()["task_ref"].startswith("inline-daily-topics-")

    body = {}
    for _ in range(40):
        await asyncio.sleep(0.05)
        response = await client.get("/api/v1/topics/daily", headers=headers)
        assert response.status_code == 200
        body = response.json()
        if body["generated"]:
            break
    assert body["generated"] is True
    assert len(body["items"]) == 3


async def test_daily_endpoint_generates_on_first_visit_without_click(client):
    auth = await register_user(client, "13910000108")
    headers = {"Authorization": f"Bearer {auth['access_token']}"}
    agent_id = await _agent_id_by_phone("13910000108")

    response = await client.get("/api/v1/topics/daily", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["generated"] is True
    assert len(body["items"]) == 3
    assert body["date"] == _today().isoformat()
    assert len(await _daily_rows(agent_id, _today())) == 3


async def test_concurrent_first_visits_generate_exactly_one_batch(client):
    auth = await register_user(client, "13910000109")
    headers = {"Authorization": f"Bearer {auth['access_token']}"}
    agent_id = await _agent_id_by_phone("13910000109")

    first, second = await asyncio.gather(
        client.get("/api/v1/topics/daily", headers=headers),
        client.get("/api/v1/topics/daily", headers=headers),
    )
    for response in (first, second):
        assert response.status_code == 200
    # 占位锁保证只有一方真正出题；落败方可能早于胜方提交而先返回占位
    assert first.json()["generated"] or second.json()["generated"]
    rows = await _daily_rows(agent_id, _today())
    assert len(rows) == 3


async def test_lazy_generation_failure_self_heals_without_click(client, monkeypatch):
    auth = await register_user(client, "13910000110")
    headers = {"Authorization": f"Bearer {auth['access_token']}"}
    agent_id = await _agent_id_by_phone("13910000110")

    from app.services import daily_topics as daily_service
    from app.services.llm import LLMNotConfigured

    def boom(*args, **kwargs):
        raise LLMNotConfigured("模拟大模型不可用")

    monkeypatch.setattr(daily_service, "get_llm_provider", boom)
    failed = await client.get("/api/v1/topics/daily", headers=headers)
    assert failed.status_code == 200  # 不报 500，返回未生成占位
    assert failed.json()["generated"] is False
    assert len(await _daily_rows(agent_id, _today())) == 0

    # 模型恢复后，下一次普通访问自动补生成，无需用户点击任何按钮
    monkeypatch.undo()
    recovered = await client.get("/api/v1/topics/daily", headers=headers)
    assert recovered.json()["generated"] is True
    assert len(await _daily_rows(agent_id, _today())) == 3


async def test_workspace_summary_exposes_daily_topics_without_hijacking_latest(client):
    auth = await register_user(client, "13910000107")
    headers = {"Authorization": f"Bearer {auth['access_token']}"}

    created = await client.post(
        "/api/v1/topics",
        json={"raw_input": "介绍人工智能视觉设计职业", "source": "manual"},
        headers=headers,
    )
    assert created.status_code == 201

    # 打开工作台即自动生成，无需任何点击
    summary = await client.get("/api/v1/workspace/summary", headers=headers)
    assert summary.status_code == 200
    body = summary.json()
    assert body["daily_topics"]["generated"] is True
    assert len(body["daily_topics"]["items"]) == 3
    # daily 行 created/updated 更晚，但 latest_topic 仍必须是用户手动选题
    assert body["latest_topic"] is not None
    assert body["latest_topic"]["source"] == "manual"

    # 二次访问不重复生成
    again = await client.get("/api/v1/workspace/summary", headers=headers)
    assert len(again.json()["daily_topics"]["items"]) == 3
    agent_id = await _agent_id_by_phone("13910000107")
    assert len(await _daily_rows(agent_id, _today())) == 3
