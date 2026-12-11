"""小红书发布按钮脱靶诊断（只测量、绝不点击发布）。

复用真实 profile（账号10）与缓存的成片，把发布页带到"已上传+已填标题"的编辑器状态，然后：
① JS 探测 xhs-publish-btn 的 shadowRoot（open 时直接量内部真按钮盒子）；
② shadow closed 时用 CDP DOM.getDocument(pierce=True) 穿透，拿真按钮的 outerHTML+盒子；
③ 对现有代码各候选点击点做 elementFromPoint 命中测试，输出"点到的到底是什么元素"。

用法（cwd=backend，虚拟环境）：
    .venv/Scripts/python.exe -I tools/diag_xhs_publish_btn.py
产物：.local/diag/xhs-btn-report.json + .local/diag/editor.png + .local/diag/bottom.png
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
from app.services.browser.helpers import find_first, upload_file, wait_first, wait_progress_settled  # noqa: E402
from app.services.browser.profile_lock import acquire_profile_lock  # noqa: E402
from app.services.browser.stealth import ensure_ascii_driver, launch_context, human_sleep, human_type  # noqa: E402
from app.services.browser.xiaohongshu import SELECTORS, XiaohongshuPublisher  # noqa: E402

DIAG_DIR = BACKEND / ".local" / "diag"
DIAG_DIR.mkdir(parents=True, exist_ok=True)
PROFILE_DIR = runtime.profile_dir_for("xiaohongshu-10")
VIDEO = BACKEND / ".local" / "video-jobs" / "publish-3" / "video.mp4"
TITLE = "诊断探针勿发布"


PROBE_JS = """() => {
    const host = document.querySelector('xhs-publish-btn');
    if (!host) return { host: null };
    const hb = host.getBoundingClientRect();
    const out = {
        host: { x: hb.x, y: hb.y, w: hb.width, h: hb.height },
        attrs: {},
        shadow: null,
        buttons: [],
        pointHits: {},
    };
    for (const a of host.attributes) out.attrs[a.name] = a.value;
    const root = host.shadowRoot;
    out.shadow = root ? 'open' : (host.shadowRoot === null ? 'closed-or-null' : '?');
    if (root) {
        out.innerHTMLSample = (root.innerHTML || '').slice(0, 1200);
        for (const n of root.querySelectorAll('button,[role="button"],div,span')) {
            const t = (n.textContent || '').trim();
            if (!t || (t !== '发布' && t !== '暂存离开' && !t.includes('发布'))) continue;
            const b = n.getBoundingClientRect();
            if (!b.width || !b.height) continue;
            const cs = getComputedStyle(n);
            out.buttons.push({
                tag: n.tagName, text: t.slice(0, 12),
                x: b.x, y: b.y, w: b.width, h: b.height,
                cx: b.x + b.width / 2, cy: b.y + b.height / 2,
                pointerEvents: cs.pointerEvents, disabled: n.disabled === true,
            });
        }
    }
    const pts = {
        guess_80_50: [hb.x + hb.width * 0.80, hb.y + hb.height * 0.50],
        guess_80_85: [hb.x + hb.width * 0.80, hb.y + hb.height * 0.85],
        guess_50_50: [hb.x + hb.width * 0.50, hb.y + hb.height * 0.50],
    };
    for (const [k, [x, y]] of Object.entries(pts)) {
        const el = document.elementFromPoint(x, y);
        out.pointHits[k] = el
            ? { tag: el.tagName, cls: (el.className || '').toString().slice(0, 80),
                text: (el.textContent || '').trim().slice(0, 24), isHost: el === host }
            : null;
    }
    out.viewport = { w: innerWidth, h: innerHeight, dpr: devicePixelRatio };
    out.scrollY = scrollY;
    return out;
}"""


def cdp_probe(page) -> dict:
    """② closed shadow 兜底：CDP 穿透拿子树，找文本含'发布'的节点及盒子。"""
    cdp = page.context.new_cdp_session(page)
    try:
        doc = cdp.send("DOM.getDocument", {"depth": -1, "pierce": True})
        host_id = None

        def find_host(node):
            nonlocal host_id
            if node.get("backendNodeId") and (node.get("nodeType") == 1) and node.get("nodeName", "").lower() == "xhs-publish-btn":
                host_id = node["backendNodeId"]
                return True
            for child in node.get("children", []) + node.get("shadowRoots", []) + node.get("pseudoElements", []):
                if find_host(child):
                    return True
            return False

        find_host(doc["root"])
        if host_id is None:
            return {"found": False}
        nodes = []

        def walk(node):
            if node.get("nodeType") == 1:
                nodes.append(node)
            for child in node.get("children", []) + node.get("shadowRoots", []):
                walk(child)

        host_node = None

        def get_host_node(node):
            nonlocal host_node
            if node.get("backendNodeId") == host_id:
                host_node = node
                return True
            for child in node.get("children", []) + node.get("shadowRoots", []):
                if get_host_node(child):
                    return True
            return False

        get_host_node(doc["root"])
        if host_node:
            walk(host_node)
        result = {"found": True, "hostBackendId": host_id, "candidates": []}
        for n in nodes:
            try:
                html = cdp.send("DOM.getOuterHTML", {"backendNodeId": n["backendNodeId"]})["outerHTML"]
            except Exception:
                continue
            if n["backendNodeId"] == host_id:
                continue
            text = "".join(html.split(">")[1:-1]).replace("<", "").replace(">", "")
            if "发布" in text and len(html) < 3000:
                try:
                    box = cdp.send("DOM.getBoxModel", {"backendNodeId": n["backendNodeId"]})
                    q = box["model"]["content"]
                    x1, y1, x2, y2 = q[0], q[1], q[4], q[5]
                    result["candidates"].append({
                        "tag": n.get("nodeName"), "cx": (x1 + x2) / 2, "cy": (y1 + y2) / 2,
                        "w": x2 - x1, "h": y2 - y1, "html": html[:300],
                    })
                except Exception:
                    result["candidates"].append({"tag": n.get("nodeName"), "html": html[:300]})
        return result
    finally:
        cdp.detach()


def main() -> int:
    report: dict = {"started_at": time.strftime("%F %T"), "steps": []}
    ensure_ascii_driver()
    from playwright.sync_api import sync_playwright

    with acquire_profile_lock(PROFILE_DIR), sync_playwright() as pw:
        ctx = launch_context(pw, PROFILE_DIR)
        page = ctx.new_page()
        pub = XiaohongshuPublisher()
        try:
            page.goto(SELECTORS["publish_url"], wait_until="domcontentloaded")
            report["steps"].append(f"goto ok, url={page.url}")
            if "/login" in page.url:
                report["error"] = "登录态失效，需重新扫码"
                return 2
            pub._dismiss_modals(page)
            if find_first(page, SELECTORS["file_input"], per_timeout_ms=2500, state="attached") is None:
                tab = find_first(page, ["div.creator-tab:has-text('上传视频')", "text=上传视频"], per_timeout_ms=4000)
                if tab is not None:
                    tab.evaluate("el => el.click()")
                human_sleep(1.0, 2.0)
            upload_file(page, SELECTORS["file_input"], str(VIDEO))
            report["steps"].append("video uploaded, waiting editor…")
            wait_progress_settled(page, SELECTORS["upload_done"], timeout_s=420)
            human_sleep(1.5, 2.5)
            title_loc = wait_first(page, SELECTORS["title_input"], timeout_ms=20000)
            human_type(title_loc, TITLE)
            report["steps"].append("title typed")

            probe = page.evaluate(PROBE_JS)
            report["js_probe"] = probe
            if probe.get("shadow") != "open" and probe and probe.get("host"):
                report["cdp_probe"] = cdp_probe(page)

            page.screenshot(path=str(DIAG_DIR / "editor.png"), full_page=False)
            hb = (probe.get("host") or {})
            if hb:
                page.screenshot(
                    path=str(DIAG_DIR / "bottom.png"),
                    clip={"x": max(0, hb["x"]), "y": max(0, hb["y"] - 20),
                          "width": min(hb["w"], 1400), "height": min(hb["h"] + 40, 400)},
                )
                report["bottom_clip"] = True
        except Exception as exc:  # noqa: BLE001
            report["error"] = f"{type(exc).__name__}: {exc}"
            try:
                page.screenshot(path=str(DIAG_DIR / "error.png"))
            except Exception:
                pass
        finally:
            ctx.close()

    out = DIAG_DIR / "xhs-btn-report.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"report → {out}")
    print(json.dumps({k: report.get(k) for k in ("error", "steps")}, ensure_ascii=False, indent=2))
    return 0 if "error" not in report else 1


if __name__ == "__main__":
    sys.exit(main())
