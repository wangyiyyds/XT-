"""快手作品管理页只读探针：确认最新作品的真实状态（审核中/已发布）+ 捞视频链接。

用法（cwd=backend）：
    .venv/Scripts/python.exe -I tools/diag_kuaishou_manage.py
产物：.local/diag/kuaishou-manage.json + kuaishou-manage.png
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

CARD_JS = """() => {
    const vis = (el) => { const r = el.getBoundingClientRect(); return r.width>0 && r.height>0; };
    const cards = [];
    for (const a of document.querySelectorAll("a[href*='/short-video/'], a[href*='gifshow.com']")) {
        let host = a;
        for (let i=0; i<5 && host.parentElement; i++) {
            host = host.parentElement;
            if (host.innerText && host.innerText.length > 8) break;
        }
        cards.push({
            href: a.href,
            text: (host.innerText || '').replace(/\\s+/g, ' ').slice(0, 160),
            visible: vis(a),
        });
    }
    return { url: location.href, title: document.title, bodyHead: (document.body.innerText||'').replace(/\\s+/g,' ').slice(0,300), cards: cards.slice(0, 8) };
}"""


def main() -> int:
    report: dict = {"started_at": time.strftime("%F %T")}
    ensure_ascii_driver()
    from playwright.sync_api import sync_playwright

    with acquire_profile_lock(PROFILE_DIR), sync_playwright() as pw:
        ctx = launch_context(pw, PROFILE_DIR)
        page = ctx.new_page()
        try:
            page.goto(SELECTORS["manage_url"], wait_until="domcontentloaded")
            human_sleep(4.0, 6.0)
            if "login" in (page.url or "").lower():
                report["error"] = "登录态失效"
            else:
                report["probe"] = page.evaluate(CARD_JS)
            page.screenshot(path=str(DIAG_DIR / "kuaishou-manage.png"), full_page=True)
        except Exception as exc:  # noqa: BLE001
            report["error"] = f"{type(exc).__name__}: {exc}"
        finally:
            ctx.close()

    out = DIAG_DIR / "kuaishou-manage.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False)[:1800].encode("utf-8", "replace").decode("utf-8"))
    return 0 if "error" not in report else 1


if __name__ == "__main__":
    sys.exit(main())
