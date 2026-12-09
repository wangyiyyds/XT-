import pytest
from sqlalchemy import delete, select

from app.config import settings
from app.database import SessionLocal
from app.models import Conversation, Script, Topic, VideoTask
from app.services.avatar_chat import (
    estimate_from_text,
    handle_avatar_confirm,
    match_confirm_intent,
)


@pytest.fixture
def live(monkeypatch):
    monkeypatch.setattr(settings, "volc_avatar_auto", True)
    monkeypatch.setattr(settings, "volc_access_key", "AK")
    monkeypatch.setattr(settings, "volc_secret_key", "SK")
    monkeypatch.setattr(settings, "volc_avatar_cny_per_second", 0.5)
    monkeypatch.setattr(settings, "avatar_max_narration_chars", 45)
    dispatched: list[int] = []
    monkeypatch.setattr(
        "app.services.avatar_chat.dispatch_video",
        lambda task_id: dispatched.append(task_id) or "celery-mock",
    )
    return dispatched


_created_conversation_ids: list[int] = []
_created_topic_ids: list[int] = []


@pytest.fixture(autouse=True)
async def _cleanup_avatar_confirm_rows():
    yield
    if not _created_conversation_ids:
        return
    async with SessionLocal() as db:
        script_ids = list(
            await db.scalars(
                select(Script.id).where(Script.conversation_id.in_(_created_conversation_ids))
            )
        )
        if script_ids:
            await db.execute(delete(VideoTask).where(VideoTask.script_id.in_(script_ids)))
            await db.execute(delete(Script).where(Script.id.in_(script_ids)))
        await db.execute(delete(Conversation).where(Conversation.id.in_(_created_conversation_ids)))
        if _created_topic_ids:
            await db.execute(delete(Topic).where(Topic.id.in_(_created_topic_ids)))
        await db.commit()
    _created_conversation_ids.clear()
    _created_topic_ids.clear()


async def make_conversation(narration: str = "毕业迷茫怎么办？看岗位，倒推学。") -> tuple[int, int, int]:
    async with SessionLocal() as db:
        topic = Topic(
            agent_id=1, title="测试定稿选题", source="daily", raw_input="x",
            status="draft", candidates_json=[], knowledge_base_ids_json=[], knowledge_usage_json={},
        )
        db.add(topic)
        await db.flush()
        conversation = Conversation(
            topic_id=topic.id,
            agent_id=1,
            messages_json=[
                {"role": "user", "content": "写一版"},
                {"role": "assistant", "content": narration},
            ],
        )
        db.add(conversation)
        await db.commit()
        _created_conversation_ids.append(conversation.id)
        _created_topic_ids.append(topic.id)
        return topic.id, conversation.id, 1


async def run_confirm(conversation_id: int, topic_id: int, message: str, gen_type=None):
    async with SessionLocal() as db:
        conversation = await db.get(Conversation, conversation_id)
        return await handle_avatar_confirm(
            db,
            topic_id=topic_id,
            topic_title="测试定稿选题",
            agent_id=1,
            conversation=conversation,
            message=message,
            generation_type=gen_type,
        )


def test_match_patterns_exact_and_negative(monkeypatch):
    monkeypatch.setattr(settings, "volc_avatar_auto", True)
    monkeypatch.setattr(settings, "volc_access_key", "AK")
    monkeypatch.setattr(settings, "volc_secret_key", "SK")
    monkeypatch.setattr(settings, "volc_avatar_cny_per_second", 0.5)
    assert match_confirm_intent("好了", "chat") == "confirm"
    assert match_confirm_intent("可以了！", None) == "confirm"
    assert match_confirm_intent("就这样。", "chat") == "confirm"
    assert match_confirm_intent("重新生成视频", "chat") == "regen"
    assert match_confirm_intent("确认超预算生成", "chat") == "over_budget"
    # 口语化同义词与表情尾巴
    assert match_confirm_intent("这版可以👍", "chat") == "confirm"
    assert match_confirm_intent("就它了！", "chat") == "confirm"
    assert match_confirm_intent("发吧", "chat") == "confirm"
    assert match_confirm_intent("出片~", "chat") == "confirm"
    assert match_confirm_intent("再来一条", "chat") == "regen"
    # 编辑类诉求不得被劫持（句中只要还有别的汉字就放行给模型）
    assert match_confirm_intent("好了吗？再帮我加个钩子", "chat") is None
    assert match_confirm_intent("把标题改一下", "chat") is None
    assert match_confirm_intent("这版可以，结尾再狠一点", "chat") is None
    assert match_confirm_intent("不满意，重写", "chat") is None
    # 按钮显式 intent：文本无关
    assert match_confirm_intent("用这版生成视频", "chat", "confirm") == "confirm"
    assert match_confirm_intent("换个封面", "chat", "regen") == "regen"
    # script 模式不劫持（即便带了 intent）
    assert match_confirm_intent("好了", "script", "confirm") is None
    # 功能未开（单价为空）不劫持
    monkeypatch.setattr(settings, "volc_avatar_cny_per_second", None)
    assert match_confirm_intent("好了", "chat") is None


