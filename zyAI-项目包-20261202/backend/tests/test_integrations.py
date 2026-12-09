from __future__ import annotations

import hashlib
import json
from pathlib import Path

import httpx

from app.api.routes.webhooks import _extract_challenge, _verify_signature
from app.config import settings
from app.database import SessionLocal
from app.models import VideoTask
from app.schemas import ScriptPlan
from app.services.capabilities import get_capabilities
from app.services.encryption import decrypt_token, encrypt_token
from app.services.oauth import create_oauth_state, decode_oauth_state
from app.services.platforms.base import AccountCredentials
from app.services.platforms.douyin import DouyinAdapter
from app.services.platforms.kuaishou import KuaishouAdapter
from app.services.sms import SmsService
from app.services.video import video_service
from tests.conftest import register_user


def _response(payload: dict) -> httpx.Response:
    return httpx.Response(
        200,
        json=payload,
        request=httpx.Request("POST", "https://provider.test"),
    )


def test_token_encryption_round_trip() -> None:
    encrypted = encrypt_token("platform-access-token")
    assert encrypted != "platform-access-token"
    assert decrypt_token(encrypted) == "platform-access-token"


def test_oauth_state_is_signed_and_platform_bound() -> None:
    state = create_oauth_state(77, "douyin")
    assert decode_oauth_state(state, "douyin") == 77
    try:
        decode_oauth_state(state, "kuaishou")
    except ValueError as exc:
        assert "不匹配" in str(exc)
    else:
        raise AssertionError("OAuth state 不应跨平台复用")


def test_capabilities_report_missing_names(monkeypatch) -> None:
    monkeypatch.setattr(settings, "tts_provider", "aliyun")
    monkeypatch.setattr(settings, "tts_access_key", "")
    monkeypatch.setattr(settings, "tts_secret_key", "")
    monkeypatch.setattr(settings, "tts_app_key", "")
    # 注意：video.configured 是全部 provider 的聚合值，本机 .env 配了任意一家
    # （火山/百炼/方舟）都会为 True；本测试断言的是经典链路 → 按 provider 断言才环境无关
    capabilities = get_capabilities()
    classic = next(p for p in capabilities["video"]["providers"] if p["id"] == "classic")
    assert classic["configured"] is False
    assert "TTS_ACCESS_KEY" in capabilities["video"]["missing"]
    assert "TTS_SECRET_KEY" in capabilities["video"]["missing"]


async def test_sms_aliyun_adapter_calls_sdk_boundary(monkeypatch) -> None:
    calls: list[tuple[str, str]] = []
    monkeypatch.setattr(settings, "sms_provider", "aliyun")
    monkeypatch.setattr(settings, "sms_access_key", "ak")
    monkeypatch.setattr(settings, "sms_secret_key", "sk")
    monkeypatch.setattr(settings, "sms_sign_name", "智营AI")
    monkeypatch.setattr(settings, "sms_template_code", "SMS_123")
    monkeypatch.setattr(
        SmsService,
        "_send_aliyun",
        staticmethod(lambda phone, code: calls.append((phone, code))),
    )
    await SmsService().send_code("13800000901", "952701")
    assert calls == [("13800000901", "952701")]


async def test_douyin_upload_and_publish_uses_official_flow(monkeypatch, tmp_path: Path) -> None:
    video = tmp_path / "video.mp4"
    cover = tmp_path / "cover.jpg"
    video.write_bytes(b"video")
    cover.write_bytes(b"cover")

    class FakeClient:
        def __init__(self) -> None:
            self.urls: list[str] = []

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

        async def post(self, url: str, **kwargs):
            self.urls.append(url)
            if url.endswith("/api/douyin/v1/video/upload_video/"):
                return _response(
                    {"data": {"error_code": 0, "video": {"video_id": "upload-1"}}}
                )
            return _response({"data": {"error_code": 0, "item_id": "item-1"}})

    fake = FakeClient()
    monkeypatch.setattr("app.services.platforms.douyin.client", lambda: fake)
    adapter = DouyinAdapter(AccountCredentials(platform_uid="open-1", access_token="token"))
    result = await adapter.upload_and_publish(video, cover, "正式标题", ["#品牌"])
    assert result.video_id == "item-1"
    assert result.pending_review is True
    assert fake.urls[-2:] == [
        "https://open.douyin.com/api/douyin/v1/video/upload_video/",
        "https://open.douyin.com/api/douyin/v1/video/create_video/",
    ]


