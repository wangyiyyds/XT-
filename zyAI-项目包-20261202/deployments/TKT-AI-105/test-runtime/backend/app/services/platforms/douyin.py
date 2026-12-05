from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from app.config import settings
from app.services.errors import ExternalServiceError, IntegrationNotConfigured
from app.services.platforms.base import (
    CommentItem,
    MessageItem,
    PlatformAdapter,
    PublishResult,
)
from app.services.platforms.http import checked_json, client


class DouyinAdapter(PlatformAdapter):
    platform = "douyin"

    @property
    def base(self) -> str:
        return settings.douyin_api_base.rstrip("/")

    async def upload_and_publish(
        self,
        video_path: Path,
        cover_path: Path,
        title: str,
        hashtags: list[str],
    ) -> PublishResult:
        text = " ".join([title[:100], *hashtags[:5]]).strip()[:2200]
        async with client() as http:
            with video_path.open("rb") as video_file:
                upload = await http.post(
                    f"{self.base}/api/douyin/v1/video/upload_video/",
                    headers={"access-token": self.credentials.access_token},
                    params={"open_id": self.credentials.platform_uid},
                    files={"video": ("video.mp4", video_file, "video/mp4")},
                )
            upload_data = await checked_json(upload, success_code=0)
            video_id = upload_data.get("data", {}).get("video", {}).get("video_id")
            if not video_id:
                raise ExternalServiceError("抖音上传响应缺少 video_id")
            publish = await http.post(
                f"{self.base}/api/douyin/v1/video/create_video/",
                headers={
                    "access-token": self.credentials.access_token,
                    "Content-Type": "application/json",
                },
                params={"open_id": self.credentials.platform_uid},
                json={"video_id": video_id, "text": text},
            )
            publish_data = await checked_json(publish, success_code=0)
        item_id = publish_data.get("data", {}).get("item_id")
        if not item_id:
            raise ExternalServiceError("抖音发布响应缺少 item_id")
        return PublishResult(
            video_id=str(item_id),
            video_url=None,
            pending_review=True,
            raw=publish_data,
        )

    async def get_comments(self, video_id: str, cursor: int = 0) -> list[CommentItem]:
        async with client() as http:
            response = await http.get(
                f"{self.base}/video/comment/list/",
                headers={"access-token": self.credentials.access_token},
                params={
                    "open_id": self.credentials.platform_uid,
                    "item_id": video_id,
                    "cursor": cursor,
                    "count": 50,
                },
            )
            data = await checked_json(response, success_code=0)
        items: list[CommentItem] = []
        for item in data.get("data", {}).get("list", []):
            user_id = str(item.get("comment_user_id") or item.get("user_id") or "")
            items.append(
                CommentItem(
                    comment_id=str(item.get("comment_id", "")),
                    user_id=user_id,
                    user_name=str(
                        item.get("comment_user_nickname")
                        or item.get("nickname")
                        or user_id
                    ),
                    user_avatar=item.get("avatar"),
                    content=str(item.get("content", "")),
                    created_at=datetime.fromtimestamp(
                        int(item.get("create_time") or 0),
                        tz=timezone.utc,
                    ),
                )
            )
        return [item for item in items if item.comment_id]

    async def reply_comment(self, video_id: str, comment_id: str, content: str) -> None:
        async with client() as http:
            response = await http.post(
                f"{self.base}/video/comment/reply/",
                headers={
                    "access-token": self.credentials.access_token,
                    "Content-Type": "application/json",
                },
                params={"open_id": self.credentials.platform_uid},
                json={"item_id": video_id, "comment_id": comment_id, "content": content},
            )
            await checked_json(response, success_code=0)

    async def get_video_metrics(self, video_id: str) -> dict[str, int | bool | str]:
        async with client() as http:
            response = await http.post(
                f"{self.base}/video/data/",
                headers={
                    "access-token": self.credentials.access_token,
                    "Content-Type": "application/json",
                },
                params={"open_id": self.credentials.platform_uid},
                json={"item_ids": [video_id]},
            )
            data = await checked_json(response, success_code=0)
        items = data.get("data", {}).get("list", [])
        if not items:
            return {}
        item = items[0]
        return {
            "views": int(item.get("statistics", {}).get("play_count") or 0),
            "likes": int(item.get("statistics", {}).get("digg_count") or 0),
            "comments": int(item.get("statistics", {}).get("comment_count") or 0),
            "shares": int(item.get("statistics", {}).get("share_count") or 0),
            "pending_review": bool(item.get("is_reviewing", False)),
        }

    async def get_messages(self) -> list[MessageItem]:
        if not settings.douyin_message_list_path:
            return []
        async with client() as http:
            response = await http.get(
                f"{self.base}{settings.douyin_message_list_path}",
                headers={"access-token": self.credentials.access_token},
                params={"open_id": self.credentials.platform_uid},
            )
            data = await checked_json(response, success_code=0)
        output: list[MessageItem] = []
        for item in data.get("data", {}).get("list", []):
            output.append(
                MessageItem(
                    message_id=str(item.get("message_id", "")),
                    user_id=str(item.get("user_id", "")),
                    user_name=str(item.get("nickname") or item.get("user_id") or ""),
                    content=str(item.get("content", "")),
                    direction=str(item.get("direction", "incoming")),
                    created_at=datetime.fromtimestamp(
                        int(item.get("create_time") or 0),
                        tz=timezone.utc,
                    ),
                )
            )
        return [item for item in output if item.message_id]

    async def send_message(self, user_id: str, content: str) -> None:
        if not settings.douyin_message_send_path:
            raise IntegrationNotConfigured("抖音私信能力需要单独申请并配置接口路径")
        async with client() as http:
            response = await http.post(
                f"{self.base}{settings.douyin_message_send_path}",
                headers={
                    "access-token": self.credentials.access_token,
                    "Content-Type": "application/json",
                },
                json={
                    "open_id": self.credentials.platform_uid,
                    "to_user_id": user_id,
                    "content": content,
                },
            )
            await checked_json(response, success_code=0)
