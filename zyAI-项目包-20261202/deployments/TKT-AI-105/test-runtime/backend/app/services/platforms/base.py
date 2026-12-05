from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any


@dataclass
class AccountCredentials:
    platform_uid: str
    access_token: str
    refresh_token: str = ""
    scope: str = ""


@dataclass
class OAuthAccount:
    platform_uid: str
    nickname: str
    avatar_url: str | None
    access_token: str
    refresh_token: str
    expires_in: int
    scope: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class PublishResult:
    video_id: str
    video_url: str | None
    pending_review: bool
    raw: dict[str, Any]


@dataclass
class CommentItem:
    comment_id: str
    user_id: str
    user_name: str
    user_avatar: str | None
    content: str
    created_at: datetime


@dataclass
class MessageItem:
    message_id: str
    user_id: str
    user_name: str
    content: str
    direction: str
    created_at: datetime


class PlatformAdapter(ABC):
    platform: str

    def __init__(self, credentials: AccountCredentials) -> None:
        self.credentials = credentials

    @abstractmethod
    async def upload_and_publish(
        self,
        video_path: Path,
        cover_path: Path,
        title: str,
        hashtags: list[str],
    ) -> PublishResult:
        raise NotImplementedError

    @abstractmethod
    async def get_comments(self, video_id: str, cursor: int = 0) -> list[CommentItem]:
        raise NotImplementedError

    @abstractmethod
    async def reply_comment(self, video_id: str, comment_id: str, content: str) -> None:
        raise NotImplementedError

    async def get_messages(self) -> list[MessageItem]:
        return []

    async def get_video_metrics(self, video_id: str) -> dict[str, int | bool | str]:
        return {}

    async def send_message(self, user_id: str, content: str) -> None:
        raise NotImplementedError("该平台未开放私信发送能力")