async def test_kuaishou_fragment_upload_and_publish_flow(monkeypatch, tmp_path: Path) -> None:
    video = tmp_path / "video.mp4"
    cover = tmp_path / "cover.jpg"
    video.write_bytes(b"video")
    cover.write_bytes(b"cover")
    monkeypatch.setattr(settings, "kuaishou_app_id", "app-1")

    class FakeClient:
        def __init__(self) -> None:
            self.urls: list[str] = []

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

        async def post(self, url: str, **kwargs):
            self.urls.append(url)
            if url.endswith("/start_upload"):
                return _response(
                    {
                        "result": 1,
                        "upload_token": "upload-1",
                        "endpoint": "uploader.kuaishou.test",
                    }
                )
            if url.endswith("/publish"):
                return _response(
                    {
                        "result": 1,
                        "video_info": {
                            "photo_id": "photo-1",
                            "play_url": "https://video.test/photo-1",
                            "pending": True,
                        },
                    }
                )
            return _response({"result": 1})

    fake = FakeClient()
    monkeypatch.setattr("app.services.platforms.kuaishou.client", lambda: fake)
    adapter = KuaishouAdapter(AccountCredentials(platform_uid="open-1", access_token="token"))
    result = await adapter.upload_and_publish(video, cover, "正式标题", ["#品牌"])
    assert result.video_id == "photo-1"
    assert result.pending_review is True
    assert "http://uploader.kuaishou.test/api/upload/fragment" in fake.urls
    assert "http://uploader.kuaishou.test/api/upload/complete" in fake.urls
    assert fake.urls[-1] == "https://open.kuaishou.com/openapi/photo/publish"


def test_douyin_webhook_signature_uses_client_secret(monkeypatch) -> None:
    body = b'{"event":"verify_webhook"}'
    monkeypatch.setattr(settings, "douyin_client_secret", "secret")
    signature = hashlib.sha1(b"secret" + body).hexdigest()
    _verify_signature("douyin", body, signature, None, None)


def test_douyin_webhook_challenge_supports_both_payload_shapes() -> None:
    assert _extract_challenge({"challenge": "direct-value"}) == "direct-value"
    assert _extract_challenge({"content": {"challenge": "nested-value"}}) == "nested-value"
    assert (
        _extract_challenge({"content": '{"challenge":"string-value"}'})
        == "string-value"
    )
    assert _extract_challenge({"content": {"challenge": 12345}}) == 12345
    assert _extract_challenge({"challenge": ""}) is None


async def test_video_pipeline_orchestration_with_provider_doubles(
    monkeypatch,
    tmp_path: Path,
) -> None:
    async def fake_tts(text: str, voice_type: str) -> bytes:
        assert text
        assert voice_type == "female_warm"
        return b"audio"

    async def fake_stock(query: str) -> bytes:
        assert query
        return b"image"

    async def fake_upload(source: Path, object_key: str) -> str:
        assert source.is_file()
        return f"https://media.test/{object_key}"

    def fake_run(command: list[str], cwd: Path) -> None:
        (cwd / command[-1]).write_bytes(b"generated")

    monkeypatch.setattr(settings, "video_work_root", str(tmp_path / "jobs"))
    monkeypatch.setattr(settings, "bgm_default_path", "")
    monkeypatch.setattr(video_service, "_ffmpeg_executable", lambda: "ffmpeg")
    monkeypatch.setattr(video_service, "_run", fake_run)
    monkeypatch.setattr("app.services.video.tts_service.synthesize", fake_tts)
    monkeypatch.setattr("app.services.video.stock_service.get_portrait_image", fake_stock)
    monkeypatch.setattr("app.services.video.storage_service.upload", fake_upload)

    plan = ScriptPlan.model_validate(
        {
            "title": "测试成片",
            "total_duration": 15,
            "target_platform": "douyin",
            "scenes": [
                {
                    "index": 1,
                    "duration": 15,
                    "narration": "真实语音输入",
                    "visual_description": "真实素材检索词",
                    "text_overlay": "字幕",
                }
            ],
            "bgm_suggestion": "无",
            "hashtags": ["#测试"],
        }
    )
    progress: list[int] = []

    async def on_progress(value: int) -> None:
        progress.append(value)

    result = await video_service.generate(
        901,
        plan,
        voice_type="female_warm",
        on_progress=on_progress,
    )
    assert result["video_url"] == "https://media.test/videos/901/final.mp4"
    assert result["thumbnail_url"] == "https://media.test/videos/901/thumbnail.jpg"
    assert progress[-1] == 98


