from __future__ import annotations

import math
from datetime import datetime, timezone
from pathlib import Path

from app.config import settings
from app.services.errors import ExternalServiceError, IntegrationNotConfigured
from app.services.platforms.base import (
    CommentItem,
    PlatformAdapter,
    PublishResult,
)
from app.services.platforms.http import checked_json, client


class KuaishouAdapter(PlatformAdapter):
    platform = "kuaishou"

    @property
    def base(self) -> str:
        return settings.kuaishou_api_base.rstrip("/")

    async def upload_and_publish(
        self,
        video_path: Path,
        cover_path: Path,
        title: str,
        hashtags: list[str],
    ) -> PublishResult:
        params = {
            "app_id": settings.kuaishou_app_id,
            "access_token": self.credentials.access_token,
        }
        async with client() as http:
            start = await http.post(f"{self.base}/openapi/photo/start_upload", params=params)
            start_data = await checked_json(start, success_code=1)
            upload_token = start_data.get("upload_token")
            endpoint = start_data.get("endpoint")
            if not upload_token or not endpoint:
                raise ExternalServiceError("快手上传响应缺少 upload_token 或 endpoint")
            upload_base = (
                str(endpoint).rstrip("/")
                if str(endpoint).startswith(("http://", "https://"))
                else f"http://{endpoint}"
            )

            fragment_size = 5 * 1024 * 1024
            file_size = video_path.stat().st_size
            fragment_count = max(1, math.ceil(file_size / fragment_size))
            with video_path.open("rb") as video_file:
                for fragment_id in range(fragment_count):
                    chunk = video_file.read(fragment_size)
                    upload = await http.post(
                        f"{upload_base}/api/upload/fragment",
                        params={"upload_token": upload_token, "fragment_id": fragment_id},
                        content=chunk,
                        headers={"Content-Type": "video/mp4"},
                    )
                    await checked_json(upload, success_code=1)

            complete = await http.post(
                f"{upload_base}/api/upload/complete",
                params={"upload_token": upload_token, "fragment_count": fragment_count},
            )
            await checked_json(complete, success_code=1)

            caption = " ".join([title[:100], *hashtags[:5]]).strip()[:150]
            with cover_path.open("rb") as cover_file:
                publish = await http.post(
                    f"{self.base}/openapi/photo/publish",
                    params={**params, "upload_token": upload_token},
                    files={"cover": ("cover.jpg", cover_file, "image/jpeg")},
                    data={"caption": caption},
                )
            publish_data = await checked_json(publish, success_code=1)
        info = publish_data.get("video_info", {})
        photo_id = info.get("photo_id")
        if not photo_id:
            raise ExternalServiceError("快手发布响应缺少 photo_id")
        return PublishResult(
            video_id=str(photo_id),
            video_url=info.get("play_url"),
            pending_review=bool(info.get("pending", True)),
            raw=publish_data,
        )

    async def get_comments(self, video_id: str, cursor: int = 0) -> list[CommentItem]:
        if not settings.kuaishou_comment_list_path:
            return []
        async with client() as http:
            response = await http.get(
                f"{self.base}{settings.kuaishou_comment_list_path}",
                params={
                    "app_id": settings.kuaishou_app_id,
                    "access_token": self.credentials.access_token,
                    "photo_id": video_id,
                    "cursor": cursor,
                    "count": 50,
                },
            )
            data = await checked_json(response, success_code=1)
        raw_items = data.get("comments") or data.get("data", {}).get("comments") or []
        items: list[CommentItem] = []
        for item in raw_items:
            user_id = str(item.get("user_id") or item.get("open_id") or "")
            created = int(item.get("create_time") or item.get("timestamp") or 0)
            items.append(
                CommentItem(
                    comment_id=str(item.get("comment_id") or item.get("id") or ""),
                    user_id=user_id,
                    user_name=str(item.get("user_name") or item.get("nickname") or user_id),
                    user_avatar=item.get("avatar"),
                    content=str(item.get("content") or item.get("message") or ""),
                    created_at=datetime.fromtimestamp(created, tz=timezone.utc),
                )
            )
        return [item for item in items if item.comment_id]

    async def reply_comment(self, video_id: str, comment_id: str, content: str) -> None:
        if not settings.kuaishou_comment_reply_path:
            raise IntegrationNotConfigured("快手评论回复能力需要单独申请并配置接口路径")
        async with client() as http:
            response = await http.post(
                f"{self.base}{settings.kuaishou_comment_reply_path}",
                params={
                    "app_id": settings.kuaishou_app_id,
                    "access_token": self.credentials.access_token,
                },
                json={
                    "photo_id": video_id,
                    "comment_id": comment_id,
                    "content": content,
                },
            )
            await checked_json(response, success_code=1)

    async def get_video_metrics(self, video_id: str) -> dict[str, int | bool | str]:
        async with client() as http:
            response = await http.get(
                f"{self.base}/openapi/photo/info",
                params={
                    "app_id": settings.kuaishou_app_id,
                    "access_token": self.credentials.access_token,
                    "photo_id": video_id,
                },
            )
            data = await checked_json(response, success_code=1)
        item = data.get("video_info") or data.get("photo_info") or data.get("data", {})
        return {
            "views": int(item.get("view_count") or item.get("play_count") or 0),
            "likes": int(item.get("like_count") or 0),
            "comments": int(item.get("comment_count") or 0),
            "shares": int(item.get("share_count") or 0),
            "pending_review": bool(item.get("pending", False)),
        }
