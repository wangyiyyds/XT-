from __future__ import annotations

import base64
from pathlib import Path

import httpx
import pytest

from app.config import settings
from app.services.ai_video import AIVideoService
from app.services.errors import ExternalServiceError
from app.services.video_quotes import create_video_quote, verify_video_quote


async def _noop_progress(_: int) -> None:
    return None


async def test_seedance_create_uses_official_task_shape(monkeypatch) -> None:
    service = AIVideoService()
    captured: dict = {}
    states: list[dict] = []
    monkeypatch.setattr(settings, "seedance_api_key", "ark-key")
    monkeypatch.setattr(settings, "seedance_base_url", "https://ark.example/api/v3")

    async def fake_create(url: str, **kwargs):
        captured.update(url=url, **kwargs)
        return {"id": "seedance-task-1"}

    async def fake_poll(url: str, **_):
        captured["poll_url"] = url
        return {"status": "succeeded", "content": {"video_url": "https://cdn.test/a.mp4"}}

    async def save_state(changes: dict) -> None:
        states.append(changes)

    monkeypatch.setattr(service, "_post_create", fake_create)
    monkeypatch.setattr(service, "_poll_json", fake_poll)
    url, _ = await service._seedance(
        "品牌短片",
        "9:16",
        10,
        {},
        _noop_progress,
        save_state,
    )

    assert captured["url"] == "https://ark.example/api/v3/contents/generations/tasks"
    assert captured["payload"]["model"] == settings.seedance_model
    assert captured["payload"]["ratio"] == "9:16"
    assert captured["payload"]["duration"] == 10
    assert captured["poll_url"].endswith("/contents/generations/tasks/seedance-task-1")
    assert states[-1]["provider_task_id"] == "seedance-task-1"
    assert url == "https://cdn.test/a.mp4"


async def test_happyhorse_resume_does_not_create_second_paid_task(monkeypatch) -> None:
    service = AIVideoService()
    monkeypatch.setattr(settings, "happyhorse_api_key", "dashscope-key")
    called = {"create": False}

    async def forbidden_create(*_, **__):
        called["create"] = True
        raise AssertionError("恢复已有任务时不得再次创建")

    async def fake_poll(url: str, **_):
        assert url.endswith("/tasks/happyhorse-task-1")
        return {
            "output": {
                "task_status": "SUCCEEDED",
                "video_url": "https://cdn.test/happyhorse.mp4",
            }
        }

    async def save_state(_: dict) -> None:
        return None

    monkeypatch.setattr(service, "_post_create", forbidden_create)
    monkeypatch.setattr(service, "_poll_json", fake_poll)
    url, _ = await service._happyhorse(
        "产品短片",
        "16:9",
        5,
        {"provider_task_id": "happyhorse-task-1"},
        _noop_progress,
        save_state,
    )

    assert called["create"] is False
    assert url == "https://cdn.test/happyhorse.mp4"


async def test_gemini_create_is_single_turn_stateless_and_saves_id(
    monkeypatch, tmp_path: Path
) -> None:
    service = AIVideoService()
    states: list[dict] = []
    captured: dict = {}
    monkeypatch.setattr(settings, "gemini_api_key", "gemini-key")
    video_data = base64.b64encode(b"\x00\x00\x00\x18ftypisom").decode()

    async def fake_create(url: str, **kwargs):
        captured.update(url=url, **kwargs)
        return {
            "id": "interaction-1",
            "steps": [
                {
                    "type": "model_output",
                    "content": [{"type": "video", "data": video_data}],
                }
            ],
        }

    async def save_state(changes: dict) -> None:
        states.append(changes)

    monkeypatch.setattr(service, "_post_create", fake_create)
    destination = tmp_path / "gemini.mp4"
    result = await service._gemini(
        "生成 5 秒短片",
        "9:16",
        {},
        destination,
        save_state,
    )

    assert captured["url"].endswith("/interactions")
    assert captured["payload"]["model"] == "gemini-omni-flash-preview"
    assert captured["payload"]["response_format"]["delivery"] == "uri"
    assert captured["payload"]["store"] is False
    assert states[-1]["provider_task_id"] == "interaction-1"
    assert result == destination


async def test_unknown_create_outcome_is_not_replayed(monkeypatch) -> None:
    service = AIVideoService()
    states: list[dict] = []

    class BrokenClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

        async def post(self, *_args, **_kwargs):
            request = httpx.Request("POST", "https://provider.test/tasks")
            raise httpx.ConnectError("connection lost", request=request)

    async def save_state(changes: dict) -> None:
        states.append(changes)

    monkeypatch.setattr("app.services.ai_video.httpx.AsyncClient", lambda **_: BrokenClient())
    with pytest.raises(ExternalServiceError, match="不会自动重试"):
        await service._post_create(
            "https://provider.test/tasks",
            headers={"Authorization": "Bearer secret"},
            payload={"model": "paid-model"},
            on_state=save_state,
        )
    assert states[-1]["provider_state"] == "create_outcome_unknown"


def test_paid_quote_is_server_signed_and_parameter_bound(monkeypatch) -> None:
    monkeypatch.setattr(settings, "happyhorse_cny_per_second", 0.9)
    quote = create_video_quote(
        agent_id=7,
        provider="happyhorse",
        model="happyhorse-1.1-t2v",
        aspect_ratio="9:16",
        duration=5,
    )
    assert quote["amount_minor"] == 450
    assert quote["currency"] == "CNY"
    assert quote["quote_token"]
    verified = verify_video_quote(
        quote["quote_token"],
        agent_id=7,
        provider="happyhorse",
        model="happyhorse-1.1-t2v",
        aspect_ratio="9:16",
        duration=5,
    )
    assert verified["jti"] == quote["quote_id"]
    with pytest.raises(ValueError, match="不一致"):
        verify_video_quote(
            quote["quote_token"],
            agent_id=7,
            provider="happyhorse",
            model="happyhorse-1.1-t2v",
            aspect_ratio="16:9",
            duration=5,
        )


def test_unknown_seedance_price_cannot_issue_paid_quote(monkeypatch) -> None:
    monkeypatch.setattr(settings, "seedance_cny_per_second", None)
    quote = create_video_quote(
        agent_id=7,
        provider="seedance_2",
        model="doubao-seedance-2-0-260128",
        aspect_ratio="9:16",
        duration=5,
    )
    assert quote["amount_minor"] is None
    assert quote["quote_token"] is None
