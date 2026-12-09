from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, or_, select

from app.config import settings
from app.dependencies import CurrentAgent, DatabaseSession
from app.models import Comment, DirectMessage, PublishRecord, SocialAccount
from app.schemas import (
    CommentBatchReplyRequest,
    CommentListResponse,
    CommentReplyRequest,
    CommentResponse,
    DirectMessageResponse,
    DirectMessageSendRequest,
    MaterialImportResponse,
    MessageConversationResponse,
    MessageResponse,
    MessageThreadListResponse,
    MessageThreadResponse,
    ReplySuggestionsResponse,
)
from app.services.account_tokens import ensure_account_access_token
from app.services.encryption import decrypt_token
from app.services.errors import ExternalServiceError, IntegrationNotConfigured
from app.services.llm import get_llm_provider
from app.services.platforms import get_platform_adapter
from app.services.platforms.base import AccountCredentials
from app.services.video_materials import (
    PAIN_POINT_MISSING_DETAIL,
    import_interaction_as_pain_point,
)
from app.tasks.dispatch import dispatch_sync


router = APIRouter(tags=["interactions"])


async def _owned_comment(
    db: DatabaseSession,
    comment_id: int,
    agent_id: int,
) -> Comment:
    comment = await db.scalar(
        select(Comment).where(Comment.id == comment_id, Comment.agent_id == agent_id)
    )
    if comment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="评论不存在")
    return comment


async def _reply_comment(
    db: DatabaseSession,
    comment: Comment,
    content: str,
) -> None:
    record = await db.get(PublishRecord, comment.publish_record_id)
    if record is None or not record.social_account_id or not record.platform_video_id:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="评论缺少有效的发布记录")
    account = await db.get(SocialAccount, record.social_account_id)
    if account is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="平台账号已解绑")
    try:
        access_token = await ensure_account_access_token(db, account)
        adapter = get_platform_adapter(
            account.platform,
            AccountCredentials(
                platform_uid=account.platform_uid,
                access_token=access_token,
                refresh_token=(
                    decrypt_token(account.refresh_token_encrypted)
                    if account.refresh_token_encrypted
                    else ""
                ),
                scope=account.scope,
            ),
        )
        await adapter.reply_comment(
            str(record.platform_video_id),
            comment.platform_comment_id,
            content,
        )
    except (ExternalServiceError, IntegrationNotConfigured) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc
    comment.reply_status = "replied"
    comment.reply_content = content


