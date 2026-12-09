from __future__ import annotations

import math
import secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from jose import JWTError, jwt

from app.config import settings


def _price(provider: str, duration: int) -> tuple[int | None, str | None, str]:
    if provider == "classic":
        return 0, "CNY", "经典合成使用已配置的基础服务，不单独收取 AI 模型生成费。"
    if provider == "gemini_omni":
        amount = math.ceil(
            Decimal(str(settings.gemini_estimated_usd_per_second))
            * Decimal(duration)
            * Decimal(100)
        )
        return (
            amount,
            "USD",
            "按 Google Developer API 公开单价估算；实际金额以 Google 账单为准。",
        )
    if provider == "happyhorse":
        amount = math.ceil(
            Decimal(str(settings.happyhorse_cny_per_second))
            * Decimal(duration)
            * Decimal(100)
        )
        return (
            amount,
            "CNY",
            "按阿里云百炼华北2（北京）720P 官方原价估算；优惠以百炼账单为准。",
        )
    if provider == "seedance_2" and settings.seedance_cny_per_second is not None:
        amount = math.ceil(
            Decimal(str(settings.seedance_cny_per_second))
            * Decimal(duration)
            * Decimal(100)
        )
        return amount, "CNY", "按服务端配置的火山方舟账号单价估算，以实际账单为准。"
    if provider == "volc_avatar" and settings.volc_avatar_cny_per_second is not None:
        amount = math.ceil(
            Decimal(str(settings.volc_avatar_cny_per_second))
            * Decimal(duration)
            * Decimal(100)
        )
        return (
            amount,
            "CNY",
            "按服务端配置的火山数字人单价×口播秒数估算，以火山智能视觉服务账单为准。",
        )
    return None, None, "当前账号没有可核验的服务端单价，暂不允许提交付费任务。"


def create_video_quote(
    *,
    agent_id: int,
    provider: str,
    model: str,
    aspect_ratio: str,
    duration: int,
) -> dict[str, Any]:
    amount_minor, currency, billing_note = _price(provider, duration)
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(seconds=settings.video_quote_expires_seconds)
    quote_id = secrets.token_urlsafe(18)
    token = None
    if amount_minor is not None and currency:
        payload = {
            "sub": str(agent_id),
            "type": "video_quote",
            "jti": quote_id,
            "provider": provider,
            "model": model,
            "aspect_ratio": aspect_ratio,
            "duration": duration,
            "amount_minor": amount_minor,
            "currency": currency,
            "iat": int(now.timestamp()),
            "exp": int(expires_at.timestamp()),
            "iss": settings.app_name,
        }
        token = jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)
    return {
        "quote_id": quote_id,
        "provider": provider,
        "model": model,
        "aspect_ratio": aspect_ratio,
        "duration": duration,
        "amount_minor": amount_minor,
        "currency": currency,
        "billing_note": billing_note,
        "balance_status": "provider_account",
        "balance_note": "费用由供应商账号结算，供应商不提供统一余额查询接口。",
        "expires_at": expires_at,
        "quote_token": token,
    }


def verify_video_quote(
    token: str,
    *,
    agent_id: int,
    provider: str,
    model: str,
    aspect_ratio: str,
    duration: int,
) -> dict[str, Any]:
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
            issuer=settings.app_name,
        )
    except JWTError as exc:
        raise ValueError("报价已过期或无效，请重新获取") from exc
    expected = {
        "sub": str(agent_id),
        "type": "video_quote",
        "provider": provider,
        "model": model,
        "aspect_ratio": aspect_ratio,
        "duration": duration,
    }
    if any(payload.get(key) != value for key, value in expected.items()):
        raise ValueError("报价与当前模型参数不一致，请重新获取")
    current_amount, current_currency, _ = _price(provider, duration)
    if (
        current_amount is None
        or payload.get("amount_minor") != current_amount
        or payload.get("currency") != current_currency
    ):
        raise ValueError("模型价格已变化，请返回模型页重新确认")
    return payload
