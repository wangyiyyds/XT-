import asyncio as asyncio_module
from pathlib import Path

import pytest

from app.config import settings
from app.schemas import ScriptPlan
from app.services import ai_video as ai_video_module
from app.services.ai_video import MAX_AVATAR_AUDIO_SECONDS, AIVideoService
from app.services.errors import ExternalServiceError
from app.services.volc_visual import VolcNetworkError


@pytest.fixture
def plan() -> ScriptPlan:
    return ScriptPlan(
        title="测试数字人文案",
        total_duration=20,
        target_platform="douyin",
        scenes=[
            {
                "index": 1,
                "duration": 10,
                "narration": "第一段口播内容。",
                "visual_description": "画面一",
                "text_overlay": "字幕一",
            },
            {
                "index": 2,
                "duration": 10,
                "narration": "第二段口播内容。",
                "visual_description": "画面二",
                "text_overlay": "字幕二",
            },
        ],
        bgm_suggestion="轻音乐",
    )


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setattr(settings, "volc_access_key", "AK")
    monkeypatch.setattr(settings, "volc_secret_key", "SK")
    monkeypatch.setattr(settings, "volc_avatar_resource_id", "avatar-x")
    monkeypatch.setattr(settings, "volc_avatar_poll_interval", 3)
    monkeypatch.setattr(settings, "ai_video_timeout", 60)
    # OmniHuman 默认路线需要形象图：方案 B 的本地路径（复用 fake_audio 文件）
    monkeypatch.setattr(settings, "volc_avatar_req_key", "realman_avatar_picture_omni20_cvtob")
    monkeypatch.setattr(settings, "volc_avatar_image_url", "")


@pytest.fixture
def fake_audio(monkeypatch, tmp_path):
    narration = tmp_path / "narration.wav"
    narration.write_bytes(b"RIFFfake")

    async def _build(self, plan, work_dir):
        return narration

    monkeypatch.setattr(AIVideoService, "_build_avatar_audio", _build)
    # 形象照片复用同一个临时文件（_stage_avatar_image 需要真实存在的本地文件）
    monkeypatch.setattr(settings, "volc_avatar_image_path", str(narration))
    return narration


@pytest.fixture
def fake_storage(monkeypatch):
    calls: list = []

    async def upload_public(source, object_key):
        calls.append((source, object_key))
        return "https://cdn.example.com/" + object_key

    monkeypatch.setattr(ai_video_module.storage_service, "upload_public", upload_public)
    return calls


def make_progress():
    seen: list[int] = []

    async def on_progress(value):
        seen.append(value)

    return seen, on_progress


def make_states():
    states: list = []

    async def on_state(changes):
        states.append(dict(changes))

    return states, on_state


async def run_avatar(service, plan, current, on_progress, on_state):
    return await service._volc_avatar(plan, 777, current, on_progress, on_state)


async def test_avatar_submit_poll_and_return_url(
    configured, fake_audio, fake_storage, monkeypatch, tmp_path
):
    submitted: list = []
    poll_states = [
        {"status": "in_progress"},
        {"status": "done", "video_url": "https://v.example.com/out.mp4"},
    ]

    async def fake_submit(audio_url, resource_id=None, image_url=None):
        submitted.append({"audio": audio_url, "image": image_url})
        return "remote-task-1"

    results = list(poll_states)

    async def fake_get(task_id):
        return results.pop(0) if results else poll_states[-1]

    monkeypatch.setattr(ai_video_module, "submit_avatar_task", fake_submit)
    monkeypatch.setattr(ai_video_module, "get_task_result", fake_get)
    real_sleep = asyncio_module.sleep

    monkeypatch.setattr(ai_video_module.asyncio, "sleep", lambda *_: real_sleep(0))

    service = AIVideoService()
    monkeypatch.setattr(service, "_work_dir", lambda task_id: tmp_path)
    seen, on_progress = make_progress()
    states, on_state = make_states()

    url, headers = await run_avatar(service, None, {}, on_progress, on_state)
    assert url == "https://v.example.com/out.mp4"
    assert headers is None
    # 提交携带公网直链音频 + 形象图（image_url 经 _stage_avatar_image 临时上传）
    assert submitted and submitted[0]["audio"].startswith(
        "https://cdn.example.com/digital-human/777-"
    )
    assert submitted[0]["image"].startswith("https://cdn.example.com/digital-human/777-")
    saved = [s for s in states if s.get("provider_state") == "provider_task_saved"]
    assert saved and saved[0]["provider_task_id"] == "remote-task-1"
    # 音频 + 形象两个临时 key 都随状态落库，供成片后清理（方案 B）
    posting = next(s for s in states if s.get("provider_state") == "posting")
    filenames = sorted(key.split("/")[-1] for key in posting["dh_temp_object_keys"])
    assert filenames == ["narration.wav", "portrait.wav"]
    for key in posting["dh_temp_object_keys"]:
        assert key.startswith("digital-human/777-") and len(key.split("/")[1].split("-", 1)[1]) >= 16
    assert 20 in seen and 45 in seen