@router.get("/comments", response_model=CommentListResponse)
async def list_comments(
    current_agent: CurrentAgent,
    db: DatabaseSession,
    platform: str | None = None,
    reply_status: str | None = None,
    keyword: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> CommentListResponse:
    clauses = [Comment.agent_id == current_agent.id]
    if platform:
        clauses.append(Comment.platform == platform)
    if reply_status:
        clauses.append(Comment.reply_status == reply_status)
    if keyword:
        clauses.append(
            or_(
                Comment.content.ilike(f"%{keyword}%"),
                Comment.platform_user_name.ilike(f"%{keyword}%"),
            )
        )
    total = await db.scalar(select(func.count(Comment.id)).where(*clauses)) or 0
    items = (
        await db.scalars(
            select(Comment)
            .where(*clauses)
            .order_by(Comment.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()
    return CommentListResponse(items=list(items), total=total, page=page, page_size=page_size)


@router.post("/comments/{comment_id}/reply", response_model=CommentResponse)
async def reply_comment(
    comment_id: int,
    payload: CommentReplyRequest,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> Comment:
    comment = await _owned_comment(db, comment_id, current_agent.id)
    await _reply_comment(db, comment, payload.content)
    await db.commit()
    await db.refresh(comment)
    return comment


@router.post("/comments/{comment_id}/ai-reply", response_model=ReplySuggestionsResponse)
async def suggest_comment_replies(
    comment_id: int,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> ReplySuggestionsResponse:
    comment = await _owned_comment(db, comment_id, current_agent.id)
    provider = get_llm_provider()
    suggestions = await provider.generate_reply_suggestions(comment.content)
    return ReplySuggestionsResponse(suggestions=suggestions, provider_mode=provider.mode)


@router.post("/comments/batch-reply", response_model=MessageResponse)
async def batch_reply_comments(
    payload: CommentBatchReplyRequest,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> MessageResponse:
    comments = (
        await db.scalars(
            select(Comment).where(
                Comment.id.in_(payload.comment_ids),
                Comment.agent_id == current_agent.id,
            )
        )
    ).all()
    if len(comments) != len(set(payload.comment_ids)):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="部分评论不存在")
    for comment in comments:
        await _reply_comment(db, comment, payload.content)
    await db.commit()
    return MessageResponse(message=f"已同步回复 {len(comments)} 条评论")


@router.get("/messages", response_model=MessageThreadListResponse)
async def list_message_threads(
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> MessageThreadListResponse:
    messages = (
        await db.scalars(
            select(DirectMessage)
            .where(DirectMessage.agent_id == current_agent.id)
            .order_by(DirectMessage.created_at.desc())
        )
    ).all()
    groups: dict[tuple[int, str], list[DirectMessage]] = defaultdict(list)
    for message in messages:
        groups[(message.social_account_id, message.platform_user_id)].append(message)
    items = [
        MessageThreadResponse(
            platform=thread[0].platform,
            social_account_id=account_id,
            platform_user_id=user_id,
            platform_user_name=thread[0].platform_user_name,
            unread_count=sum(
                1 for message in thread if not message.is_read and message.direction == "incoming"
            ),
            last_message=thread[0].content,
            last_message_at=thread[0].created_at,
        )
        for (account_id, user_id), thread in groups.items()
    ]
    return MessageThreadListResponse(
        items=sorted(items, key=lambda item: item.last_message_at, reverse=True)
    )


@router.get("/messages/{user_id}", response_model=MessageConversationResponse)
async def get_message_conversation(
    user_id: str,
    current_agent: CurrentAgent,
    db: DatabaseSession,
    social_account_id: int = Query(),
) -> MessageConversationResponse:
    items = (
        await db.scalars(
            select(DirectMessage)
            .where(
                DirectMessage.agent_id == current_agent.id,
                DirectMessage.social_account_id == social_account_id,
                DirectMessage.platform_user_id == user_id,
            )
            .order_by(DirectMessage.created_at.asc())
        )
    ).all()
    for message in items:
        if message.direction == "incoming":
            message.is_read = True
    await db.commit()
    return MessageConversationResponse(items=list(items))


@router.post("/messages/{user_id}", response_model=DirectMessageResponse)
async def send_direct_message(
    user_id: str,
    payload: DirectMessageSendRequest,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> DirectMessage:
    account = await db.scalar(
        select(SocialAccount).where(
            SocialAccount.id == payload.social_account_id,
            SocialAccount.agent_id == current_agent.id,
            SocialAccount.status == "active",
        )
    )
    if account is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="平台账号不存在")
    try:
        access_token = await ensure_account_access_token(db, account)
        adapter = get_platform_adapter(
            account.platform,
            AccountCredentials(
                platform_uid=account.platform_uid,
                access_token=access_token,
                scope=account.scope,
            ),
        )
        await adapter.send_message(user_id, payload.content)
    except (ExternalServiceError, IntegrationNotConfigured, NotImplementedError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc
    latest = await db.scalar(
        select(DirectMessage)
        .where(
            DirectMessage.agent_id == current_agent.id,
            DirectMessage.social_account_id == account.id,
            DirectMessage.platform_user_id == user_id,
        )
        .order_by(DirectMessage.created_at.desc())
    )
    message = DirectMessage(
        agent_id=current_agent.id,
        social_account_id=account.id,
        platform=account.platform,
        platform_user_id=user_id,
        platform_user_name=latest.platform_user_name if latest else user_id,
        direction="outgoing",
        content=payload.content,
        is_read=True,
        created_at=datetime.now(timezone.utc),
    )
    db.add(message)
    await db.commit()
    await db.refresh(message)
    return message


@router.post("/interactions/sync", response_model=MessageResponse)
async def trigger_interaction_sync(current_agent: CurrentAgent) -> MessageResponse:
    if settings.task_mode == "celery" or not settings.is_production:
        dispatch_sync()
        return MessageResponse(message="同步任务已提交")
    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="生产环境必须使用 Celery 执行同步任务",
    )


@router.post("/comments/{comment_id}/import-pain-point", response_model=MaterialImportResponse)
async def import_comment_as_pain_point(
    comment_id: int,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> MaterialImportResponse:
    """把一条真实客户评论存为「客户痛点库」素材（System Prompt V3.0 第六部分：痛点库需持续录入）。"""
    comment = await _owned_comment(db, comment_id, current_agent.id)
    try:
        document, created = await import_interaction_as_pain_point(db, kind="comment", source_obj=comment)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    await db.commit()
    return MaterialImportResponse(
        document_id=document.id, knowledge_base_id=document.knowledge_base_id, created=created
    )


@router.post("/messages/{message_id}/import-pain-point", response_model=MaterialImportResponse)
async def import_message_as_pain_point(
    message_id: int,
    current_agent: CurrentAgent,
    db: DatabaseSession,
) -> MaterialImportResponse:
    """把一条客户私信（仅 incoming）存为痛点素材；自己发出的回复不算客户问题。"""
    message = await db.scalar(
        select(DirectMessage).where(
            DirectMessage.id == message_id, DirectMessage.agent_id == current_agent.id
        )
    )
    if message is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="私信不存在")
    if message.direction != "incoming":
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="仅客户发来的私信可入库")
    try:
        document, created = await import_interaction_as_pain_point(db, kind="dm", source_obj=message)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    await db.commit()
    return MaterialImportResponse(
        document_id=document.id, knowledge_base_id=document.knowledge_base_id, created=created
    )

