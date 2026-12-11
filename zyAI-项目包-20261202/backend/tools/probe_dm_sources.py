"""四平台私信量数据源探针：进创作者后台找「私信/互动/数据中心」入口，截获相关接口与页面文本。

用法（cwd=backend）：
    .venv/Scripts/python.exe -X utf8 tools/probe_dm_sources.py
产物：.local/diag/dm-probe-<platform>.json / .png

只读浏览，不点击任何写操作按钮。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from sqlalchemy import select  # noqa: E402

from app.database import SessionLocal  # noqa: E402
from app.models import SocialAccount  # noqa: E402
from app.services.browser import runtime  # noqa: E402
from app.services.browser.profile_lock import acquire_profile_lock  # noqa: E402
from app.services.browser.stealth import ensure_ascii_driver, human_sleep, launch_context  # noqa: E402

DIAG_DIR = BACKEND / ".local" / "diag"
DIAG_DIR.mkdir(parents=True, exist_ok=True)

# 每平台起点 + 已知的直达候选页（找不到入口时兜底访问）
PLATFORMS: dict[str, dict] = {
    "douyin": {
        "home": "https://creator.douyin.com/creator-micro/home",
        "candidates": [
            "https://creator.douyin.com/creator-micro/data-center/overview",
            "https://creator.douyin.com/creator-micro/interaction/message",
        ],
    },
    "kuaishou": {
        "home": "https://cp.kuaishou.com",
        "candidates": [
            "https://cp.kuaishou.com/data/analysis",
            "https://cp.kuaishou.com/interact/comment",
        ],
    },
    "wechat": {
        "home": "https://channels.weixin.qq.com/platform",
        "candidates": [
            "https://channels.weixin.qq.com/cgi-bin/mmfinderassistant-bin/component/query-component-homepage",
        ],
    },
    "xiaohongshu": {
        "home": "https://creator.xiaohongshu.com/creator/home",
        "candidates": [
            "https://creator.xiaohongshu.com/statistics/data-analysis",
            "https://www.xiaohongshu.com/notification",
        ],
    },
}

LINK_JS = """() => {
    const KW = ["私信", "消息", "互动", "数据中心", "分析"];
    const out = [];
    for (const a of document.querySelectorAll("a[href]")) {
        const t = (a.innerText || "").trim();
        if (!t || t.length > 12) continue;
        if (KW.some((k) => t.includes(k))) out.push({ text: t, href: a.href });
    }
    return out.slice(0, 20);
}"""

DM_HINT_JS = """() => {
    const t = document.body ? document.body.innerText.replace(/\\s+/g, " ") : "";
    const idx = [];
    for (const kw of ["私信", "粉丝数", "互动"]) {
        let i = t.indexOf(kw);
        while (i >= 0 && idx.length < 8) { idx.push(t.slice(Math.max(0, i - 30), i + 50)); i = t.indexOf(kw, i + 40); }
    }
    return idx;
}"""

RESP_KW = ("message", "dm", "mail", "private", "interact", "notif")


async def _active_accounts() -> dict[str, int]:
    async with SessionLocal() as db:
        rows = list(
            await db.scalars(
                select(SocialAccount).where(
                    SocialAccount.agent_id == 1,
                    SocialAccount.auth_mode == "browser",
                    SocialAccount.status == "active",
                )
            )
        )
    out: dict[str, int] = {}
    for r in rows:
        out[r.platform] = r.id  # 每平台取最后一个 active
    return out


def probe_platform(pw, platform: str, account_id: int) -> dict:
    cfg = PLATFORMS[platform]
    report: dict = {"platform": platform, "account_id": account_id, "pages": []}
    profile = runtime.profile_dir_for(f"{platform}-{account_id}")
    captured: list[dict] = []
    with acquire_profile_lock(profile):
        ctx = launch_context(pw, profile)

        def on_response(resp) -> None:
            try:
                url = resp.url.lower()
                if not any(k in url for k in RESP_KW):
                    return
                ctype = (resp.headers or {}).get("content-type", "")
                if "json" not in ctype:
                    return
                body = resp.text()[:600]
                if any(k in body for k in ("私信", "dm", "message", "private")):
                    captured.append({"url": resp.url[:200], "body": body})
            except Exception:
                pass

        page = ctx.new_page()
        page.on("response", on_response)
        visited: set[str] = set()
        # 候选直达页必须入队（SPA 后台常无 <a href>，只靠导航扫链接会漏——2026-12-11 首轮教训）
        queue = [cfg["home"]] + [u for u in cfg["candidates"] if u != cfg["home"]]
        try:
            # 首页：找导航里的私信/互动/数据入口
            page.goto(cfg["home"], wait_until="domcontentloaded", timeout=45000)
            human_sleep(4.0, 6.0)
            visited.add(cfg["home"])
            report["pages"].append({
                "url": page.url,
                "title": page.title(),
                "login_wall": "login" in page.url.lower(),
                "links": page.evaluate(LINK_JS),
                "dm_hints": page.evaluate(DM_HINT_JS),
            })
            for link in report["pages"][0]["links"]:
                href = link.get("href") or ""
                if href.startswith("http") and href not in visited and len(queue) < 7:
                    queue.append(href)
            for url in list(dict.fromkeys(queue))[1:6]:
                try:
                    captured.clear()
                    visited.add(url)
                    page.goto(url, wait_until="domcontentloaded", timeout=45000)
                    human_sleep(3.5, 5.5)
                    report["pages"].append({
                        "url": page.url,
                        "title": page.title(),
                        "dm_hints": page.evaluate(DM_HINT_JS),
                        "dm_apis": list(captured),
                    })
                except Exception as exc:  # noqa: BLE001
                    report["pages"].append({"url": url, "error": str(exc)[:150]})
            page.screenshot(path=str(DIAG_DIR / f"dm-probe-{platform}.png"), full_page=False)
        except Exception as exc:  # noqa: BLE001
            report["fatal"] = f"{type(exc).__name__}: {exc}"[:200]
        finally:
            ctx.close()
    return report


def main() -> int:
    import asyncio

    accounts = asyncio.run(_active_accounts())
    ensure_ascii_driver()
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        for platform in ("kuaishou", "douyin", "xiaohongshu", "wechat"):
            account_id = accounts.get(platform)
            if account_id is None:
                print(f"[{platform}] 无 active 浏览器账号，跳过")
                continue
            print(f"[{platform}] 探测账号 {account_id} ...", flush=True)
            try:
                report = probe_platform(pw, platform, account_id)
            except Exception as exc:  # noqa: BLE001
                report = {"platform": platform, "fatal": f"{type(exc).__name__}: {exc}"[:200]}
            (DIAG_DIR / f"dm-probe-{platform}.json").write_text(
                json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            pages = report.get("pages", [])
            print(f"  pages={len(pages)} fatal={report.get('fatal')}")
            for p in pages:
                hints = p.get("dm_hints") or []
                hits = [h for h in hints if "私信" in h]
                if hits or p.get("dm_apis"):
                    print(f"  * {p.get('title', '')[:20]} {p.get('url', '')[:70]}")
                    for h in hits[:3]:
                        print(f"      hint: {h[:90]}")
                    for a in (p.get("dm_apis") or [])[:2]:
                        print(f"      api : {a['url'][:90]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
