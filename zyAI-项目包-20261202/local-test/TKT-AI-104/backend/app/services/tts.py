from __future__ import annotations

import asyncio
import json
import time
from typing import Any

import httpx

from app.config import settings
from app.services.errors import ExternalServiceError, IntegrationNotConfigured


VOICE_MAP = {
    "female_warm": "xiaoyun",
    "male_deep": "aida",
    "news_anchor": "aifei",
    "lively_young": "ailun",
}


class AliyunTokenProvider:
    def __init__(self) -> None:
        self._token = ""
        self._expires_at = 0
        self._lock = asyncio.Lock()

    @staticmethod
    def _create_token() -> tuple[str, int]:
        from aliyunsdkcore.client import AcsClient
        from aliyunsdkcore.request import CommonRequest

        client = AcsClient(
            settings.tts_access_key,
            settings.tts_secret_key,
            settings.tts_region,
        )
        request = CommonRequest()
        request.set_method("POST")
        request.set_domain(f"nls-meta.{settings.tts_region}.aliyuncs.com")
        request.set_version("2019-02-28")
        request.set_action_name("CreateToken")
        payload: dict[str, Any] = json.loads(client.do_action_with_exception(request))
        return str(payload["Token"]["Id"]), int(payload["Token"]["ExpireTime"])

    async def get(self) -> str:
        if self._token and self._expires_at - int(time.time()) > 300:
            return self._token
        async with self._lock:
            if self._token and self._expires_at - int(time.time()) > 300:
                return self._token
            try:
                self._token, self._expires_at = await asyncio.to_thread(self._create_token)
            except Exception as exc:
                raise ExternalServiceError("阿里云语音 Token 获取失败") from exc
        return self._token


class TTSService:
    def __init__(self) -> None:
        self.tokens = AliyunTokenProvider()

    def _require_config(self) -> None:
        if settings.tts_provider != "aliyun" or not all(
            (settings.tts_access_key, settings.tts_secret_key, settings.tts_app_key)
        ):
            raise IntegrationNotConfigured("阿里云 TTS 参数不完整")

    async def synthesize(self, text: str, voice_type: str = "female_warm") -> bytes:
        self._require_config()
        token = await self.tokens.get()
        params = {
            "appkey": settings.tts_app_key,
            "token": token,
            "text": text,
            "format": "mp3",
            "sample_rate": 16000,
            "voice": VOICE_MAP.get(voice_type, VOICE_MAP["female_warm"]),
            "volume": 80,
            "speech_rate": 0,
            "pitch_rate": 0,
        }
        try:
            async with httpx.AsyncClient(timeout=settings.external_http_timeout) as client:
                response = await client.get(settings.tts_endpoint, params=params)
                response.raise_for_status()
        except httpx.HTTPError as exc:
            raise ExternalServiceError("阿里云 TTS 请求失败") from exc

        content_type = response.headers.get("content-type", "")
        if "audio" not in content_type and "octet-stream" not in content_type:
            try:
                detail = response.json().get("message", "返回内容不是音频")
            except ValueError:
                detail = "返回内容不是音频"
            raise ExternalServiceError(f"阿里云 TTS 合成失败：{detail}")
        return response.content


tts_service = TTSService()

