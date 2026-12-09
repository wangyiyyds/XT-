import pytest

from app.config import settings
from app.services import embeddings as embeddings_module
from app.services.embeddings import (
    DashScopeEmbeddingProvider,
    MockEmbeddingProvider,
    embed_texts,
    get_embedding_provider,
    reset_embedding_provider,
)
from app.services.errors import ExternalServiceError, IntegrationNotConfigured


class FakeResponse:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload or {}
        self.text = text

    def json(self):
        return self._payload


@pytest.fixture(autouse=True)
def _reset_provider():
    reset_embedding_provider()
    yield
    reset_embedding_provider()


def install_fake_client(monkeypatch, responder):
    requests: list[dict] = []

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def post(self, url, json=None, headers=None):
            requests.append({"url": url, "body": json})
            return responder(json)

    monkeypatch.setattr(embeddings_module.httpx, "AsyncClient", FakeAsyncClient)
    return requests


@pytest.fixture
def no_sleep(monkeypatch):
    async def fake_sleep(seconds):
        return None

    monkeypatch.setattr(embeddings_module.asyncio, "sleep", fake_sleep)


def ok_response(body):
    n = len(body["input"])
    return FakeResponse(
        200,
        {
            "data": [
                {"index": i, "embedding": [0.5] * settings.embedding_dimensions}
                for i in range(n)
            ]
        },
    )


async def test_dashscope_batches_capped_at_ten(monkeypatch, no_sleep):
    requests = install_fake_client(monkeypatch, ok_response)
    monkeypatch.setattr(settings, "llm_api_key", "k")
    provider = DashScopeEmbeddingProvider()
    vectors = await provider.embed([f"文本{i}" for i in range(25)])
    assert len(vectors) == 25
    assert [len(r["body"]["input"]) for r in requests] == [10, 10, 5]
    assert requests[0]["url"].endswith("/embeddings")
    assert requests[0]["body"]["model"] == settings.embedding_model


async def test_mock_provider_deterministic_and_normalized():
    provider = MockEmbeddingProvider(dimensions=64)
    first = await provider.embed(["同样的内容"])
    second = await provider.embed(["同样的内容"])
    third = await provider.embed(["不同的内容"])
    assert first == second
    assert first != third
    assert len(first[0]) == 64
    assert abs(sum(value * value for value in first[0]) - 1.0) < 1e-6


async def test_text_type_rejected_falls_back_to_symmetric(monkeypatch, no_sleep):
    seen_bodies: list[dict] = []

    def responder(body):
        seen_bodies.append(dict(body))
        if "text_type" in body:
            return FakeResponse(400, {"error": "Unknown parameter: text_type"}, text="Unknown parameter: text_type")
        return ok_response(body)

    requests = install_fake_client(monkeypatch, responder)
    monkeypatch.setattr(settings, "llm_api_key", "k")
    provider = DashScopeEmbeddingProvider()
    vectors = await provider.embed(["第一段", "第二段"])
    assert len(vectors) == 2
    assert provider.send_text_type is False
    assert "text_type" in seen_bodies[0]
    assert all("text_type" not in r["body"] for r in requests[1:])


async def test_mismatched_response_raises(monkeypatch, no_sleep):
    def responder(body):
        return FakeResponse(200, {"data": [{"index": 0, "embedding": [0.1]}]})  # 维度/数量都不对

    install_fake_client(monkeypatch, responder)
    monkeypatch.setattr(settings, "llm_api_key", "k")
    provider = DashScopeEmbeddingProvider()
    with pytest.raises(ExternalServiceError):
        await provider.embed(["a", "b"])


async def test_disabled_provider_raises(monkeypatch):
    monkeypatch.setattr(settings, "embedding_provider", "disabled")
    with pytest.raises(IntegrationNotConfigured):
        get_embedding_provider()


async def test_embed_texts_empty_shortcut():
    assert await embed_texts([]) == []
