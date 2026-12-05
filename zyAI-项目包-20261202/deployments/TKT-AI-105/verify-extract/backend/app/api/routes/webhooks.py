from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime, timezone

from fastapi import APIRouter, Header, HTTPException, Request, status
from sqlalchemy import select

from app.config import settings
from app.dependencies import DatabaseSession
from app.models import Comment, PublishRecord, WebhookEvent


router = APIRouter(prefix="/webhooks", tags=["webhooks"])


def _extract_challenge(payload: dict) -> str | int | None:
    challenge = payload.get("challenge")
    content = payload.get("content")
    if isinstance(content, str):
        try:
            content = json.loads(content)
        except ValueError:
            content = None
    if isinstance(content, dict):
        challenge = challenge or content.get("challenge")
    if isinstance(challenge, bool):
        return None
    return challenge if isinstance(challenge, (str, int)) and challenge != "" else None


def _verify_signature(
    platform: str,
    body: bytes,
    douyin_signature: str | None,
    kuaishou_signature: str | None,
    generic_signature: str | None,
) -> None:
    if platform == "douyin":
        secret = settings.douyin_client_secret
        if not secret:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="DOUYIN_CLIENT_SECRET 尚未配置",
            )
        expected = hashlib.sha1(secret.encode("utf-8") + body).hexdigest()
        candidate = douyin_signature or ""
    elif platform == "kuaishou":
        secret = settings.kuaishou_app_secret
        if not secret:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="KUAISHOU_APP_SECRET 尚未配置",
            )
        expected = hashlib.md5(body + secret.encode("utf-8")).hexdigest()
        candidate = kuaishou_signature or ""
    else:
        if not settings.webhook_secret:
            if settings.is_production:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="WEBHOOK_SECRET 尚未配置",
                )
            return
        expected = hmac.new(
            settings.webhook_secret.encode("utf-8"),
            body,
            hashlib.sha256,
        ).hexdigest()
        candidate = (generic_signature or "").removeprefix("sha256=")
    if not hmac.compare_digest(expected, candidate):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Webhook 签名无效")


@router.post("/{platform}")
async def receive_webhook(
    platform: str,
    request: Request,
    db: DatabaseSession,
    douyin_signature: str | None = Header(default=None, alias="X-Douyin-Signature"),
    kuaishou_signature: str | None = Header(default=None, alias="kwaisign"),
    generic_signature: str | None = Header(default=None, alias="X-Webhook-Signature"),
    douyin_message_id: str | None = Header(default=None, alias="Msg-Id"),
) -> dict:
    if platform not in {"douyin", "kuaishou", "wechat"}:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="不支持的平台")
    body = await request.body()
    try:
        payload = json.loads(body)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Webhook JSON 无效") from exc

    challenge = _extract_challenge(payload)
    if challenge:
        return {"challenge": challenge}

    _verify_signature(
        platform,
        body,
        douyin_signature,
        kuaishou_signature,
        generic_signature,
    )

    event_type = str(payload.get("event") or payload.get("event_type") or "unknown")
    content_value = payload.get("content")
    if isinstance(content_value, str):
        try:
            content_value = json.loads(content_value)
        except ValueError:
            content_value = {"content": content_value}
    content = content_value if isinstance(content_value, dict) else payload
    event_id = str(
        douyin_message_id
        or payload.get("event_id")
        or payload.get("message_id")
        or payload.get("log_id")
        or hashlib.sha256(body).hexdigest()
    )
    exists = await db.scalar(
        select(WebhookEvent.id).where(
            WebhookEvent.platform == platform,
            WebhookEvent.event_id == event_id,
        )
    )
    if exists:
        return {"status": "duplicate"}

    event = WebhookEvent(
        platform=platform,
        event_id=event_id,
        event_type=event_type,
        payload_json=payload,
    )
    db.add(event)

    if platform == "douyin" and event_type in {
        "item_comment",
        "item_comment_reply",
        "video_comment",
    }:
        item_id = str(content.get("item_id") or content.get("reply_to_item_id") or "")
        record = await db.scalar(
            select(PublishRecord).where(
                PublishRecord.platform == "douyin",
                PublishRecord.platform_video_id == item_id,
            )
        )
        comment_id = str(content.get("comment_id") or "")
        if record and comment_id:
            duplicate_comment = await db.scalar(
                select(Comment.id).where(
                    Comment.platform == "douyin",
                    Comment.platform_comment_id == comment_id,
                )
            )
            if not duplicate_comment:
                created_at = datetime.fromtimestamp(
                    int(content.get("create_time") or datetime.now(timezone.utc).timestamp()),
                    tz=timezone.utc,
                )
                db.add(
                    Comment(
                        publish_record_id=record.id,
                        agent_id=record.agent_id,
                        platform="douyin",
                        platform_comment_id=comment_id,
                        platform_user_id=str(content.get("comment_user_id") or ""),
                        platform_user_name=str(
                            content.get("nickname")
                            or content.get("comment_user_id")
                            or "抖音用户"
                        ),
                        content=str(content.get("content") or ""),
                        created_at=created_at,
                    )
                )
    event.processed_at = datetime.now(timezone.utc)
    await db.commit()
    if platform == "kuaishou":
        return {"result": 1, "message_id": payload.get("message_id", event_id)}
    return {"status": "accepted"}
