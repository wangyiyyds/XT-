import base64
import json

import pytest

from app.config import settings
from app.services import volc_tts as volc_tts_module
from app.services.errors import ExternalServiceError, IntegrationNotConfigured


class FakeStreamResponse:
    def __init__(self, lines, status_code=200):
        self._lines = lines
        self.status_code = status_code

    async def aiter_lines(self):
        for line in self._lines:
            yield line

    async def aread(self):
        return b"read-error"

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


class FakeClient:
    lines: list = []
    status = 200
    last: dict = {}

    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def stream(self, method, url, headers=None, json=None):
        FakeClient.last = {"url": url, "headers": headers, "json": json}
        return FakeStreamResponse(FakeClient.lines, FakeClient.status)


def install(monkeypatch, lines, status_code=200):
    FakeClient.lines = lines
    FakeClient.status = status_code
    monkeypatch.setattr(volc_tts_module.httpx, "AsyncClient", FakeClient)


async def test_missing_key_raises(monkeypatch):
    monkeypatch.setattr(settings, "volc_tts_api_key", "")
    with pytest.raises(IntegrationNotConfigured):
        await volc_tts_module.synthesize("你好")


async def test_aggregates_base64_chunks(monkeypatch):
    monkeypatch.setattr(settings, "volc_tts_api_key", "K")
    monkeypatch.setattr(settings, "volc_tts_speaker", "sp-x")
    chunk_a = base64.b64encode(b"aaa").decode()
    chunk_b = base64.b64encode(b"bbb").decode()
    install(
        monkeypatch,
        [
            json.dumps({"header": {"code": 0}, "data": chunk_a}),
            json.dumps({"header": {"code": 0}, "data": chunk_b}),
        ],
    )
    audio = await volc_tts_module.synthesize("测试文本")
    assert audio == b"aaabbb"
    assert FakeClient.last["headers"]["X-Api-Key"] == "K"
    assert FakeClient.last["headers"]["X-Api-Resource-Id"] == settings.volc_tts_resource_id
    assert FakeClient.last["json"]["req_params"]["speaker"] == "sp-x"
    assert FakeClient.last["json"]["req_params"]["audio_params"]["format"] == "mp3"


async def test_error_response_raises(monkeypatch):
    monkeypatch.setattr(settings, "volc_tts_api_key", "K")
    install(
        monkeypatch,
        [json.dumps({"header": {"code": 45000003, "message": "音色不存在"}})],
    )
    with pytest.raises(ExternalServiceError, match="音色不存在"):
        await volc_tts_module.synthesize("测试")


async def test_empty_audio_raises(monkeypatch):
    monkeypatch.setattr(settings, "volc_tts_api_key", "K")
    install(monkeypatch, ["", "not-json"])
    with pytest.raises(ExternalServiceError, match="未返回音频"):
        await volc_tts_module.synthesize("测试")


async def test_http_error_raises(monkeypatch):
    monkeypatch.setattr(settings, "volc_tts_api_key", "K")
    install(monkeypatch, [json.dumps({"header": {"code": 0}})], status_code=401)
    with pytest.raises(ExternalServiceError, match="HTTP 401"):
        await volc_tts_module.synthesize("测试")
