from __future__ import annotations

from pathlib import Path

from app.config import settings
from app.services.errors import ExternalServiceError, IntegrationNotConfigured
from app.services.platforms.base import (
    CommentItem,
    PlatformAdapter,
    PublishResult,
)
from app.services.platforms.http import checked_json, client


class WechatVideoAdapter(PlatformAdapter):
    platform = "wechat"

    async def upload_and_publish(
        self,
        video_path: Path,
        cover_path: Path,
        title: str,
        hashtags: list[str],
    ) -> PublishResult:
        if settings.wechat_publish_mode != "official":
            raise IntegrationNotConfigured("视频号当前采用手动发布交接")
        if not all(
            (
                settings.wechat_api_base,
                settings.wechat_access_token,
                settings.wechat_upload_path,
                settings.wechat_publish_path,
            )
        ):
            raise IntegrationNotConfigured("视频号官方发布参数或专属接口路径不完整")

        base = settings.wechat_api_base.rstrip("/")
        async with client() as http:
            with video_path.open("rb") as video_file:
                upload = await http.post(
                    f"{base}{settings.wechat_upload_path}",
                    params={"access_token": settings.wechat_access_token},
                    files={"media": ("video.mp4", video_file, "video/mp4")},
                )
            upload_data = await checked_json(upload)
            media_id = upload_data.get("media_id") or upload_data.get("data", {}).get("media_id")
            if not media_id:
                raise ExternalServiceError("视频号上传响应缺少 media_id")
            publish = await http.post(
                f"{base}{settings.wechat_publish_path}",
                params={"access_token": settings.wechat_access_token},
                json={
                    "media_id": media_id,
                    "title": title,
                    "hashtags": hashtags,
                },
            )
            publish_data = await checked_json(publish)
        if publish_data.get("errcode", 0) != 0:
            raise ExternalServiceError(str(publish_data.get("errmsg", "视频号发布失败")))
        video_id = publish_data.get("video_id") or publish_data.get("data", {}).get("video_id")
        if not video_id:
            raise ExternalServiceError("视频号发布响应缺少 video_id")
        return PublishResult(
            video_id=str(video_id),
            video_url=publish_data.get("video_url"),
            pending_review=True,
            raw=publish_data,
        )

    async def get_comments(self, video_id: str, cursor: int = 0) -> list[CommentItem]:
        return []

    async def reply_comment(self, video_id: str, comment_id: str, content: str) -> None:
        raise IntegrationNotConfigured("视频号评论回复 API 尚未全面开放")
