"""火山引擎智能视觉服务·数字人视频合成。

接口（工单确认的权威口径，2026-12-05）：
- OmniHuman 1.5：Action=CVSubmitTask / CVGetResult，
  req_key=jimeng_realman_avatar_picture_omni_v15，image_url 为字符串
- OmniHuman 2.0：Action=CVSync2AsyncSubmitTask / CVSync2AsyncGetResult，
  req_key=realman_avatar_picture_omni20_cvtob，image_url 为数组
- 克隆形象离线合成：Action=CVSubmitTask / CVGetResult，
  req_key=realman_avatar_creation_task + resource_id
Version 固定 2022-08-31；签名 Region=cn-north-1；签名 **Service=cv**
（注意：不是 URL 里的 visual！签错 service 网关会直接 404 ServiceNotFound:
This service[visual] not found，与是否开通服务无关——踩过此坑）。
"""
from __future__ import annotations

import json
from typing import Any
from urllib.parse import urlsplit

import httpx

from app.config import settings
from app.services.errors import ExternalServiceError, IntegrationNotConfigured
from app.services.volc_sign import sign_request


API_VERSION = "2022-08-31"
# 签名服务名固定 cv（工单确认），与 URL 域名 visual.volcengineapi.com 无关
SIGN_SERVICE = "cv"
AVATAR_REQ_KEY = "realman_avatar_creation_task"
OMNI15_REQ_KEY = "jimeng_realman_avatar_picture_omni_v15"
OMNI20_REQ_KEY = "realman_avatar_picture_omni20_cvtob"


class VolcNetworkError(ExternalServiceError):
    """网络层失败（请求可能已送达），提交场景必须按"结果未知"处理，禁止自动重放。"""


def _require_configured() -> None:
    if not settings.volc_avatar_configured:
        raise IntegrationNotConfigured(
            "火山数字人尚未配置 VOLC_ACCESS_KEY / VOLC_SECRET_KEY"
        )


def requires_image(req_key: str | None = None) -> bool:
    """当前 req_key 是否走"形象图片 + 音频"路线（OmniHuman）。克隆形象路线走 resource_id，不需要。"""
    return bool(_route(req_key or settings.volc_avatar_req_key or AVATAR_REQ_KEY)[2])


def audio_max_seconds(req_key: str | None = None) -> int | None:
    """各路线口播音频时长上限（秒）；None=未知不设防。

    1.5 实测火山算法报 invalid audio length[min:0][max:65]；2.0 官方 ≤300s。
    提交前预检可省掉一次注定失败的远程排队调用。
    """
    key = req_key or settings.volc_avatar_req_key or AVATAR_REQ_KEY
    if key == OMNI20_REQ_KEY or key.endswith("_cvtob") or "omni20" in key:
        return 300
    if key == OMNI15_REQ_KEY or "omni" in key:
        return 65
    return None


def _route(req_key: str) -> tuple[str, str, str]:
    """返回 (提交 Action, 查询 Action, 图片字段名)。

    工单 2026-12-05 确认的权威口径：OmniHuman 2.0 图片字段是 **image_urls**
    （复数、数组，传 1 张），音频字段 audio_url（单字符串）。写成单数 image_url
    服务端读不到图片，任务会以 algo_msg="no image" 业务失败——踩过大坑，勿再改回。
    """
    if req_key == OMNI20_REQ_KEY or req_key.endswith("_cvtob"):
        return "CVSync2AsyncSubmitTask", "CVSync2AsyncGetResult", "image_urls"
    if req_key == OMNI15_REQ_KEY or "omni" in req_key:
        return "CVSubmitTask", "CVGetResult", "image_url"
    return "CVSubmitTask", "CVGetResult", ""


def _extract_error(payload: dict[str, Any]) -> str:
    meta = payload.get("ResponseMetadata") or {}
    error = meta.get("Error") or {}
    if error:
        code = error.get("Code")
        message = error.get("Message") or error.get("CodeMsg") or ""
        return f"火山接口错误（{code}）：{message}"[:500]
    return str(payload.get("message") or payload)[:500]


async def _call(action: str, body: dict[str, Any]) -> dict[str, Any]:
    _require_configured()
    base = urlsplit(settings.volc_visual_base_url.rstrip("/"))
    host = base.hostname or "visual.volcengineapi.com"
    path = base.path or "/"
    query = {"Action": action, "Version": API_VERSION}
    payload_bytes = json.dumps(body, ensure_ascii=False).encode("utf-8")
    headers = sign_request(
        method="POST",
        host=host,
        path=path,
        query=query,
        body=payload_bytes,
        access_key=settings.volc_access_key,
        secret_key=settings.volc_secret_key,
        region=settings.volc_region,
        service=SIGN_SERVICE,
    )
    url = f"{base.scheme or 'https'}://{host}{path}"
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(min(settings.external_http_timeout, 60)),
            follow_redirects=False,
        ) as client:
            response = await client.post(url, params=query, headers=headers, content=payload_bytes)
    except httpx.RequestError as exc:
        raise VolcNetworkError("火山数字人接口网络请求失败") from exc
    try:
        data = response.json()
    except ValueError as exc:
        raise ExternalServiceError(
            f"火山数字人接口响应无法解析（HTTP {response.status_code}）"
        ) from exc
    if response.status_code >= 400 or (data.get("ResponseMetadata") or {}).get("Error"):
        raise ExternalServiceError(_extract_error(data) or f"HTTP {response.status_code}")
    return data


async def submit_avatar_task(
    audio_url: str, resource_id: str | None = None, image_url: str | None = None
) -> str:
    """提交数字人视频合成任务，返回 task_id（不暴露媒体地址到日志）。"""
    if not audio_url.startswith(("http://", "https://")):
        raise ExternalServiceError("数字人音频地址必须是 http(s) 公网 URL")
    req_key = settings.volc_avatar_req_key or AVATAR_REQ_KEY
    submit_action, _, image_field = _route(req_key)
    body: dict = {"req_key": req_key, "audio_url": audio_url}
    if image_field:
        effective_image = image_url or settings.volc_avatar_image_url
        if not effective_image:
            raise ExternalServiceError(
                "OmniHuman 路线需要形象图片：请在 .env 配置 VOLC_AVATAR_IMAGE_URL"
                "（真人照片的公网 URL），或切换 VOLC_AVATAR_REQ_KEY 到克隆形象路线"
            )
        # 2.0 要求 image_urls 数组、1.5 要求 image_url 字符串——差异由 _route 决定
        body[image_field] = [effective_image] if image_field.endswith("s") else effective_image
    else:
        body["resource_id"] = resource_id or settings.volc_avatar_resource_id
    data = await _call(submit_action, body)
    result = data.get("Result") or data.get("data") or {}
    task_id = str(result.get("task_id") or "")
    if not task_id:
        raise ExternalServiceError("火山数字人提交响应缺少 task_id")
    return task_id


async def get_task_result(task_id: str) -> dict[str, Any]:
    """查询任务结果原始 JSON（查询同样携带 req_key，Action 按路线区分）。"""
    req_key = settings.volc_avatar_req_key or AVATAR_REQ_KEY
    _, get_action, image_field = _route(req_key)
    body: dict[str, Any] = {"task_id": task_id}
    if image_field:
        body["req_key"] = req_key
    data = await _call(get_action, body)
    return data.get("Result") or data.get("data") or data