async def test_video_task_and_manual_wechat_publish_api(client, monkeypatch) -> None:
    auth = await register_user(client, "13800000902")
    headers = {"Authorization": f"Bearer {auth['access_token']}"}
    topic = await client.post(
        "/api/v1/topics",
        json={"raw_input": "为正式产品生成短视频", "source": "manual"},
        headers=headers,
    )
    chat = await client.post(
        f"/api/v1/topics/{topic.json()['id']}/chat",
        json={"message": "生成15秒的视频方案"},
        headers=headers,
    )
    script_event = next(
        json.loads(line.removeprefix("data: "))
        for line in chat.text.splitlines()
        if line.startswith("data: ") and '"type": "script"' in line
    )
    scripts = await client.get("/api/v1/scripts", headers=headers)
    script = scripts.json()["items"][0]
    confirmed = await client.put(
        f"/api/v1/scripts/{script['id']}",
        json={"content": script_event["content"], "status": "confirmed"},
        headers=headers,
    )
    assert confirmed.status_code == 200

    monkeypatch.setattr(
        "app.api.routes.video_tasks.get_capabilities",
        lambda: {"video": {"configured": True}},
    )
    monkeypatch.setattr("app.api.routes.video_tasks.dispatch_video", lambda task_id: f"test-{task_id}")
    created = await client.post(
        "/api/v1/video-tasks",
        json={"script_id": script["id"], "voice_type": "female_warm"},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    task_id = created.json()["id"]

    async with SessionLocal() as db:
        task = await db.get(VideoTask, task_id)
        assert task is not None
        task.status = "completed"
        task.progress = 100
        task.video_url = "https://media.test/video.mp4"
        task.thumbnail_url = "https://media.test/cover.jpg"
        task.video_object_key = "videos/test/video.mp4"
        task.thumbnail_object_key = "videos/test/cover.jpg"
        await db.commit()

    published = await client.post(
        "/api/v1/publish",
        json={
            "video_task_id": task_id,
            "platforms": ["wechat"],
            "title": "准备发布",
            "hashtags": ["#测试"],
        },
        headers=headers,
    )
    assert published.status_code == 201, published.text
    record = published.json()["items"][0]
    assert record["status"] == "waiting_manual"
    assert record["manual_handoff_json"]["video_url"] == "https://media.test/video.mp4"


async def _completed_video_task(client, headers: dict, monkeypatch) -> int:
    """走 topic→chat→script→confirm→video-task 全链路并把任务改成 completed。"""
    topic = await client.post(
        "/api/v1/topics",
        json={"raw_input": "一键发布回归选题", "source": "manual"},
        headers=headers,
    )
    chat = await client.post(
        f"/api/v1/topics/{topic.json()['id']}/chat",
        json={"message": "生成15秒的视频方案"},
        headers=headers,
    )
    script_event = next(
        json.loads(line.removeprefix("data: "))
        for line in chat.text.splitlines()
        if line.startswith("data: ") and '"type": "script"' in line
    )
    scripts = await client.get("/api/v1/scripts", headers=headers)
    script = scripts.json()["items"][0]
    confirmed = await client.put(
        f"/api/v1/scripts/{script['id']}",
        json={"content": script_event["content"], "status": "confirmed"},
        headers=headers,
    )
    assert confirmed.status_code == 200
    monkeypatch.setattr(
        "app.api.routes.video_tasks.get_capabilities",
        lambda: {"video": {"configured": True}},
    )
    monkeypatch.setattr("app.api.routes.video_tasks.dispatch_video", lambda task_id: f"test-{task_id}")
    created = await client.post(
        "/api/v1/video-tasks",
        json={"script_id": script["id"], "voice_type": "female_warm"},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    task_id = created.json()["id"]
    async with SessionLocal() as db:
        task = await db.get(VideoTask, task_id)
        assert task is not None
        task.status = "completed"
        task.progress = 100
        task.video_url = "https://media.test/video.mp4"
        task.thumbnail_url = "https://media.test/cover.jpg"
        task.video_object_key = "videos/test/video.mp4"
        task.thumbnail_object_key = "videos/test/cover.jpg"
        await db.commit()
    return task_id


async def test_one_click_handoff_publish_all_platforms(client, monkeypatch) -> None:
    """无平台凭证时三平台都走手动交接（拉起发布页），不要求绑定账号且幂等。"""
    auth = await register_user(client, "13800000903")
    headers = {"Authorization": f"Bearer {auth['access_token']}"}
    task_id = await _completed_video_task(client, headers, monkeypatch)
    monkeypatch.setattr(
        "app.api.routes.publishing.get_capabilities",
        lambda: {"platforms": {}},
    )
    payload = {
        "video_task_id": task_id,
        "platforms": ["douyin", "kuaishou", "wechat"],
        "title": "明天照这三步做",
        "hashtags": ["AI求职"],
    }
    published = await client.post("/api/v1/publish", json=payload, headers=headers)
    assert published.status_code == 201, published.text
    items = published.json()["items"]
    assert len(items) == 3
    for item in items:
        assert item["status"] == "waiting_manual"
        assert item["social_account_id"] is None
        handoff = item["manual_handoff_json"]
        assert handoff["video_url"] == "https://media.test/video.mp4"
        assert handoff["creator_upload_url"].startswith("https://")
        assert handoff["platform_label"] in {"抖音", "快手", "视频号"}
        assert handoff["hashtags"] == "#AI求职"

    douyin = next(i for i in items if i["platform"] == "douyin")
    done = await client.post(f"/api/v1/publish/{douyin['id']}/manual-complete", headers=headers)
    assert done.status_code == 200, done.text
    assert done.json()["status"] == "published"
    assert done.json()["published_at"]

    # 重复提交不新建：抖音复用已发布记录，其余复用 waiting_manual
    again = await client.post("/api/v1/publish", json=payload, headers=headers)
    assert again.status_code == 201, again.text
    by_platform = {i["platform"]: i for i in again.json()["items"]}
    assert by_platform["douyin"]["id"] == douyin["id"]
    kuaishou_id = next(i["id"] for i in items if i["platform"] == "kuaishou")
    assert by_platform["kuaishou"]["id"] == kuaishou_id

    listed = await client.get(f"/api/v1/publish?video_task_id={task_id}", headers=headers)
    assert listed.json()["total"] == 3
    filtered = await client.get(
        f"/api/v1/publish?video_task_id={task_id}&status=published", headers=headers
    )
    assert filtered.json()["total"] == 1
    assert filtered.json()["items"][0]["platform"] == "douyin"
    empty = await client.get("/api/v1/publish?video_task_id=99999999", headers=headers)
    assert empty.json()["total"] == 0


async def test_publish_still_requires_account_when_auto_configured(client, monkeypatch) -> None:
    """守向后兼容：平台开通了自动发布却没绑账号 → 依旧 409。"""
    auth = await register_user(client, "13800000904")
    headers = {"Authorization": f"Bearer {auth['access_token']}"}
    task_id = await _completed_video_task(client, headers, monkeypatch)
    monkeypatch.setattr(
        "app.api.routes.publishing.get_capabilities",
        lambda: {"platforms": {"douyin": {"auto_publish": True}}},
    )
    resp = await client.post(
        "/api/v1/publish",
        json={"video_task_id": task_id, "platforms": ["douyin"], "title": "自动发布", "hashtags": []},
        headers=headers,
    )
    assert resp.status_code == 409
    assert "请先绑定" in resp.json()["detail"]
