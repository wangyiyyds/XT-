from __future__ import annotations

import os
import random
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

from app.config import settings


def ensure_ascii_driver() -> None:
    """Playwright 内置 node 驱动在含非 ASCII 字符的安装路径下会段错误（本机实测：
    项目目录含中文 → node cli.js 直接 crash；同驱动复制到 ASCII 路径即正常）。

    规避：检测到 driver 路径非 ASCII 时，把 driver 目录复制到 %LOCALAPPDATA% 下的
    ASCII 位置，并 monkeypatch 驱动路径解析。只在 runner 子进程启动时调用一次。
    """
    from playwright._impl import _driver, _transport

    node, cli = _driver.compute_driver_executable()
    if str(node).isascii() and str(cli).isascii():
        return

    src = Path(node).parent
    node_name = "node.exe" if os.name == "nt" else "node"
    dest = Path(
        os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()
    ) / "zyai-playwright-driver"
    stamp = dest / ".version"
    try:
        version = subprocess.run(
            [str(node), "--version"], capture_output=True, text=True, timeout=15
        ).stdout.strip()
    except Exception:
        version = "unknown"
    if not (dest / node_name).exists() or (
        not stamp.exists() or stamp.read_text(encoding="utf-8") != version
    ):
        shutil.rmtree(dest, ignore_errors=True)
        dest.mkdir(parents=True, exist_ok=True)
        # 复制 node + package（package 内含 cli.js/browsers.json 等驱动必需文件），
        # 按驱动版本缓存：同版本只拷一次（约 91MB）
        shutil.copy2(src / node_name, dest / node_name)
        shutil.copytree(src / "package", dest / "package", dirs_exist_ok=True)
        stamp.write_text(version, encoding="utf-8")

    node_path = str(dest / node_name)
    cli_path = str(dest / "package" / "cli.js")

    def _patched() -> tuple[str, str]:
        return node_path, cli_path

    # 各模块是 import 时绑定的函数引用，必须逐个替换：
    # _transport 是真正 spawn 驱动的地方（from-import 复制了原函数对象）
    _transport.compute_driver_executable = _patched  # type: ignore[assignment]
    _driver.compute_driver_executable = _patched  # type: ignore[assignment]

# webdriver 痕迹抹除 + plugins/languages/chrome runtime 补形。
# channel=chrome 时 UA 由本机真实 Chrome 决定，不覆盖（覆盖反而与指纹不一致）。
STEALTH_JS = """
Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
Object.defineProperty(navigator, 'languages', {get: () => ['zh-CN', 'zh', 'en']});
Object.defineProperty(navigator, 'plugins', {get: () => [1, 2, 3, 4, 5]});
window.chrome = window.chrome || { runtime: {} };
"""

LAUNCH_ARGS = [
    "--disable-blink-features=AutomationControlled",
    "--no-first-run",
    "--no-default-browser-check",
]


def human_sleep(min_s: float | None = None, max_s: float | None = None) -> None:
    lo = settings.browser_action_delay_min if min_s is None else min_s
    hi = settings.browser_action_delay_max if max_s is None else max_s
    time.sleep(random.uniform(lo, hi))


def human_type(locator: Any, text: str) -> None:
    """逐字输入（60~140ms 抖动），别用 fill()——过快键盘事件是风控特征。

    点击被遮罩/引导气泡吞掉时不要挂满 30s 拖崩整个发布任务（2026-12-10 视频号
    短标题输入框实测）：限时点击失败就退回 JS 滚动+focus 继续打字，拟真度不受影响。
    """
    try:
        locator.click(timeout=8000)
    except Exception:
        locator.evaluate(
            "el => { el.scrollIntoView({ block: 'center' }); el.focus(); }"
        )
    human_sleep(0.15, 0.4)
    for ch in text:
        locator.page.keyboard.type(ch, delay=random.uniform(60, 140) / 1000)
        if random.random() < 0.04:
            time.sleep(random.uniform(0.3, 0.9))


def human_click(locator: Any) -> None:
    """点击前贝塞尔式鼠标移动。locator 必须已可见。

    注意：Playwright 的 Mouse 没有 position 属性（2026-12-09 实跑踩过 AttributeError），
    起点用视口内随机虚拟位置即可——轨迹拟真度不受影响。
    """
    box = locator.bounding_box()
    page = locator.page
    if box:
        x = box["x"] + box["width"] / 2 + random.uniform(-3, 3)
        y = box["y"] + box["height"] / 2 + random.uniform(-3, 3)
        vp = page.viewport_size or {"width": 1440, "height": 900}
        start_x = random.uniform(vp["width"] * 0.3, vp["width"] * 0.7)
        start_y = random.uniform(vp["height"] * 0.3, vp["height"] * 0.7)
        steps = 3
        for i in range(1, steps + 1):
            t = i / steps
            ease = t * t * (3 - 2 * t)
            page.mouse.move(
                start_x + (x - start_x) * ease + random.uniform(-8, 8),
                start_y + (y - start_y) * ease + random.uniform(-8, 8),
            )
            time.sleep(random.uniform(0.03, 0.08))
    locator.click(delay=random.uniform(60, 160))


def launch_context(pw: Any, profile_dir: Path, *, headless: bool | None = None) -> Any:
    """persistent context：profile 目录即登录态。同一目录同时只允许一个实例（外层文件锁保证）。"""
    profile_dir.mkdir(parents=True, exist_ok=True)
    channel = settings.browser_channel if settings.browser_channel != "chromium" else None
    kwargs: dict[str, Any] = {
        "user_data_dir": str(profile_dir),
        "headless": settings.browser_headless if headless is None else headless,
        "args": LAUNCH_ARGS,
        "viewport": {"width": 1440, "height": 900},
        "locale": "zh-CN",
        "timezone_id": "Asia/Shanghai",
        "slow_mo": settings.browser_slow_mo_ms,
        "ignore_default_args": ["--enable-automation"],
    }
    if channel:
        kwargs["channel"] = channel
    ctx = pw.chromium.launch_persistent_context(**kwargs)
    ctx.add_init_script(STEALTH_JS)
    return ctx
