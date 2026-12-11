"""单平台私信深探针：进私信/消息页,全量截 JSON 接口 + 点「私信」导航,定数据源选型。

用法（cwd=backend,账号 id 用平台当前 active 浏览器账号）：
    .venv/Scripts/python.exe -X utf8 tools/probe_dm_deep.py douyin 11
    .venv/Scripts/python.exe -X utf8 tools/probe_dm_deep.py kuaishou 16
    .venv/Scripts/python.exe -X utf8 tools/probe_dm_deep.py xiaohongshu 10
    .venv/Scripts/python.exe -X utf8 tools/probe_dm_deep.py wechat 15
产物：.local/diag/dm-deep-<platform>.json / .png
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.services.browser import runtime  # noqa: E402
from app.services.browser.profile_lock import acquire_profile_lock  # noqa: E402
from app.services.browser.stealth import ensure_ascii_driver, human_sleep, launch_context  # noqa: E402

DIAG_DIR = BACKEND / ".local" / "diag"
DIAG_DIR.mkdir(parents=True, exist_ok=True)

CONFIG = {
    "douyin": {
        "entry": "https://creator.douyin.com/creator-micro/interaction/message",
        "click_texts": ["私信"],
    },
    "kuaishou": {
        "entry": "https://cp.kuaishou.com",
        "click_texts": ["互动管理", "私信"],
    },
    "xiaohongshu": {
        "entry": "https://www.xiaohongshu.com/notification",
        "click_texts": ["私信"],
    },
    "wechat": {
        "entry": "https://channels.weixin.qq.com/platform",
        "click_texts": [],
        "js_click_texts": ["私信", "消息中心"],
    },
}

NAV_JS = """() => {
    const hits = [];
    for (const el of document.querySelectorAll("a, span, div, li, tab, .tabs-tab")) {
        const t = (el.innerText || "").trim();
        if (t && t.length <= 6 && (t.includes("私信") || t.includes("消息"))) {
            if (el.childElementCount === 0) hits.push(t);
        }
    }
    return Array.from(new Set(hits)).slice(0, 10);
}"""

BODY_JS = """() => (document.body ? document.body.innerText.replace(/\\s+/g, " ").slice(0, 1200) : "")"""

# shadow DOM 穿透：视频号助手导航在 open shadow root 里，常规 locator 点不到（2026-12-11 实测）
JS_CLICK_TEXT = """(text) => {
    const walk = (root) => {
        for (const el of root.querySelectorAll("*")) {
            const own = Array.from(el.childNodes).filter(n => n.nodeType === 3)
                .map(n => n.textContent).join("").trim();
            if (own === text) {
                (el.closest("[role='button'],a,li,div,span,.tabs-tab") || el).click();
                return true;
            }
            if (el.shadowRoot && walk(el.shadowRoot)) return true;
        }
        return false;
    };
    return walk(document);
}"""


def main() -> int:
    platform = sys.argv[1] if len(sys.argv) > 1 else "douyin"
    account_id = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    cfg = CONFIG[platform]
    report: dict = {"platform": platform, "started_at": time.strftime("%F %T"), "apis": [], "steps": []}

    ensure_ascii_driver()
    from playwright.sync_api import sync_playwright

    profile = runtime.profile_dir_for(f"{platform}-{account_id}")

    with acquire_profile_lock(profile), sync_playwright() as pw:
        ctx = launch_context(pw, profile)
        page = ctx.new_page()

        def on_response(resp) -> None:
            try:
                ctype = (resp.headers or {}).get("content-type", "")
                if "json" not in ctype or resp.status != 200:
                    return
                url = resp.url
                if platform in url.split("/")[2] or resp.url.startswith("https://") and ".".join(url.split("/")[2].split(".")[-3:]).endswith(
                    ("douyin.com", "kuaishou.com", "xiaohongshu.com", "weixin.qq.com")
                ):
                    body = resp.text()[:500]
                    report["apis"].append({"url": url[:220], "body": body})
            except Exception:
                pass

        page.on("response", on_response)
        try:
            page.goto(cfg["entry"], wait_until="domcontentloaded", timeout=45000)
            human_sleep(5.0, 7.0)
            report["steps"].append({"step": "entry", "url": page.url, "nav_texts": page.evaluate(NAV_JS)})
            for text in cfg.get("js_click_texts", []):
                try:
                    hit = page.evaluate(JS_CLICK_TEXT, text)
                    human_sleep(4.0, 6.0)
                    report["steps"].append({"step": f"js-click:{text}", "hit": hit, "url": page.url})
                except Exception as exc:  # noqa: BLE001
                    report["steps"].append({"step": f"js-click:{text}", "error": str(exc)[:120]})
            # 依次点导航里的私信/消息文案（只点纯文本叶子节点,不碰功能按钮）
            for text in cfg["click_texts"]:
                try:
                    target = page.get_by_text(text, exact=True).first
                    target.click(timeout=4000)
                    human_sleep(3.5, 5.5)
                    report["steps"].append({"step": f"click:{text}", "url": page.url})
                except Exception as exc:  # noqa: BLE001
                    report["steps"].append({"step": f"click:{text}", "error": str(exc)[:120]})
            report["body_text"] = page.evaluate(BODY_JS)
            page.screenshot(path=str(DIAG_DIR / f"dm-deep-{platform}.png"))
        except Exception as exc:  # noqa: BLE001
            report["fatal"] = f"{type(exc).__name__}: {exc}"[:200]
        finally:
            ctx.close()

    # 去重接口,按 url 聚合
    seen: set[str] = set()
    deduped = []
    for a in report["apis"]:
        key = a["url"].split("?")[0]
        if key in seen:
            continue
        seen.add(key)
        deduped.append(a)
    report["apis"] = deduped

    out = DIAG_DIR / f"dm-deep-{platform}.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"saved {out}")
    print("steps:", json.dumps(report["steps"], ensure_ascii=False)[:400])
    print("body:", (report.get("body_text") or "")[:400])
    print(f"apis({len(deduped)}):")
    for a in deduped:
        print("  ", a["url"].split("?")[0][:100])
    return 0


if __name__ == "__main__":
    sys.exit(main())
