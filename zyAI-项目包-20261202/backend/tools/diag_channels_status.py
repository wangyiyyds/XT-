"""视频号作品状态只读探针：从 /platform 首页进入最新作品，读真实审核状态并捞链接。

视频号审核中的作品也会出现在列表——必须读页面角标/详情页文本，不能以"在列表里=已过审"。
链路：/platform → 点侧栏"内容管理"（或直接找作品卡）→ 点标题"东城"卡 → 详情页。
用法（cwd=backend）：.venv/Scripts/python.exe -I tools/diag_channels_status.py
产物：.local/diag/channels-status.json + channels-status.png
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.services.browser import runtime  # noqa: E402
from app.services.browser.helpers import find_first  # noqa: E402
from app.services.browser.profile_lock import acquire_profile_lock  # noqa: E402
from app.services.browser.stealth import ensure_ascii_driver, human_sleep, launch_context  # noqa: E402

DIAG_DIR = BACKEND / ".local" / "diag"
DIAG_DIR.mkdir(parents=True, exist_ok=True)
PROFILE_DIR = runtime.profile_dir_for("wechat-15")

WALK_JS = """() => {
    const out = [];
    const links = [];
    const walk = (root) => {
        for (const n of root.querySelectorAll('*')) {
            if (n.shadowRoot) walk(n.shadowRoot);
        }
        for (const n of root.querySelectorAll('div,span,a')) {
            const t = (n.innerText || '').trim();
            if (!t || t.length > 240) continue;
            if (/东城|审核|已发布|待发布|仅自己可见|未通过|违规|公开/.test(t)) {
                out.push({ tag: n.tagName, len: t.length, text: t.replace(/\\s+/g, ' ').slice(0, 200) });
            }
            if (out.length > 60) return;
        }
        for (const a of root.querySelectorAll("a[href]")) {
            const h = a.href || '';
            if (h.includes('feed') || h.includes('poster') || h.includes('pages/c')) {
                links.push({ href: h.slice(0, 160), text: (a.innerText || '').trim().slice(0, 60) });
            }
        }
    };
    walk(document);
    return { url: location.href, body: (document.body.innerText || '').replace(/\\s+/g, ' ').slice(0, 500), hits: out.slice(0, 30), links: links.slice(0, 8) };
}"""


def poll_probe(page, tries=10):
    probe = None
    for _ in range(tries):
        time.sleep(2.0)
        probe = page.evaluate(WALK_JS)
        if probe.get("hits"):
            return probe
    return probe


def main() -> int:
    report: dict = {"started_at": time.strftime("%F %T"), "steps": []}
    ensure_ascii_driver()
    from playwright.sync_api import sync_playwright

    with acquire_profile_lock(PROFILE_DIR), sync_playwright() as pw:
        ctx = launch_context(pw, PROFILE_DIR)
        page = ctx.new_page()
        try:
            page.goto("https://channels.weixin.qq.com/platform", wait_until="domcontentloaded")
            human_sleep(3.0, 5.0)
            page.keyboard.press("Escape")
            if "login" in (page.url or "").lower():
                report["error"] = "登录态失效"
                return 2
            report["steps"].append(f"home url={page.url}")
            # 侧栏进"内容管理"（找不到就直接在首页轮询——最新视频也在首页列表区）
            nav = find_first(page, ["text=内容管理", "text=动态管理", "text=视频管理"], per_timeout_ms=2000)
            if nav is not None:
                try:
                    nav.click()
                    report["steps"].append("clicked 内容管理")
                except Exception:
                    pass
                human_sleep(1.5, 3.0)
            probe = poll_probe(page)
            report["manage"] = probe
            card = find_first(page, ["text=东城"], per_timeout_ms=2000)
            if card is not None:
                try:
                    card.click()
                    human_sleep(3.0, 5.0)
                    report["detail"] = page.evaluate(WALK_JS)
                    report["steps"].append(f"opened detail url={page.url}")
                except Exception as exc:  # noqa: BLE001
                    report["steps"].append(f"detail click failed: {exc}")
            page.screenshot(path=str(DIAG_DIR / "channels-status.png"), full_page=True)
        except Exception as exc:  # noqa: BLE001
            report["error"] = f"{type(exc).__name__}: {exc}"
        finally:
            ctx.close()

    out = DIAG_DIR / "channels-status.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("written", out)
    return 0 if "error" not in report else 1


if __name__ == "__main__":
    sys.exit(main())
