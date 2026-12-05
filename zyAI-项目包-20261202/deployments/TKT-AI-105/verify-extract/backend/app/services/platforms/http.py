from __future__ import annotations

from typing import Any

import httpx

from app.config import settings
from app.services.errors import ExternalServiceError


async def checked_json(response: httpx.Response, *, success_code: int | None = None) -> dict[str, Any]:
    try:
        response.raise_for_status()
        data = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise ExternalServiceError("平台接口请求失败") from exc

    if success_code is not None:
        code = data.get("result", data.get("data", {}).get("error_code"))
        if code != success_code:
            message = (
                data.get("error_msg")
                or data.get("data", {}).get("description")
                or data.get("message")
                or "平台返回失败"
            )
            raise ExternalServiceError(str(message))
    return data


def client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=settings.external_http_timeout)

