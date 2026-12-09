from __future__ import annotations

import asyncio
import time
from typing import Any, AsyncIterator

import httpx

from app.config import settings
from app.services.errors import IntegrationNotConfigured, LexiangAPIError


# access_token 进程级缓存：乐享 token 有效期 2 小时，官方明确要求缓存复用，
# 频繁调用取 token 接口会被 429 拦截。key=app_key → (token, 单调时钟过期时间)。
_TOKEN_CACHE: dict[str, tuple[str, float]] = {}
_TOKEN_LOCK = asyncio.Lock()
# 全局节流：记录上次请求的单调时钟时间，保证任意两次请求间隔 ≥ lexiang_min_interval。
_LAST_REQUEST_AT: list[float] = [0.0]
_REQUEST_THROTTLE_LOCK = asyncio.Lock()

TOKEN_EARLY_REFRESH_SECONDS = 600
DOWNLOAD_MAX_BYTES = 20 * 1024 * 1024
MAX_WALK_NODES = 20_000


def _as_utc_naive_iso(value: str) -> Any:
    # 乐享 updated_at 为 ISO8601 字符串，解析失败时返回 None（视为已变更，保守重同步）。
    from datetime import datetime

    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None
    return parsed


class LexiangClient:
    def __init__(
        self,
        *,
        app_key: str,
        app_secret: str,
        base_url: str,
        staff_id: str = "system-bot",
        team_id: str = "",
        page_size: int = 100,
        timeout: float = 30.0,
    ) -> None:
        self.app_key = app_key
        self.app_secret = app_secret
        self.base_url = base_url.rstrip("/")
        self.staff_id = staff_id
        self.team_id = team_id
        self.page_size = page_size
        self.timeout = timeout
        # 复用同一 httpx 连接池：批量同步时避免每请求重建 TLS 握手（跨境/弱网下开销显著）
        self._http: httpx.AsyncClient | None = None

    def _client(self) -> httpx.AsyncClient:
        if self._http is None or self._http.is_closed:
            self._http = httpx.AsyncClient(timeout=self.timeout, follow_redirects=True)
        return self._http

    async def aclose(self) -> None:
        if self._http is not None and not self._http.is_closed:
            await self._http.aclose()

    # ------------------------------------------------------------------ token

    async def _fetch_token(self, client: httpx.AsyncClient) -> tuple[str, float]:
        try:
            response = await client.post(
                f"{self.base_url}/token",
                data={
                    "grant_type": "client_credentials",
                    "app_key": self.app_key,
                    "app_secret": self.app_secret,
                },
            )
        except httpx.HTTPError as exc:
            raise LexiangAPIError("乐享鉴权请求失败") from exc
        if response.status_code == 429:
            raise LexiangAPIError("乐享鉴权请求过于频繁，请稍后重试", status_code=429)
        if response.status_code >= 400:
            raise LexiangAPIError(
                f"乐享鉴权失败（HTTP {response.status_code}）：{response.text[:200]}",
                status_code=response.status_code,
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise LexiangAPIError("乐享鉴权响应不是合法 JSON") from exc
        token = str(payload.get("access_token", ""))
        expires_in = int(payload.get("expires_in") or 0)
        if not token or expires_in <= 0:
            raise LexiangAPIError("乐享鉴权响应缺少 access_token/expires_in")
        return token, time.monotonic() + max(expires_in - TOKEN_EARLY_REFRESH_SECONDS, 60)

    async def get_access_token(self, *, force_refresh: bool = False) -> str:
        async with _TOKEN_LOCK:
            cached = _TOKEN_CACHE.get(self.app_key)
            if not force_refresh and cached and cached[1] > time.monotonic():
                return cached[0]
            token, expires_at = await self._fetch_token(self._client())
            _TOKEN_CACHE[self.app_key] = (token, expires_at)
            return token

    # ---------------------------------------------------------------- request

    async def _throttle(self) -> None:
        interval = settings.lexiang_min_interval
        if interval <= 0:
            return
        async with _REQUEST_THROTTLE_LOCK:
            wait = _LAST_REQUEST_AT[0] + interval - time.monotonic()
            if wait > 0:
                await asyncio.sleep(wait)
            _LAST_REQUEST_AT[0] = time.monotonic()

    async def _request(
        self,
        client: httpx.AsyncClient,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        allow_refresh: bool = True,
    ) -> httpx.Response:
        await self._throttle()
        token = await self.get_access_token()
        headers = {
            "Authorization": f"Bearer {token}",
            "x-staff-id": self.staff_id,
        }
        url = f"{self.base_url}{path}"
        backoff = 1.0
        for attempt in range(4):
            try:
                response = await client.request(
                    method, url, params=params, json=json_body, headers=headers
                )
            except httpx.HTTPError as exc:
                if attempt >= 3:
                    raise LexiangAPIError("乐享接口网络请求失败") from exc
                await asyncio.sleep(backoff)
                backoff *= 2
                continue
            if response.status_code == 401 and allow_refresh:
                # token 失效：清缓存重取一次并重试（恰好一次，避免循环）
                _TOKEN_CACHE.pop(self.app_key, None)
                return await self._request(
                    client,
                    method,
                    path,
                    params=params,
                    json_body=json_body,
                    allow_refresh=False,
                )
            if response.status_code == 429 or response.status_code >= 500:
                if attempt >= 3:
                    raise LexiangAPIError(
                        f"乐享接口暂不可用（HTTP {response.status_code}）",
                        status_code=response.status_code,
                    )
                retry_after = response.headers.get("Retry-After")
                try:
                    delay = float(retry_after) if retry_after else backoff
                except ValueError:
                    delay = backoff
                await asyncio.sleep(min(delay, 30.0))
                backoff *= 2
                continue
            if response.status_code == 403:
                raise LexiangAPIError(
                    "乐享接口权限不足：请检查 AppKey 的接口权限与知识授权范围（含可信 IP）",
                    status_code=403,
                )
            return response
        raise LexiangAPIError("乐享接口重试耗尽")

    async def _json(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        response = await self._request(
            self._client(), method, path, params=params, json_body=json_body
        )
        if response.status_code >= 400:
            raise LexiangAPIError(
                f"乐享接口调用失败（HTTP {response.status_code}）：{response.text[:200]}",
                status_code=response.status_code,
            )
        if response.status_code == 204 or not response.content:
            return {}
        try:
            payload = response.json()
        except ValueError as exc:
            raise LexiangAPIError("乐享接口响应不是合法 JSON") from exc
        if not isinstance(payload, dict):
            raise LexiangAPIError("乐享接口响应结构异常")
        return payload

    # ------------------------------------------------------------- resources

    async def get_space(self, space_id: str) -> dict[str, Any]:
        """知识库详情。team_id 未配置时用这个直连校验空间存在性（列表接口强制要 team_id）。"""
        return await self._json("GET", f"/v1/kb/spaces/{space_id}")

    async def list_spaces(self) -> list[dict[str, Any]]:
        """获取团队下知识库列表。team_id 是否必填需以真实凭证实测（官方文档未写死）。"""
        spaces: list[dict[str, Any]] = []
        page_token = ""
        while True:
            params: dict[str, Any] = {"limit": self.page_size}
            if self.team_id:
                params["team_id"] = self.team_id
            if page_token:
                params["page_token"] = page_token
            payload = await self._json("GET", "/v1/kb/spaces", params=params)
            spaces.extend(payload.get("data") or [])
            page_token = str((payload.get("meta") or {}).get("page_token") or "")
            if not page_token:
                return spaces

    async def iter_entries(
        self, space_id: str, *, parent_id: str | None = None
    ) -> AsyncIterator[dict[str, Any]]:
        """按 page_token 游标逐页产出某父节点下的直接子节点。"""
        page_token = ""
        pages = 0
        while True:
            pages += 1
            if pages > 200:  # 防御乐享游标异常导致无限翻页
                return
            params: dict[str, Any] = {"space_id": space_id, "limit": self.page_size}
            if parent_id:
                params["parent_id"] = parent_id
            if page_token:
                params["page_token"] = page_token
            payload = await self._json("GET", "/v1/kb/entries", params=params)
            for item in payload.get("data") or []:
                yield item
            page_token = str((payload.get("meta") or {}).get("page_token") or "")
            if not page_token:
                return

    async def walk_space(self, space_id: str) -> list[dict[str, Any]]:
        """BFS 递归遍历文件夹，返回全部非 folder 节点（附 path 路径链），保序去重。"""
        results: list[dict[str, Any]] = []
        visited_parents: set[str] = set()
        # (parent_id, path_prefix)；None 表示知识库根目录
        queue: list[tuple[str | None, str]] = [(None, "")]
        while queue:
            parent_id, prefix = queue.pop(0)
            if parent_id in visited_parents:
                continue
            visited_parents.add(parent_id)
            async for entry in self.iter_entries(space_id, parent_id=parent_id):
                attributes = entry.get("attributes") or {}
                name = str(attributes.get("name") or "未命名")
                path = f"{prefix}/{name}" if prefix else name
                entry_type = str(attributes.get("entry_type") or "")
                if entry_type == "folder":
                    child_id = str(entry.get("id") or "")
                    if child_id and attributes.get("has_children"):
                        queue.append((child_id, path))
                    continue
                results.append(
                    {
                        "entry_id": str(entry.get("id") or ""),
                        "name": name,
                        "path": path,
                        "entry_type": entry_type,
                        "updated_at": _as_utc_naive_iso(str(attributes.get("updated_at") or "")),
                        "raw": entry,
                    }
                )
                if len(results) >= MAX_WALK_NODES:
                    return results
        return results

    async def get_entry(self, entry_id: str) -> dict[str, Any]:
        return await self._json("GET", f"/v1/kb/entries/{entry_id}")

    async def get_page_content(self, entry_id: str) -> dict[str, Any]:
        """获取线上文档（entry_type=page）HTML 正文。"""
        return await self._json(
            "GET", f"/v1/kb/entries/{entry_id}/content", params={"content_type": "html"}
        )

    async def download(self, url: str) -> bytes:
        """下载 60 分钟有效临时链接（file 详情 links.download / 附件），≤20MB。"""
        if not url.startswith(("http://", "https://")):
            raise LexiangAPIError("乐享下载链接无效")
        await self._throttle()
        response = await self._client().get(url)
        if response.status_code >= 400:
            raise LexiangAPIError(
                f"乐享文件下载失败（HTTP {response.status_code}）",
                status_code=response.status_code,
            )
        if len(response.content) > DOWNLOAD_MAX_BYTES:
            raise LexiangAPIError("乐享文件超过 20MB 下载上限")
        return response.content


def get_lexiang_client() -> LexiangClient:
    if not settings.lexiang_configured:
        raise IntegrationNotConfigured("乐享 AppKey/AppSecret 未配置")
    return LexiangClient(
        app_key=settings.lexiang_app_key,
        app_secret=settings.lexiang_app_secret,
        base_url=settings.lexiang_api_base,
        staff_id=settings.lexiang_staff_id or "system-bot",
        team_id=settings.lexiang_team_id,
        page_size=settings.lexiang_page_size,
        timeout=float(settings.external_http_timeout),
    )
