from __future__ import annotations

import asyncio
import hashlib
import math

import httpx

from app.config import settings
from app.services.errors import ExternalServiceError, IntegrationNotConfigured


class EmbeddingError(ExternalServiceError):
    pass


def _normalize(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(value * value for value in vector)) or 1.0
    return [value / norm for value in vector]


class MockEmbeddingProvider:
    """sha256 → 确定性伪向量（已归一化）。供测试与 mock 模式演练向量路径，非语义检索。"""

    def __init__(self, dimensions: int | None = None) -> None:
        self.dimensions = dimensions or settings.embedding_dimensions

    async def embed(self, texts: list[str], *, text_type: str = "document") -> list[list[float]]:
        return [self._vector(text) for text in texts]

    def _vector(self, text: str) -> list[float]:
        seed = hashlib.sha256(text.encode("utf-8")).digest()
        stream = bytearray()
        counter = 0
        while len(stream) < self.dimensions:
            stream.extend(hashlib.sha256(seed + counter.to_bytes(4, "big")).digest())
            counter += 1
        return _normalize([byte / 255.0 for byte in stream[: self.dimensions]])


class DashScopeEmbeddingProvider:
    """阿里云百炼 text-embedding-v4，走 OpenAI 兼容 /embeddings。

    官方硬限制：单次 input 最多 10 条、每条 ≤8192 tokens。
    text_type=document/query 非对称向量化在兼容模式是否透传未证实：
    首次 400 且提示未知参数时永久降级为对称 embedding（send_text_type=False）。
    """

    def __init__(self) -> None:
        self.api_key = settings.embedding_api_key_resolved
        self.base_url = settings.embedding_base_url_resolved
        self.model = settings.embedding_model
        self.dimensions = settings.embedding_dimensions
        self.batch_size = settings.embedding_batch_size
        self.send_text_type = True

    async def embed(self, texts: list[str], *, text_type: str = "document") -> list[list[float]]:
        if not self.api_key:
            raise IntegrationNotConfigured("Embedding API Key 未配置")
        vectors: list[list[float]] = []
        async with httpx.AsyncClient(timeout=settings.external_http_timeout) as client:
            for start in range(0, len(texts), self.batch_size):
                batch = texts[start : start + self.batch_size]
                payload = await self._post_batch(client, batch, text_type)
                data = sorted(
                    payload.get("data") or [],
                    key=lambda item: int(item.get("index", 0)),
                )
                batch_vectors = [
                    [float(value) for value in (item.get("embedding") or [])] for item in data
                ]
                if len(batch_vectors) != len(batch) or any(
                    len(vector) != self.dimensions for vector in batch_vectors
                ):
                    raise EmbeddingError("Embedding 响应数量或维度与请求不符")
                vectors.extend(batch_vectors)
                if start + self.batch_size < len(texts):
                    await asyncio.sleep(0.2)
        return vectors

    async def _post_batch(
        self, client: httpx.AsyncClient, batch: list[str], text_type: str
    ) -> dict:
        body: dict = {"model": self.model, "input": batch, "dimensions": self.dimensions}
        if self.send_text_type:
            body["text_type"] = text_type
        backoff = 1.0
        for attempt in range(4):
            try:
                response = await client.post(
                    f"{self.base_url}/embeddings",
                    json=body,
                    headers={"Authorization": f"Bearer {self.api_key}"},
                )
            except httpx.HTTPError as exc:
                if attempt >= 3:
                    raise EmbeddingError("Embedding 网络请求失败") from exc
                await asyncio.sleep(backoff)
                backoff *= 2
                continue
            if response.status_code == 400 and self.send_text_type and "text_type" in response.text:
                self.send_text_type = False
                body.pop("text_type", None)
                continue
            if response.status_code == 429 or response.status_code >= 500:
                if attempt >= 3:
                    raise EmbeddingError(f"Embedding 服务暂不可用（HTTP {response.status_code}）")
                await asyncio.sleep(backoff)
                backoff *= 2
                continue
            if response.status_code >= 400:
                raise EmbeddingError(
                    f"Embedding 调用失败（HTTP {response.status_code}）：{response.text[:200]}"
                )
            try:
                return response.json()
            except ValueError as exc:
                raise EmbeddingError("Embedding 响应不是合法 JSON") from exc
        raise EmbeddingError("Embedding 重试耗尽")


_PROVIDER: object | None = None


def get_embedding_provider():
    global _PROVIDER
    if settings.embedding_provider == "disabled":
        raise IntegrationNotConfigured("Embedding 已禁用（EMBEDDING_PROVIDER=disabled）")
    if _PROVIDER is None:
        if settings.embedding_provider == "mock":
            _PROVIDER = MockEmbeddingProvider()
        else:
            provider = DashScopeEmbeddingProvider()
            if not provider.api_key:
                raise IntegrationNotConfigured("Embedding API Key 未配置（EMBEDDING_API_KEY 或 LLM_API_KEY）")
            _PROVIDER = provider
    return _PROVIDER


def reset_embedding_provider() -> None:
    global _PROVIDER
    _PROVIDER = None


async def embed_texts(texts: list[str], *, text_type: str = "document") -> list[list[float]]:
    if not texts:
        return []
    return await get_embedding_provider().embed(texts, text_type=text_type)
