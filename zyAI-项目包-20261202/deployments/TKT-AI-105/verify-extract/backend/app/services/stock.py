from __future__ import annotations

import httpx

from app.config import settings
from app.services.errors import ExternalServiceError, IntegrationNotConfigured


class StockService:
    def _require_config(self) -> None:
        if settings.stock_provider != "pexels" or not settings.stock_api_key:
            raise IntegrationNotConfigured("素材库 API 尚未配置")

    async def get_portrait_image(self, query: str) -> bytes:
        self._require_config()
        headers = {"Authorization": settings.stock_api_key}
        try:
            async with httpx.AsyncClient(timeout=settings.external_http_timeout) as client:
                search = await client.get(
                    f"{settings.stock_base_url.rstrip('/')}/v1/search",
                    headers=headers,
                    params={"query": query, "orientation": "portrait", "per_page": 1},
                )
                search.raise_for_status()
                photos = search.json().get("photos", [])
                if not photos:
                    raise ExternalServiceError(f"素材库没有匹配“{query[:40]}”的竖版图片")
                sources = photos[0].get("src", {})
                image_url = sources.get("portrait") or sources.get("large2x") or sources.get(
                    "original"
                )
                if not image_url:
                    raise ExternalServiceError("素材库响应缺少图片地址")
                image = await client.get(image_url)
                image.raise_for_status()
        except ExternalServiceError:
            raise
        except httpx.HTTPError as exc:
            raise ExternalServiceError("素材库请求失败") from exc
        return image.content


stock_service = StockService()

