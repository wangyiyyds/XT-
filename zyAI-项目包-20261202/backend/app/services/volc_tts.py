"""豆包语音合成大模型（火山引擎）v3 单向流式 HTTP 客户端。

鉴权：X-Api-Key（豆包语音控制台【API Key 管理】获取），
X-Api-Resource-Id 取模型版本（seed-tts-2.0 语音合成大模型 2.0 / seed-icl-2.0 声音复刻）。
响应为逐行 JSON，音频在 data 字段（base64），按序拼接成完整 mp3。
"""
from __future__ import annotations

import base64
import json
import uuid

import httpx

from app.config import settings
from app.services.errors import ExternalServiceError, IntegrationNotConfigured


async def synthesize(text: str, speaker: str | None = None) -> bytes:
    """把一段口播文本合成为 mp3 bytes。"""
    if not settings.volc_tts_api_key:
        raise IntegrationNotConfigured("豆包语音尚未配置 VOLC_TTS_API_KEY")
    if not text.strip():
        raise ExternalServiceError("语音合成文本为空")
    body = {
        "req_params": {
            "text": text,
            "speaker": speaker or settings.volc_tts_speaker,
            "audio_params": {"format": "mp3", "sample_rate": 24000},
        }
    }
    headers = {
        "X-Api-Key": settings.volc_tts_api_key,
        "X-Api-Resource-Id": settings.volc_tts_resource_id,
        "Content-Type": "application/json",
        "X-Api-Request-Id": str(uuid.uuid4()),
    }
    audio = bytearray()
    error_message = ""
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(settings.external_http_timeout, read=120)
        ) as client:
            async with client.stream(
                "POST",
                f"{settings.volc_tts_base_url.rstrip('/')}/api/v3/tts/unidirectional",
                headers=headers,
                json=body,
            ) as response:
                if response.status_code >= 400:
                    raw = await response.aread()
                    raise ExternalServiceError(
                        f"豆包语音合成失败（HTTP {response.status_code}）：{raw[:200].decode('utf-8', 'ignore')}"
                    )
                async for line in response.aiter_lines():
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        payload = json.loads(line)
                    except ValueError:
                        continue
                    header = payload.get("header") or {}
                    code = int(header.get("code") or payload.get("code") or 0)
                    if code not in (0, 20000000):
                        error_message = str(header.get("message") or payload.get("message") or code)
                        continue
                    chunk = payload.get("data") or ""
                    if chunk:
                        try:
                            audio.extend(base64.b64decode(chunk))
                        except Exception as exc:
                            raise ExternalServiceError("豆包语音返回的音频块无法解码") from exc
    except (httpx.HTTPError, ExternalServiceError) as exc:
        if isinstance(exc, ExternalServiceError):
            raise
        raise ExternalServiceError("豆包语音合成网络请求失败") from exc
    if error_message and not audio:
        raise ExternalServiceError(f"豆包语音合成失败：{error_message[:200]}")
    if not audio:
        raise ExternalServiceError("豆包语音合成未返回音频数据，请检查音色 ID 与服务开通状态")
    return bytes(audio)
