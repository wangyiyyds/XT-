import pytest

from app.config import settings
from app.services import lexiang as lexiang_module
from app.services.errors import IntegrationNotConfigured, LexiangAPIError
from app.services.lexiang import _TOKEN_CACHE, LexiangClient, get_lexiang_client


class FakeResponse:
    def __init__(self, status_code=200, payload=None, headers=None, text=None):
        self.status_code = status_code
        self._payload = payload if payload is not None else {}
        self.headers = headers or {}
        self.content = b"x"
        self.text = text if text is not None else str(self._payload)

    def json(self):
        return self._payload


def make_client() -> LexiangClient:
    return LexiangClient(
        app_key="test-key",
        app_secret="test-secret",
        base_url="http://lexiang.test/cgi-bin",
        staff_id="system-bot",
        team_id="",
        page_size=100,
        timeout=1,
    )


@pytest.fixture(autouse=True)
def _clean_state(monkeypatch):
    _TOKEN_CACHE.clear()
    monkeypatch.setattr(settings, "lexiang_min_interval", 0)
    yield
    _TOKEN_CACHE.clear()


@pytest.fixture
def patch_sleep(monkeypatch):
    delays: list[float] = []

    async def fake_sleep(seconds):
        delays.append(seconds)

    monkeypatch.setattr(lexiang_module.asyncio, "sleep", fake_sleep)
    return delays


def install_fake_transport(monkeypatch, handler):
    calls: list[dict] = []

    class FakeAsyncClient:
        is_closed = False
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def post(self, url, data=None, json=None, headers=None):
            calls.append({"method": "POST", "url": url, "data": data})
            return handler("POST", url, data)

        async def request(self, method, url, params=None, json=None, headers=None):
            calls.append({"method": method, "url": url, "headers": headers or {}})
            return handler(method, url, params, headers=headers)

        async def get(self, url, **kwargs):
            calls.append({"method": "GET", "url": url})
            return handler("GET", url, kwargs)

    monkeypatch.setattr(lexiang_module.httpx, "AsyncClient", FakeAsyncClient)
    return calls


async def test_token_cached_until_expiry(monkeypatch):
    token_calls = {"count": 0}

    def handler(method, url, payload=None, headers=None):
        if url.endswith("/token"):
            token_calls["count"] += 1
            return FakeResponse(
                200, {"access_token": f"T{token_calls['count']}", "expires_in": 7200, "token_type": "Bearer"}
            )
        return FakeResponse(200, {"data": [], "meta": {"page_token": ""}})

    install_fake_transport(monkeypatch, handler)
    client = make_client()
    first = await client.get_access_token()
    second = await client.get_access_token()
    assert first == second == "T1"
    assert token_calls["count"] == 1


async def test_force_refresh_fetches_new_token(monkeypatch):
    token_calls = {"count": 0}

    def handler(method, url, payload=None, headers=None):
        if url.endswith("/token"):
            token_calls["count"] += 1
            return FakeResponse(
                200, {"access_token": f"T{token_calls['count']}", "expires_in": 7200}
            )
        return FakeResponse(200, {"data": [], "meta": {}})

    install_fake_transport(monkeypatch, handler)
    client = make_client()
    assert await client.get_access_token() == "T1"
    assert await client.get_access_token(force_refresh=True) == "T2"
    assert token_calls["count"] == 2


async def test_401_retries_once_with_new_token(monkeypatch):
    state = {"token": 0, "data": 0}

    def handler(method, url, payload=None, headers=None):
        if url.endswith("/token"):
            state["token"] += 1
            return FakeResponse(200, {"access_token": f"T{state['token']}", "expires_in": 7200})
        state["data"] += 1
        auth = (headers or {}).get("Authorization", "")
        if auth == "Bearer T1":
            return FakeResponse(401, {"detail": "invalid token"})
        return FakeResponse(200, {"data": [{"id": "s1", "attributes": {"name": "库"}}], "meta": {"page_token": ""}})

    install_fake_transport(monkeypatch, handler)
    client = make_client()
    spaces = await client.list_spaces()
    assert spaces[0]["id"] == "s1"
    assert state["token"] == 2  # 恰好重取一次
    assert state["data"] == 2


