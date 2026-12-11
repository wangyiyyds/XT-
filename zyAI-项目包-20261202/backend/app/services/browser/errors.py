from __future__ import annotations


# 错误分类 → 上层处置策略（executor 映射文案/状态）
ERROR_KINDS = (
    "login_expired",      # 登录态失效 → waiting_login + 触发重新扫码
    "captcha",            # 弹验证码/滑块 → failed，人工处理，不自动重试
    "blocked",            # 账号受限/风控拦截 → failed，人工处理
    "selector_drift",     # 页面结构变化 → failed + 截图/HTML dump，待维护
    "upload_timeout",     # 上传/发布超时 → failed，可重试
    "profile_locked",     # profile 被占用 → failed，可重试
    "manual_required",    # 平台流程要求人工（如快手首登绑手机）→ failed，指引
    "browser_crash",      # 子进程崩溃/心跳丢失 → failed，可重试
    "unknown",
)


class BrowserFlowError(Exception):
    def __init__(
        self,
        kind: str,
        message: str,
        *,
        screenshot: str | None = None,
        page_dump: str | None = None,
    ) -> None:
        super().__init__(message)
        if kind not in ERROR_KINDS:
            kind = "unknown"
        self.kind = kind
        self.message = message
        self.screenshot = screenshot
        self.page_dump = page_dump
