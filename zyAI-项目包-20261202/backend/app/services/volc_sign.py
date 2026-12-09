"""火山引擎 OpenAPI V4 签名（HMAC-SHA256）。

算法与 AWS SigV4 同构：CanonicalRequest → StringToSign → 派生签名密钥链
date → region → service → "request"。官方文档《API 请求结构-签名》。
纯函数实现，时间戳可注入以便单测固定签名。
"""
from __future__ import annotations

import hashlib
import hmac
from datetime import datetime, timezone
from typing import Mapping
from urllib.parse import quote


ALGORITHM = "HMAC-SHA256"


def _uri_encode(value: str, encode_slash: bool = True) -> str:
    # RFC3986；空格 %20、斜杠按签名规范要求编码为 %2F（键与值都编码）
    safe = "" if encode_slash else "/"
    return quote(value, safe=safe, encoding="utf-8")


def _canonical_query(params: Mapping[str, str]) -> str:
    if not params:
        return ""
    pairs = sorted(
        (_uri_encode(key), _uri_encode(str(value))) for key, value in params.items()
    )
    return "&".join(f"{key}={value}" for key, value in pairs)


def _hmac(key: bytes, message: str) -> bytes:
    return hmac.new(key, message.encode("utf-8"), hashlib.sha256).digest()


def _sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sign_request(
    *,
    method: str,
    host: str,
    path: str,
    query: Mapping[str, str] | None,
    body: bytes,
    access_key: str,
    secret_key: str,
    region: str,
    service: str,
    content_type: str = "application/json",
    timestamp: datetime | None = None,
) -> dict[str, str]:
    """返回需要附加到请求上的头部（X-Date / Authorization / Host / Content-Type）。"""
    moment = (timestamp or datetime.now(timezone.utc)).astimezone(timezone.utc)
    x_date = moment.strftime("%Y%m%dT%H%M%SZ")
    date_short = moment.strftime("%Y%m%d")

    headers_to_sign = {
        "content-type": content_type,
        "host": host,
        "x-date": x_date,
    }
    signed_header_keys = sorted(headers_to_sign)
    canonical_headers = "".join(
        f"{key}:{headers_to_sign[key].strip()}\n" for key in signed_header_keys
    )
    signed_headers = ";".join(signed_header_keys)

    canonical_request = "\n".join(
        [
            method.upper(),
            path or "/",
            _canonical_query(query or {}),
            canonical_headers,
            signed_headers,
            _sha256_hex(body),
        ]
    )
    credential_scope = f"{date_short}/{region}/{service}/request"
    string_to_sign = "\n".join(
        [
            ALGORITHM,
            x_date,
            credential_scope,
            _sha256_hex(canonical_request.encode("utf-8")),
        ]
    )

    signing_key = _hmac(
        _hmac(
            _hmac(
                _hmac(secret_key.encode("utf-8"), date_short),
                region,
            ),
            service,
        ),
        "request",
    )
    signature = hmac.new(
        signing_key, string_to_sign.encode("utf-8"), hashlib.sha256
    ).hexdigest()

    authorization = (
        f"{ALGORITHM} Credential={access_key}/{credential_scope}, "
        f"SignedHeaders={signed_headers}, Signature={signature}"
    )
    return {
        "Content-Type": content_type,
        "Host": host,
        "X-Date": x_date,
        "Authorization": authorization,
    }
