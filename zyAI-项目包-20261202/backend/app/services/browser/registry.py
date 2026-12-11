from __future__ import annotations


def get_browser_publisher(platform: str):
    """延迟导入：父侧进程（uvicorn/celery）不需要 playwright 就能 import 本包。"""
    if platform == "douyin":
        from app.services.browser.douyin import DouyinPublisher

        return DouyinPublisher()
    if platform == "kuaishou":
        from app.services.browser.kuaishou import KuaishouPublisher

        return KuaishouPublisher()
    if platform == "wechat":
        from app.services.browser.channels import ChannelsPublisher

        return ChannelsPublisher()
    if platform == "xiaohongshu":
        from app.services.browser.xiaohongshu import XiaohongshuPublisher

        return XiaohongshuPublisher()
    raise ValueError(f"不支持的浏览器发布平台: {platform}")
