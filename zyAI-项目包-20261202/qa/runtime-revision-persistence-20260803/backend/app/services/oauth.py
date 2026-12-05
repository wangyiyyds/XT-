from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import httpx
from jose import JWTError, jwt

from app.config import settings
from app.services.errors import ExternalServiceError, IntegrationNotConfigured
from app.services.platforms.base import OAuthAccount


def create_oauth_state(agent_id: int, platform: str) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "sub": str(agent_id),
            "platform": platform,
            "nonce": secrets.token_urlsafe(24),
            "type": "oauth_state",
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=10)).timestamp()),
            "iss": settings.app_name,
        },
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )


def decode_oauth_state(state: str, platform: str) -> int:
    try:
        payload = jwt.decode(
            state,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
            issuer=settings.app_name,
        )
    except JWTError as exc:
        raise ValueError("OAuth state 无效或已过期") from exc
    if payload.get("type") != "oauth_state" or payload.get("platform") != platform:
        raise ValueError("OAuth state 与平台不匹配")
    return int(payload["sub"])


def authorization_url(agent_id: int, platform: str) -> str:
    state = create_oauth_state(agent_id, platform)
    if platform == "douyin":
        if not all(
            (
                settings.douyin_client_key,
                settings.douyin_client_secret,
                settings.douyin_redirect_uri,
            )
        ):
            raise IntegrationNotConfigured("抖音 OAuth 参数不完整")
        query = urlencode(
            {
                "client_key": settings.douyin_client_key,
                "response_type": "code",
                "scope": settings.douyin_scopes,
                "redirect_uri": settings.douyin_redirect_uri,
                "state": state,
            }
        )
        return f"{settings.douyin_api_base.rstrip('/')}/platform/oauth/connect/?{query}"

    if platform == "kuaishou":
        if not all(
            (
                settings.kuaishou_app_id,
                settings.kuaishou_app_secret,
                settings.kuaishou_redirect_uri,
            )
        ):
            raise IntegrationNotConfigured("快手 OAuth 参数不完整")
        query = urlencode(
            {
                "app_id": settings.kuaishou_app_id,
                "response_type": "code",
                "scope": settings.kuaishou_scopes,
                "redirect_uri": settings.kuaishou_redirect_uri,
                "state": state,
            }
        )
        return f"{settings.kuaishou_api_base.rstrip('/')}/oauth2/authorize?{query}"
    raise ValueError("该平台不使用 OAuth")


async def exchange_oauth_code(platform: str, code: str) -> OAuthAccount:
    if platform == "douyin":
        return await _exchange_douyin(code)
    if platform == "kuaishou":
        return await _exchange_kuaishou(code)
    raise ValueError("该平台不支持 OAuth 回调")


async def _exchange_douyin(code: str) -> OAuthAccount:
    base = settings.douyin_api_base.rstrip("/")
    async with httpx.AsyncClient(timeout=settings.external_http_timeout) as client:
        token_response = await client.post(
            f"{base}/oauth/access_token/",
            data={
                "client_key": settings.douyin_client_key,
                "client_secret": settings.douyin_client_secret,
                "code": code,
                "grant_type": "authorization_code",
            },
        )
        try:
            token_response.raise_for_status()
            token_payload = token_response.json().get("data", token_response.json())
        except (httpx.HTTPError, ValueError) as exc:
            raise ExternalServiceError("抖音 OAuth Token 交换失败") from exc
        if int(token_payload.get("error_code", 0)) != 0:
            raise ExternalServiceError(
                str(token_payload.get("description", "抖音 OAuth Token 交换失败"))
            )

        access_token = str(token_payload.get("access_token", ""))
        open_id = str(token_payload.get("open_id", ""))
        if not access_token or not open_id:
            raise ExternalServiceError("抖音 OAuth 响应缺少 access_token 或 open_id")
        user_response = await client.post(
            f"{base}/oauth/userinfo/",
            data={"open_id": open_id, "access_token": access_token},
        )
        try:
            user_response.raise_for_status()
            user_payload = user_response.json().get("data", {})
        except (httpx.HTTPError, ValueError) as exc:
            raise ExternalServiceError("抖音用户信息获取失败") from exc
    return OAuthAccount(
        platform_uid=open_id,
        nickname=str(user_payload.get("nickname") or open_id),
        avatar_url=user_payload.get("avatar"),
        access_token=access_token,
        refresh_token=str(token_payload.get("refresh_token", "")),
        expires_in=int(token_payload.get("expires_in", 0)),
        scope=str(token_payload.get("scope", settings.douyin_scopes)),
        metadata={"union_id": user_payload.get("union_id")},
    )


async def _exchange_kuaishou(code: str) -> OAuthAccount:
    base = settings.kuaishou_api_base.rstrip("/")
    async with httpx.AsyncClient(timeout=settings.external_http_timeout) as client:
        token_response = await client.post(
            f"{base}/oauth2/access_token",
            params={
                "app_id": settings.kuaishou_app_id,
                "app_secret": settings.kuaishou_app_secret,
                "code": code,
                "grant_type": "authorization_code",
            },
        )
        try:
            token_response.raise_for_status()
            token_payload = token_response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise ExternalServiceError("快手 OAuth Token 交换失败") from exc
        if int(token_payload.get("result", 1)) != 1:
            raise ExternalServiceError(str(token_payload.get("error_msg", "快手授权失败")))

        access_token = str(token_payload.get("access_token", ""))
        open_id = str(token_payload.get("open_id", ""))
        if not access_token or not open_id:
            raise ExternalServiceError("快手 OAuth 响应缺少 access_token 或 open_id")
        user_response = await client.get(
            f"{base}/openapi/user_info",
            params={"app_id": settings.kuaishou_app_id, "access_token": access_token},
        )
        try:
            user_response.raise_for_status()
            user_payload = user_response.json().get("user_info", {})
        except (httpx.HTTPError, ValueError) as exc:
            raise ExternalServiceError("快手用户信息获取失败") from exc
    return OAuthAccount(
        platform_uid=open_id,
        nickname=str(user_payload.get("name") or user_payload.get("nickname") or open_id),
        avatar_url=user_payload.get("head") or user_payload.get("avatar"),
        access_token=access_token,
        refresh_token=str(token_payload.get("refresh_token", "")),
        expires_in=int(token_payload.get("expires_in", 0)),
        scope=str(token_payload.get("scope", settings.kuaishou_scopes)),
        metadata={},
    )