def test_estimate_from_text(monkeypatch):
    monkeypatch.setattr(settings, "volc_avatar_cny_per_second", 0.5)
    chars, seconds, cost = estimate_from_text("毕业迷茫怎么办？看岗位，倒推学。")
    assert 12 <= chars <= 17
    assert seconds >= 5
    assert cost == pytest.approx(seconds * 0.5, abs=0.01)


async def test_confirm_creates_script_and_task(live):
    topic_id, conversation_id, _ = await make_conversation()
    events = await run_confirm(conversation_id, topic_id, "好了")
    assert events and events[0]["type"] == "video_started"
    assert events[0]["task_id"]
    assert events[0]["estimated_cost_yuan"] <= 3.0
    async with SessionLocal() as db:
        task = await db.get(VideoTask, events[0]["task_id"])
        assert task.settings_json["video_provider"] == "volc_avatar"
        assert task.settings_json["trigger"] == "chat_confirm"
        script = await db.get(Script, task.script_id)
        assert script.status == "confirmed"
        assert "倒推学" in script.content_json["scenes"][0]["narration"]
    assert live == [events[0]["task_id"]]


async def test_confirm_once_then_done_and_regen(live):
    topic_id, conversation_id, _ = await make_conversation()
    first = await run_confirm(conversation_id, topic_id, "好了")
    assert first[0]["type"] == "video_started"
    # 生成中再点"好了"：只回进度，不新建（pending/processing 分支）
    busy = await run_confirm(conversation_id, topic_id, "好了")
    assert busy[0]["type"] == "video_progress"
    assert busy[0]["task_id"] == first[0]["task_id"]
    # 模拟成片完成
    async with SessionLocal() as db:
        task = await db.get(VideoTask, first[0]["task_id"])
        task.status = "completed"
        task.video_url = "https://example.com/done.mp4"
        await db.commit()
    done = await run_confirm(conversation_id, topic_id, "好了")
    assert done[0]["type"] == "video_done"
    assert done[0]["video_url"] == "https://example.com/done.mp4"
    # 明确要求"重新生成视频"才新增任务
    regen = await run_confirm(conversation_id, topic_id, "重新生成视频")
    assert regen[0]["type"] == "video_started"
    assert regen[0]["task_id"] != first[0]["task_id"]


async def test_over_budget_auto_shortens_then_generates(live, monkeypatch):
    long_text = "这是一段特别长的口播文案用来触发预算保护机制" * 4
    short_draft = "行动清单收好：拆岗位、改简历、练面试。来找我，带你跑通。"
    calls: list[str] = []

    async def fake_shorten(db, topic_title, narration, limit):
        calls.append(narration)
        return short_draft

    monkeypatch.setattr("app.services.avatar_chat._auto_shorten", fake_shorten)
    topic_id, conversation_id, _ = await make_conversation(long_text)
    warned = await run_confirm(conversation_id, topic_id, "好了")
    assert warned[0]["type"] == "video_reply"
    assert "已自动精简" in warned[0]["content"]
    assert len(calls) == 1
    # 精简稿已作为正式稿件落库：再说"好了"直接生成
    started = await run_confirm(conversation_id, topic_id, "好了")
    assert started[0]["type"] == "video_started"
    assert calls == [calls[0]]  # 第二轮没再触发精简


