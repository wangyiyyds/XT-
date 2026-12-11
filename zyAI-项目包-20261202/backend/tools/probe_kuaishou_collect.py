"""快手作品管理页采集探针：抓列表 XHR JSON + 行容器 DOM 类名，为 collect_metrics 定选型。

用法（cwd=backend）：
    .venv/Scripts/python.exe tools/probe_kuaishou_collect.py
产物：.local/diag/kuaishou-collect-probe.json
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.services.browser import runtime  # noqa: E402
from app.services.browser.kuaishou import SELECTORS  # noqa: E402
from app.services.browser.profile_lock import acquire_profile_lock  # noqa: E402
from app.services.browser.stealth import ensure_ascii_driver, human_sleep, launch_context  # noqa: E402

DIAG_DIR = BACKEND / ".local" / "diag"
DIAG_DIR.mkdir(parents=True, exist_ok=True)
PROFILE_DIR = runtime.profile_dir_for("kuaishou-16")

# 行容器识别：含"已发布"且自身没有更小的“已发布”子节点（最内层行块），输出类名链
ROW_JS = """() => {
    const out = [];
    for (const el of document.querySelectorAll("div, li, tr")) {
        const t = el.innerText || "";
        if (!t.includes("已发布") || t.length > 400) continue;
        let hasInner = false;
        for (const c of el.querySelectorAll("div, li, tr")) {
            const ct = c.innerText || "";
            if (ct.includes("已发布") && ct.length < t.length) { hasInner = true; break; }
        }
        if (hasInner) continue;
        const chain = [];
        let node = el;
        for (let i = 0; i < 6 && node; i += 1) {
            chain.push({
                tag: node.tagName,
                cls: (node.className || "").toString().slice(0, 160),
                kids: node.childElementCount,
            });
            node = node.parentElement;
        }
        out.push({
            chain,
            text: t.replace(/\\s+/g, " ").slice(0, 200),
            anchors: Array.from(el.querySelectorAll("a")).map((a) => a.href).slice(0, 5),
            html: el.outerHTML.slice(0, 2000),
        });
        if (out.length >= 4) break;
    }
    const bodyHead = (document.body.innerText || "").replace(/\\s+/g, " ").slice(0, 400);
    return { url: location.href, rows: out, bodyHead };
}"""


def main() -> int:
    report: dict = {"started_at": time.strftime("%F %T"), "apis": [], "bodies": []}
    ensure_ascii_driver()
    from playwright.sync_api import sync_playwright

    with acquire_profile_lock(PROFILE_DIR), sync_playwright() as pw:
        ctx = launch_context(pw, PROFILE_DIR)
        page = ctx.new_page()

        def on_response(resp) -> None:
            try:
                url = resp.url
                if "cp.kuaishou.com" not in url:
                    return
                ctype = (resp.headers or {}).get("content-type", "")
                if "json" not in ctype:
                    return
                report["apis"].append({"url": url[:220], "status": resp.status})
                body = resp.text()
                low = body.lower()
                if any(k in low for k in ("play", "view", "like", "worklist", "story")):
                    report["bodies"].append({"url": url[:220], "body": body[:3000]})
            except Exception:  # noqa: BLE001
                pass

        page.on("response", on_response)
        try:
            page.goto(SELECTORS["manage_url"], wait_until="domcontentloaded")
            human_sleep(9.0, 12.0)
            if "login" in (page.url or "").lower():
                report["error"] = "登录态失效"
            else:
                report["probe"] = page.evaluate(ROW_JS)
                (DIAG_DIR / "kuaishou-managed-rows.html").write_text(
                    page.content(), encoding="utf-8"
                )
        except Exception as exc:  # noqa: BLE001
            report["error"] = f"{type(exc).__name__}: {exc}"
        finally:
            ctx.close()

    out = DIAG_DIR / "kuaishou-collect-probe.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"saved {out}")
    print(json.dumps({k: report.get(k) for k in ("error", "apis")}, ensure_ascii=False)[:1500])
    return 0 if "error" not in report else 1


if __name__ == "__main__":
    sys.exit(main())
