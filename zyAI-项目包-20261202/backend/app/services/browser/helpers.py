from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from app.services.browser.stealth import human_sleep


def heartbeat(job_dir: "Path | None", stage: str, extra: dict | None = None) -> None:
    """发布作业阶段心跳（同 runner 登录态格式）：窗口"卡住"时读 state.json 就能看到卡在哪。
    尽力而为,写失败绝不影响主流程。"""
    if job_dir is None:
        return
    try:
        payload = {"pid": os.getpid(), "ts": time.time(), "stage": stage}
        if extra:
            payload.update(extra)
        tmp = job_dir / "state.json.tmp"
        tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        tmp.replace(job_dir / "state.json")
    except Exception:
        pass


def find_first(
    scope: Any,
    selectors: list[str],
    *,
    per_timeout_ms: int = 1200,
    state: str = "visible",
) -> Any | None:
    """按优先级试多个候选选择器，返回第一个可见的 Locator；全不可见返回 None。"""
    for sel in selectors:
        try:
            loc = scope.locator(sel).first
            loc.wait_for(state=state, timeout=per_timeout_ms)
            return loc
        except PlaywrightTimeoutError:
            continue
    return None


def wait_first(
    scope: Any,
    selectors: list[str],
    *,
    timeout_ms: int = 15000,
    state: str = "visible",
) -> Any:
    """等待任一候选出现（总超时），找不到抛 PlaywrightTimeoutError 交由 runner 归类。"""
    deadline = time.monotonic() + timeout_ms / 1000
    per = max(300, min(1500, timeout_ms // max(len(selectors), 1)))
    while time.monotonic() < deadline:
        loc = find_first(scope, selectors, per_timeout_ms=per, state=state)
        if loc is not None:
            return loc
    raise PlaywrightTimeoutError(f"等待元素超时: {selectors}")


def has_any(
    scope: Any, selectors: list[str], *, per_timeout_ms: int = 800, state: str = "visible"
) -> bool:
    return find_first(scope, selectors, per_timeout_ms=per_timeout_ms, state=state) is not None


def click_first(
    scope: Any, selectors: list[str], *, timeout_ms: int = 15000, repeat_guard: bool = True
) -> None:
    from app.services.browser.stealth import human_click

    loc = wait_first(scope, selectors, timeout_ms=timeout_ms)
    if repeat_guard:
        human_sleep(0.2, 0.5)
    human_click(loc)


def upload_file(page: Any, input_selectors: list[str], file_path: str) -> None:
    """找 file input（可能隐藏，用 attached 状态）直接 set_input_files，避开原生文件对话框。"""
    loc = wait_first(page, input_selectors, timeout_ms=20000, state="attached")
    loc.set_input_files(file_path)


def dump_failure(page: Any, job_dir: Path, name: str) -> tuple[str, str]:
    """失败现场：全页截图 + HTML dump，返回相对文件名。"""
    shots = job_dir / "screenshots"
    shots.mkdir(parents=True, exist_ok=True)
    png = shots / f"{name}.png"
    html = shots / f"{name}.html"
    try:
        page.screenshot(path=str(png), full_page=True)
    except Exception:
        pass
    try:
        html.write_text(page.content(), encoding="utf-8")
    except Exception:
        pass
    return f"screenshots/{name}.png", f"screenshots/{name}.html"


def wait_progress_settled(page: Any, done_selectors: list[str], timeout_s: int) -> None:
    """轮询等待上传完成判据（任一出现）；超时归类为 upload_timeout（可重试）。"""
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if has_any(page, done_selectors, per_timeout_ms=600):
            return
        time.sleep(2.0)
    from app.services.browser.errors import BrowserFlowError

    raise BrowserFlowError("upload_timeout", f"上传未在 {timeout_s}s 内完成，可稍后重试")