async def test_stage_avatar_image_missing_file_raises(configured, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "volc_avatar_image_path", str(tmp_path / "not-here.jpg"))
    monkeypatch.setattr(settings, "volc_avatar_image_url", "")
    service = AIVideoService()
    with pytest.raises(ExternalServiceError, match="不存在"):
        await service._stage_avatar_image(777)


async def test_stage_avatar_image_falls_back_to_url(configured, monkeypatch):
    monkeypatch.setattr(settings, "volc_avatar_image_path", "")
    monkeypatch.setattr(settings, "volc_avatar_image_url", "https://stable.example.com/p.jpg")
    service = AIVideoService()
    url, key = await service._stage_avatar_image(777)
    assert url == "https://stable.example.com/p.jpg"
    assert key is None  # 常驻 URL 不属于临时素材，不删


async def test_stage_avatar_image_uploads_local_path(configured, monkeypatch, tmp_path):
    portrait = tmp_path / "portrait.jpg"
    portrait.write_bytes(b"jpegfake")
    monkeypatch.setattr(settings, "volc_avatar_image_path", str(portrait))
    uploaded: list = []

    async def upload_public(source, object_key):
        uploaded.append(object_key)
        return f"https://cdn.example.com/{object_key}"

    monkeypatch.setattr(ai_video_module.storage_service, "upload_public", upload_public)
    service = AIVideoService()
    url, key = await service._stage_avatar_image(777)
    assert url == f"https://cdn.example.com/{key}"
    assert key.startswith("digital-human/777-") and key.endswith(".jpg")
    assert uploaded == [key]


async def test_resume_reuses_saved_task_id_without_second_submit(
    configured, fake_audio, fake_storage, monkeypatch, tmp_path
):
    async def forbidden_submit(audio_url, resource_id=None, image_url=None):
        raise AssertionError("续跑任务禁止再次提交（避免重复扣费）")

    async def fake_get(task_id):
        assert task_id == "remote-task-9"
        return {"status": "success", "_video_url": "https://v.example.com/resume.mp4"}

    monkeypatch.setattr(ai_video_module, "submit_avatar_task", forbidden_submit)
    monkeypatch.setattr(ai_video_module, "get_task_result", fake_get)

    service = AIVideoService()
    monkeypatch.setattr(service, "_work_dir", lambda task_id: tmp_path)
    _, on_progress = make_progress()
    _, on_state = make_states()
    url, _ = await run_avatar(
        service, None, {"provider_task_id": "remote-task-9"}, on_progress, on_state
    )
    assert url == "https://v.example.com/resume.mp4"


async def test_failed_status_raises(configured, fake_audio, fake_storage, monkeypatch, tmp_path):
    async def fake_submit(audio_url, resource_id=None, image_url=None):
        return "remote-task-2"

    async def fake_get(task_id):
        return {"status": "failed", "message": "音频拉取失败"}

    monkeypatch.setattr(ai_video_module, "submit_avatar_task", fake_submit)
    monkeypatch.setattr(ai_video_module, "get_task_result", fake_get)

    service = AIVideoService()
    monkeypatch.setattr(service, "_work_dir", lambda task_id: tmp_path)
    _, on_progress = make_progress()
    _, on_state = make_states()
    with pytest.raises(ExternalServiceError, match="音频拉取失败"):
        await run_avatar(service, None, {}, on_progress, on_state)


