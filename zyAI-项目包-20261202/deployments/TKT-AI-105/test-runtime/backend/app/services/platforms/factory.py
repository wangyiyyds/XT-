from __future__ import annotations

from app.services.platforms.base import AccountCredentials, PlatformAdapter
from app.services.platforms.douyin import DouyinAdapter
from app.services.platforms.kuaishou import KuaishouAdapter
from app.services.platforms.wechat import WechatVideoAdapter


def get_platform_adapter(
    platform: str,
    credentials: AccountCredentials,
) -> PlatformAdapter:
    adapters = {
        "douyin": DouyinAdapter,
        "kuaishou": KuaishouAdapter,
        "wechat": WechatVideoAdapter,
    }
    try:
        return adapters[platform](credentials)
    except KeyError as exc:
        raise ValueError(f"不支持的平台：{platform}") from exc

