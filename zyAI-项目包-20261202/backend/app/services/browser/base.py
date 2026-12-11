from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from app.services.browser.errors import BrowserFlowError

# 浏览器账号展示名占位符（建号时写入）；扫码成功后 profile_info 抓到昵称则回填真名，
# 抓不到（选择器漂移）时由 login_flow 兜底成"平台名·已登录"，避免账号明明有效
# 列表里却永远显示"待扫码账号"（2026-12-10 用户反馈）。
PLACEHOLDER_NICKNAME = "待扫码账号"

PLATFORM_LABELS = {
    "douyin": "抖音",
    "kuaishou": "快手",
    "wechat": "视频号",
    "xiaohongshu": "小红书",
}


def as_utc(value: datetime | None) -> datetime | None:
    """SQLite 会把 DateTime(timezone=True) 存成裸字符串（时区标记丢失），读出来是 naive；
    PG 读出来是 aware。所有对"从库里读出的 datetime"做算术前必须过这里，
    否则 utc_now() - dt 直接 TypeError（executor 曾踩过）。"""
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


@dataclass
class LoginCheck:
    logged_in: bool
    reason: str = ""


@dataclass
class ProfileInfo:
    platform_uid: str = ""
    nickname: str = ""
    avatar: str = ""


@dataclass
class PublishOutcome:
    video_id: str = ""
    video_url: str = ""
    pending_review: bool = False
    metrics: dict[str, Any] = field(default_factory=dict)


@dataclass
class MetricsRow:
    platform_video_id: str = ""
    title: str = ""
    views: int = 0
    likes: int = 0
    comments: int = 0
    shares: int = 0


class BrowserPublisher(ABC):
    """平台创作者后台的页面流程定义（sync Playwright 对象上执行）。

    约定：
    - 选择器集中在各平台模块顶部 SELECTORS dict，配 FLOW_VERSION 常量；
      平台改版导致超时由 runner 统一兜底为 selector_drift + 全页截图/HTML dump。
    - 方法内部主动区分错误类别（登录失效/滑块/需人工），其余抛 Playwright 异常即可。
    - logged_in/collect_metrics 等以 context 为入参：自行 page = ctx.new_page() 并负责关闭。
    """

    platform: str = ""
    login_url: str = ""
    upload_url: str = ""
    manage_url: str = ""
    flow_version: int = 1
    # runner 启动时注入：失败截图/HTML 落盘目录
    job_dir: Any = None

    # ---------- 登录 ----------
    @abstractmethod
    def open_login_page(self, page: Any) -> None:
        """打开登录页并切到"扫码登录"标签（若平台默认不是扫码页）。"""

    @abstractmethod
    def capture_qr(self, page: Any) -> bytes | None:
        """截取当前二维码元素 PNG bytes；尚未渲染出二维码返回 None。"""

    def refresh_qr_if_expired(self, page: Any) -> None:
        """二维码过期遮罩（如小红书 60s/视频号 2min）：点"更新/刷新"。默认无操作。"""

    def is_scanned(self, page: Any) -> bool:
        """页面是否出现"已扫描，请在手机上确认"。默认 False。"""
        return False

    def captcha_detected(self, page: Any) -> bool:
        """登录/发布过程是否弹了人工验证（滑块等）。检测到应抛 captcha，绝不自动拖动。"""
        return False

    @abstractmethod
    def logged_in(self, ctx: Any) -> LoginCheck:
        """cookie + DOM 双判据。"""

    def profile_info(self, ctx: Any) -> ProfileInfo:
        """登录成功后提取真实 uid/nickname/avatar（尽力而为，可留空）。"""
        return ProfileInfo()

    # ---------- 发布 ----------
    @abstractmethod
    def publish(
        self,
        ctx: Any,
        *,
        video_path: str,
        cover_path: str,
        title: str,
        hashtags: list[str],
    ) -> PublishOutcome:
        """上传视频→填标题话题封面→点发布→回落地页取 id/url。"""

    # ---------- 回采 ----------
    @abstractmethod
    def collect_metrics(self, ctx: Any) -> list[MetricsRow]:
        """作品管理页逐行解析播放/点赞/评论/分享。"""

    def fetch_interactions(self, ctx: Any, record: dict[str, Any]) -> dict[str, Any] | None:
        """互动采集预留口（下期实现）：返回 None 即跳过。"""
        return None

    def collect_dm_stats(self, ctx: Any) -> dict[str, Any] | None:
        """账号级私信监控数据（探针实证 2026-12-11）：

        返回 {"kind": "unread"|"chats_30d", "value": int, ...}；None=本轮没取到（本平台无该数据源时
        直接返回 None）。产品口径是「只显示未读」，新平台一律优先取未读数，别再自造第三套统计口径。
        注意私信是账号级会话指标，平台不提供按作品归因，只用于平台账号卡展示。
        """
        return None


_NUMBER_RE = re.compile(r"([\d.]+)\s*([万wW])?")


def to_number(text: str | None) -> int:
    """'1.2万'/'3,456'/'10w+'/'-' → int；解析失败返回 0（回采容错）。"""
    if not text:
        return 0
    text = text.strip().replace(",", "").replace("，", "")
    match = _NUMBER_RE.search(text)
    if not match:
        return 0
    try:
        value = float(match.group(1))
    except ValueError:
        return 0  # 裸 "."（如 www 域名里的点）等畸形匹配按 0 处理，回采不炸
    if match.group(2):
        value *= 10_000
    return int(value)


def clean_title(text: str | None) -> str:
    if not text:
        return ""
    return re.sub(r"\s+", " ", text).strip()


def require(outcome: PublishOutcome) -> PublishOutcome:
    if not outcome.video_url and not outcome.video_id:
        raise BrowserFlowError("selector_drift", "发布流程走完但未能解析作品链接/ID")
    return outcome