async def test_local_audio_url_rejected_before_submit(
    configured, fake_audio, monkeypatch, tmp_path
):
    async def upload_public(source, object_key):
        return "http://127.0.0.1:8000/media/narration.wav"

    monkeypatch.setattr(ai_video_module.storage_service, "upload_public", upload_public)

    async def forbidden_submit(audio_url, resource_id=None, image_url=None):
        raise AssertionError("内网地址不得提交给火山")

    monkeypatch.setattr(ai_video_module, "submit_avatar_task", forbidden_submit)

    service = AIVideoService()
    monkeypatch.setattr(service, "_work_dir", lambda task_id: tmp_path)
    _, on_progress = make_progress()
    _, on_state = make_states()
    with pytest.raises(ExternalServiceError, match="公网"):
        await run_avatar(service, None, {}, on_progress, on_state)


async def test_submit_network_error_marks_outcome_unknown(
    configured, fake_audio, fake_storage, monkeypatch, tmp_path
):
    async def network_fail(audio_url, resource_id=None, image_url=None):
        raise VolcNetworkError("网络请求失败")

    monkeypatch.setattr(ai_video_module, "submit_avatar_task", network_fail)

    service = AIVideoService()
    monkeypatch.setattr(service, "_work_dir", lambda task_id: tmp_path)
    _, on_progress = make_progress()
    states, on_state = make_states()
    with pytest.raises(ExternalServiceError, match="不会自动重试"):
        await run_avatar(service, None, {}, on_progress, on_state)
    assert states[-1]["provider_state"] == "create_outcome_unknown"


async def test_volc_tts_preferred_when_key_set(configured, monkeypatch, tmp_path):
    calls: list[str] = []

    async def fake_volc(text):
        calls.append(f"volc:{text}")
        return b"volcmp3"

    async def fake_ali(text, voice_type="female_warm"):
        calls.append(f"ali:{text}")
        return b"alimp3"

    monkeypatch.setattr(settings, "volc_tts_api_key", "VKT")
    monkeypatch.setattr("app.services.volc_tts.synthesize", fake_volc)
    monkeypatch.setattr(ai_video_module.tts_service, "synthesize", fake_ali)
    service = AIVideoService()
    data = await service._tts_segment("你好", "female_warm")
    assert data == b"volcmp3"
    assert calls == ["volc:你好"]


async def test_ali_tts_fallback_without_volc_key(configured, monkeypatch):
    async def fake_volc(text):
        raise AssertionError("未配置豆包 key 不应调用火山 TTS")

    async def fake_ali(text, voice_type="female_warm"):
        return b"alimp3"

    monkeypatch.setattr(settings, "volc_tts_api_key", "")
    monkeypatch.setattr("app.services.volc_tts.synthesize", fake_volc)
    monkeypatch.setattr(ai_video_module.tts_service, "synthesize", fake_ali)
    service = AIVideoService()
    data = await service._tts_segment("你好", "female_warm")
    assert data == b"alimp3"


async def test_overlong_narration_rejected(configured, monkeypatch, tmp_path):
    async def fake_synth(text, voice_type="female_warm"):
        return b"mp3"

    monkeypatch.setattr(ai_video_module.tts_service, "synthesize", fake_synth)
    monkeypatch.setattr(
        AIVideoService, "_probe_duration", classmethod(lambda cls, path: MAX_AVATAR_AUDIO_SECONDS + 1)
    )
    monkeypatch.setattr(ai_video_module.subprocess, "run", lambda *a, **k: None)

    service = AIVideoService()
    plan = ScriptPlan(
        title="超长文案",
        total_duration=180,
        scenes=[
            {
                "index": 1,
                "duration": 180,
                "narration": "内容",
                "visual_description": "画面",
                "text_overlay": "字",
            }
        ],
        bgm_suggestion="轻音乐",
    )
    with pytest.raises(ExternalServiceError, match="拆分为多条"):
        await service._build_avatar_audio(plan, tmp_path)