async def test_auto_shorten_wrapper_does_not_loop(live, monkeypatch):
    """回归：路由把"已自动精简…"包装话术（video_reply，无 kind=video）落库后，
    再说"好了"必须取精简稿直接生成，而不是把包装话术当口播稿再精简一轮（死循环）。"""
    long_text = "这是一段特别长的口播文案用来触发预算保护机制" * 4
    short_draft = "行动清单收好：拆岗位、改简历、练面试。来找我，带你跑通。"
    calls: list[str] = []

    async def fake_shorten(db, topic_title, narration, limit):
        calls.append(narration)
        return short_draft

    monkeypatch.setattr("app.services.avatar_chat._auto_shorten", fake_shorten)
    topic_id, conversation_id, _ = await make_conversation(long_text)
    warned = await run_confirm(conversation_id, topic_id, "好了")
    assert warned[0]["type"] == "video_reply"
    # 模拟 topics.py confirm_stream 的落库形状：带 video_event、不带 kind
    async with SessionLocal() as db:
        stored = await db.get(Conversation, conversation_id)
        messages = list(stored.messages_json or [])
        messages.append({"role": "user", "content": "好了"})
        messages.append(
            {
                "role": "assistant",
                "content": warned[0]["content"],
                "video_event": "video_reply",
                "task_id": None,
                "video_url": None,
                "thumbnail_url": None,
            }
        )
        stored.messages_json = messages
        await db.commit()
    started = await run_confirm(conversation_id, topic_id, "好了")
    assert started[0]["type"] == "video_started"
    assert len(calls) == 1  # 没有再触发第二轮精简


async def test_over_budget_still_long_offers_pass_through(live, monkeypatch):
    long_text = "长" * 200
    still_long = "还" * 60
    monkeypatch.setattr(
        "app.services.avatar_chat._auto_shorten",
        lambda db, t, n, l: _coro_returning(still_long),
    )
    topic_id, conversation_id, _ = await make_conversation(long_text)
    events = await run_confirm(conversation_id, topic_id, "好了")
    assert "仍超出上限" in events[0]["content"]
    passed = await run_confirm(conversation_id, topic_id, "确认超预算生成")
    assert passed[0]["type"] == "video_started"


def _coro_returning(value):
    async def _inner():
        return value
    return _inner()


async def test_budget_gate_disabled_generates_regardless_of_length(live, monkeypatch):
    """AVATAR_MAX_NARRATION_CHARS=0 → 闸门关闭：长口播不再触发自动精简，直接出片。"""
    monkeypatch.setattr(settings, "avatar_max_narration_chars", 0)
    called: list[str] = []

    async def spy_shorten(db, topic_title, narration, limit):
        called.append(narration)
        return ""

    monkeypatch.setattr("app.services.avatar_chat._auto_shorten", spy_shorten)
    long_text = "这是一段特别长的口播文案用来验证预算闸门关闭" * 12
    topic_id, conversation_id, _ = await make_conversation(long_text)
    events = await run_confirm(conversation_id, topic_id, "好了")
    assert events[0]["type"] == "video_started"
    assert events[0]["task_id"]
    assert called == []  # 完全不进精简分支


async def test_confirm_without_narration_replies_guidance(live):
    async with SessionLocal() as db:
        topic = Topic(
            agent_id=1, title="空会话选题", source="manual", raw_input="x",
            status="draft", candidates_json=[], knowledge_base_ids_json=[], knowledge_usage_json={},
        )
        db.add(topic)
        await db.flush()
        conversation = Conversation(topic_id=topic.id, agent_id=1, messages_json=[])
        db.add(conversation)
        await db.commit()
        topic_id, conversation_id = topic.id, conversation.id
    _created_conversation_ids.append(conversation_id)
    _created_topic_ids.append(topic_id)
    events = await run_confirm(conversation_id, topic_id, "好了")
    assert events[0]["type"] == "video_reply"
    assert "还没有生成文案" in events[0]["content"]


async def test_feature_off_returns_none(monkeypatch):
    monkeypatch.setattr(settings, "volc_avatar_auto", False)
    topic_id, conversation_id, _ = await make_conversation()
    assert await run_confirm(conversation_id, topic_id, "好了") is None
