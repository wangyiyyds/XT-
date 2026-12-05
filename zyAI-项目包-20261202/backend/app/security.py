from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

import bcrypt
from jose import JWTError, jwt

from app.config import settings


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def verify_sensitive_config_password(candidate: str) -> bool:
    configured = settings.sensitive_config_password.get_secret_value()
    if not configured:
        return False
    candidate_digest = hashlib.sha256(candidate.encode("utf-8")).digest()
    configured_digest = hashlib.sha256(configured.encode("utf-8")).digest()
    return secrets.compare_digest(candidate_digest, configured_digest)


def hash_secret(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def generate_numeric_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def create_token(
    agent_id: int,
    token_type: Literal["access", "refresh"],
    expires_delta: timedelta,
    jti: str | None = None,
    auth_version: int = 0,
) -> tuple[str, datetime, str]:
    now = datetime.now(timezone.utc)
    expires_at = now + expires_delta
    token_jti = jti or secrets.token_urlsafe(32)
    payload: dict[str, Any] = {
        "sub": str(agent_id),
        "type": token_type,
        "jti": token_jti,
        "ver": auth_version,
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
        "iss": settings.app_name,
    }
    encoded = jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)
    return encoded, expires_at, token_jti


def decode_token(token: str, expected_type: Literal["access", "refresh"]) -> dict[str, Any]:
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
            issuer=settings.app_name,
        )
    except JWTError as exc:
        raise ValueError("Token 无效或已过期") from exc

    if payload.get("type") != expected_type or not payload.get("sub") or not payload.get("jti"):
        raise ValueError("Token 类型无效")
    return payload


def create_access_token(agent_id: int, auth_version: int = 0) -> tuple[str, int]:
    expires_delta = timedelta(hours=settings.jwt_expire_hours)
    token, _, _ = create_token(
        agent_id,
        "access",
        expires_delta,
        auth_version=auth_version,
    )
    return token, int(expires_delta.total_seconds())


def create_refresh_token(agent_id: int, auth_version: int = 0) -> tuple[str, datetime, str]:
    return create_token(
        agent_id,
        "refresh",
        timedelta(days=settings.jwt_refresh_expire_days),
        auth_version=auth_version,
    )
