from __future__ import annotations

from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import SocialAccount
from app.services.encryption import decrypt_token, encrypt_token
from app.services.errors import ExternalServiceError


def _as_utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


async def ensure_account_access_token(
    db: AsyncSession,
    account: SocialAccount,
) -> str:
    now = datetime.now(timezone.utc)
    if account.token_expires_at is None or _as_utc(account.token_expires_at) > now + timedelta(
        minutes=5
    ):
        return decrypt_token(account.access_token_encrypted)
    if not account.refresh_token_encrypted:
        account.status = "expired"
        await db.commit()
        raise ExternalServiceError("平台授权已过期，请重新绑定")

    refresh_token = decrypt_token(account.refresh_token_encrypted)
    try:
        async with httpx.AsyncClient(timeout=settings.external_http_timeout) as client:
            if account.platform == "douyin":
                response = await client.post(
                    f"{settings.douyin_api_base.rstrip('/')}/oauth/refresh_token/",
                    data={
                        "client_key": settings.douyin_client_key,
                        "grant_type": "refresh_token",
                        "refresh_token": refresh_token,
                    },
                )
                response.raise_for_status()
                payload = response.json().get("data", {})
                if int(payload.get("error_code", 0)) != 0:
                    raise ExternalServiceError(
                        str(payload.get("description", "抖音 Token 刷新失败"))
                    )
            elif account.platform == "kuaishou":
                response = await client.post(
                    f"{settings.kuaishou_api_base.rstrip('/')}/oauth2/refresh_token",
                    params={
                        "app_id": settings.kuaishou_app_id,
                        "app_secret": settings.kuaishou_app_secret,
                        "grant_type": "refresh_token",
                        "refresh_token": refresh_token,
                    },
                )
                response.raise_for_status()
                payload = response.json()
                if int(payload.get("result", 1)) != 1:
                    raise ExternalServiceError(
                        str(payload.get("error_msg", "快手 Token 刷新失败"))
                    )
            else:
                return decrypt_token(account.access_token_encrypted)
    except ExternalServiceError:
        account.status = "expired"
        await db.commit()
        raise
    except (httpx.HTTPError, ValueError) as exc:
        account.status = "expired"
        await db.commit()
        raise ExternalServiceError("平台 Token 刷新请求失败") from exc

    access_token = str(payload.get("access_token", ""))
    if not access_token:
        account.status = "expired"
        await db.commit()
        raise ExternalServiceError("平台 Token 刷新响应缺少 access_token")
    account.access_token_encrypted = encrypt_token(access_token)
    if payload.get("refresh_token"):
        account.refresh_token_encrypted = encrypt_token(str(payload["refresh_token"]))
    account.token_expires_at = now + timedelta(seconds=int(payload.get("expires_in", 0)))
    account.status = "active"
    await db.commit()
    return access_token