async def test_429_backoff_then_success(monkeypatch, patch_sleep):
    attempts = {"count": 0}

    def handler(method, url, payload=None, headers=None):
        if url.endswith("/token"):
            return FakeResponse(200, {"access_token": "T", "expires_in": 7200})
        attempts["count"] += 1
        if attempts["count"] == 1:
            return FakeResponse(429, {"detail": "rate limited"}, headers={"Retry-After": "2"})
        return FakeResponse(200, {"data": [], "meta": {}})

    install_fake_transport(monkeypatch, handler)
    client = make_client()
    spaces = await client.list_spaces()
    assert spaces == []
    assert 2.0 in patch_sleep  # 尊重 Retry-After


async def test_exhausted_429_raises_lexiang_api_error(monkeypatch, patch_sleep):
    def handler(method, url, payload=None, headers=None):
        if url.endswith("/token"):
            return FakeResponse(200, {"access_token": "T", "expires_in": 7200})
        return FakeResponse(429, {"detail": "rate limited"})

    install_fake_transport(monkeypatch, handler)
    client = make_client()
    with pytest.raises(LexiangAPIError):
        await client.list_spaces()


async def test_page_token_loop_terminates(monkeypatch):
    pages = [
        {"data": [{"id": "a", "attributes": {"entry_type": "page"}}], "meta": {"page_token": "P2"}},
        {"data": [{"id": "b", "attributes": {"entry_type": "page"}}], "meta": {"page_token": ""}},
    ]

    def handler(method, url, payload=None, headers=None):
        if url.endswith("/token"):
            return FakeResponse(200, {"access_token": "T", "expires_in": 7200})
        page_token = (payload or {}).get("page_token", "")
        return FakeResponse(200, pages[1] if page_token == "P2" else pages[0])

    install_fake_transport(monkeypatch, handler)
    client = make_client()
    entries = [entry async for entry in client.iter_entries("space-1")]
    assert [entry["id"] for entry in entries] == ["a", "b"]


async def test_walk_space_recurses_folders_and_skips_them(monkeypatch):
    tree = {
        "": [
            {"id": "folder-1", "attributes": {"name": "子目录", "entry_type": "folder", "has_children": True}},
            {"id": "page-root", "attributes": {"name": "根文档", "entry_type": "page", "updated_at": "2026-01-02T03:04:05Z"}},
        ],
        "folder-1": [
            {"id": "file-1", "attributes": {"name": "手册.pdf", "entry_type": "file", "has_children": False}},
            {"id": "video-1", "attributes": {"name": "宣传片", "entry_type": "video"}},
        ],
    }

    def handler(method, url, params=None, headers=None):
        if url.endswith("/token"):
            return FakeResponse(200, {"access_token": "T", "expires_in": 7200})
        parent_id = (params or {}).get("parent_id", "")
        return FakeResponse(200, {"data": tree.get(parent_id, []), "meta": {"page_token": ""}})

    calls = install_fake_transport(monkeypatch, handler)
    client = make_client()
    nodes = await client.walk_space("space-1")
    ids = [node["entry_id"] for node in nodes]
    assert ids == ["page-root", "file-1", "video-1"]  # folder 本身不返回
    paths = {node["entry_id"]: node["path"] for node in nodes}
    assert paths["file-1"] == "子目录/手册.pdf"
    assert paths["page-root"] == "根文档"


async def test_download_rejects_oversize(monkeypatch):
    def handler(method, url, payload=None, headers=None):
        if url.endswith("/token"):
            return FakeResponse(200, {"access_token": "T", "expires_in": 7200})
        return FakeResponse(200, {}, text=None)

    class BigResponse(FakeResponse):
        def __init__(self):
            super().__init__(200)
            self.content = b"x" * (lexiang_module.DOWNLOAD_MAX_BYTES + 1)

    class FakeAsyncClient:
        is_closed = False
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def get(self, url, **kwargs):
            return BigResponse()

    monkeypatch.setattr(lexiang_module.httpx, "AsyncClient", FakeAsyncClient)
    client = make_client()
    with pytest.raises(LexiangAPIError):
        await client.download("http://files.test/big.pdf")


async def test_unconfigured_raises_integration_error(monkeypatch):
    monkeypatch.setattr(settings, "lexiang_app_key", "")
    monkeypatch.setattr(settings, "lexiang_app_secret", "")
    with pytest.raises(IntegrationNotConfigured):
        get_lexiang_client()
