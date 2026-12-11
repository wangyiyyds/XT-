"""视频号发布页编辑器时序诊断 v2（只测量、绝不点击发表）。

v1 教训：整个编辑器在 **open shadow root** 里，顶层 document.querySelectorAll 什么都看不见，
而 Playwright 的 CSS 引擎会自动穿透 open shadow——所以发布器能命中"短标题" input。
v2 用 shadow-walking 的 JS，按时间轴记录：
① 上传后各阶段哪个 upload_done 判据先命中（怀疑 div[class*='editor'] 在上传中就误报完成）；
② 描述框（contenteditable）/短标题 input 何时存在、何时 enabled/editable；
③ "发表"按钮何时出现/可用。

用法（cwd=backend）：
    .venv/Scripts/python.exe -I tools/diag_channels_editor.py
产物：.local/diag/channels-editor-report.json + channels-initial.png + channels-final.png
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.config import settings  # noqa: E402
from app.services.browser import runtime  # noqa: E402
from app.services.browser.channels import SELECTORS, ChannelsPublisher  # noqa: E402
from app.services.browser.helpers import find_first, has_any, upload_file  # noqa: E402
from app.services.browser.profile_lock import acquire_profile_lock  # noqa: E402
from app.services.browser.stealth import ensure_ascii_driver, human_sleep, launch_context  # noqa: E402

DIAG_DIR = BACKEND / ".local" / "diag"
DIAG_DIR.mkdir(parents=True, exist_ok=True)
PROFILE_DIR = runtime.profile_dir_for("wechat-15")
VIDEO = BACKEND / ".local" / "video-jobs" / "publish-5" / "video.mp4"

SNAPSHOT_JS = """() => {
    const vis = (el) => {
        const r = el.getBoundingClientRect();
        const cs = getComputedStyle(el);
        return r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none';
    };
    const hosts = [];
    const walk = (root, path) => {
        for (const n of root.querySelectorAll('*')) {
            if (n.shadowRoot) walk(n.shadowRoot, path + '>{' + n.tagName.toLowerCase() + '}');
        }
        for (const n of root.querySelectorAll("input,textarea,[contenteditable],[class*='editor'],button")) {
            const t = (n.textContent || '').trim().slice(0, 12);
            hosts.push({
                at: path + '>' + (n.id || n.className || n.tagName).toString().slice(0, 50),
                tag: n.tagName,
                ce: n.getAttribute('contenteditable') || '',
                ph: (n.getAttribute('placeholder') || '').slice(0, 40),
                accept: (n.getAttribute('accept') || '').slice(0, 40),
                disabled: n.disabled === true || n.getAttribute('disabled') !== null,
                visible: vis(n),
                text: n.tagName === 'BUTTON' ? t : '',
            });
        }
    };
    walk(document, 'doc');
    const text = (document.body.innerText || '').replace(/\\s+/g, ' ').slice(0, 200);
    return { url: location.href, count: hosts.length, hosts: hosts.slice(0, 120), bodyText: text };
}"""

KEY_SELECTORS = {
    "desc_any_ce": "div[contenteditable]",
    "desc_ce_true": "div[contenteditable='true']",
    "short_title": "input[placeholder*='标题']",
    "publish_btn": "button:has-text('发表')",
    "editor_class": "div[class*='editor']",
    "reedit_text": "text=重新编辑",
}


def main() -> int:
    report: dict = {"started_at": time.strftime("%F %T"), "selector_clock": {}, "timeline": []}
    ensure_ascii_driver()
    from playwright.sync_api import sync_playwright

    with acquire_profile_lock(PROFILE_DIR), sync_playwright() as pw:
        ctx = launch_context(pw, PROFILE_DIR)
        page = ctx.new_page()
        pub = ChannelsPublisher()
        try:
            page.goto(SELECTORS["create_url"], wait_until="domcontentloaded")
            human_sleep(2.0, 3.0)
            if "login" in (page.url or "").lower() or "qrcode" in (page.url or "").lower():
                report["error"] = "登录态失效（重定向到登录页），需重新扫码"
                return 2
            pub._dismiss_overlays(page)
            s0 = page.evaluate(SNAPSHOT_JS)
            report["initial"] = s0
            page.screenshot(path=str(DIAG_DIR / "channels-initial.png"), full_page=True)

            upload_file(page, SELECTORS["file_input"], str(VIDEO))
            t0 = time.monotonic()
            report["timeline"].append({"t": 0.0, "event": "set_input_files done"})

            for i in range(150):  # 最多 300s
                time.sleep(2.0)
                t = round(time.monotonic() - t0, 1)
                for name, sel in KEY_SELECTORS.items():
                    if name in report["selector_clock"]:
                        continue
                    try:
                        loc = page.locator(sel).first
                        cnt = page.locator(sel).count()
                        if cnt:
                            try:
                                loc.wait_for(state="visible", timeout=400)
                                v = True
                            except Exception:
                                v = False
                            report["selector_clock"][name] = {"t": t, "count": cnt, "visible": v}
                    except Exception:
                        pass
                s = page.evaluate(SNAPSHOT_JS)
                entry = {"t": t, "elements": s["count"]}
                interesting = [
                    h for h in s["hosts"]
                    if h["tag"] in ("TEXTAREA", "INPUT") and ("标题" in h["ph"] or h["accept"])
                    or (h["ce"] and h["tag"] == "DIV")
                    or (h["tag"] == "BUTTON" and "发表" in h["text"])
                ]
                if interesting:
                    entry["hosts"] = interesting[:12]
                    entry["body"] = s["bodyText"][:120]
                report["timeline"].append(entry)
                if len(report["selector_clock"]) >= 4 and all(
                    report["selector_clock"][k]["visible"] for k in ("desc_any_ce", "publish_btn")
                ):
                    # 再观察 10s 确认稳定
                    time.sleep(10)
                    report["settled_at"] = round(time.monotonic() - t0, 1)
                    break
            s_end = page.evaluate(SNAPSHOT_JS)
            report["final"] = s_end
            page.screenshot(path=str(DIAG_DIR / "channels-final.png"), full_page=True)
        except Exception as exc:  # noqa: BLE001
            report["error"] = f"{type(exc).__name__}: {exc}"
            try:
                page.screenshot(path=str(DIAG_DIR / "channels-error.png"), full_page=True)
            except Exception:
                pass
        finally:
            ctx.close()

    out = DIAG_DIR / "channels-editor-report.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("selector_clock:", json.dumps(report["selector_clock"], ensure_ascii=False))
    print("settled_at:", report.get("settled_at"), "error:", report.get("error"))
    return 0 if "error" not in report else 1


if __name__ == "__main__":
    sys.exit(main())
