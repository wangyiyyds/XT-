"""只读探针：抓抖音「内容管理」页面的列表接口 JSON 结构，供修 _latest_video/collect_metrics。

不点击、不发布、不写库，只浏览自己的作品管理页并 dump 响应结构摘要。
用法（cwd=backend）：.venv/Scripts/python.exe -I -X utf8 tools/probe_douyin_manage_api.py
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from playwright.sync_api import sync_playwright  # noqa: E402

from app.services.browser.profile_lock import acquire_profile_lock  # noqa: E402
from app.services.browser.runtime import profile_dir_for  # noqa: E402
from app.services.browser.stealth import ensure_ascii_driver, launch_context  # noqa: E402

INTEREST = [
    "list", "video", "manage", "work", "post", "creator",
]
OUT = BACKEND / ".local" / "diag" / "douyin-manage-api.json"


def summarize(obj, depth=0, path=""):
    """递归找 '带标题+ID' 的候选列表项结构。"""
    hits = []
    if isinstance(obj, dict):
        keys = {k.lower() for k in obj}
        id_keys = [k for k in obj if any(s in k.lower() for s in ("aweme_id", "item_id", "video_id"))]
        title_keys = [k for k in obj if any(s in k.lower() for s in ("title", "desc"))]
        if id_keys and title_keys:
            hits.append({
                "path": path,
                "sample": {k: str(obj[k])[:60] for k in list(obj)[:14]},
            })
        for k, v in obj.items():
            hits.extend(summarize(v, depth + 1, f"{path}.{k}"))
    elif isinstance(obj, list) and obj:
        hits.extend(summarize(obj[0], depth + 1, f"{path}[0]"))
    return hits


def main() -> int:
    captured: list[dict] = []
    ensure_ascii_driver()
    profile = profile_dir_for("douyin-11")
    with acquire_profile_lock(profile), sync_playwright() as pw:
        ctx = launch_context(pw, profile)
        page = ctx.new_page()

        def on_response(resp):
            url = resp.url
            if not any(s in url.lower() for s in INTEREST):
                return
            try:
                if resp.status != 200 or "json" not in (resp.headers.get("content-type") or ""):
                    return
                body = resp.json()
            except Exception:
                return
            captured.append({"url": url[:200], "body": body})

        page.on("response", on_response)
        page.goto(
            "https://creator.douyin.com/creator-micro/content/manage",
            wait_until="domcontentloaded",
        )
        deadline = time.time() + 25
        while time.time() < deadline:
            time.sleep(2)
        page.close()
        ctx.close()

    report = {"responses": []}
    for cap in captured:
        hits = summarize(cap["body"])[:3]
        entry = {"url": cap["url"], "candidate_item_shapes": hits}
        if "work_list" in cap["url"]:
            items = (cap["body"] or {}).get("aweme_list") or []
            if items:
                # 完整存第一条 + 全部 id/时间戳对，供适配器定字段
                entry["full_item"] = items[0]
                entry["all_items"] = [
                    {
                        "aweme_id": it.get("aweme_id"),
                        "create_time": it.get("create_time"),
                        "keys_with_title": {
                            k: str(v)[:80]
                            for k, v in it.items()
                            if any(s in k.lower() for s in ("title", "desc", "name"))
                        },
                        "statistics": it.get("statistics") or it.get("stat"),
                        "preview_label": str(it.get("preview_title"))[:60],
                    }
                    for it in items
                ]
        report["responses"].append(entry)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"共捕获 {len(captured)} 个候选响应 → {OUT}")
    for r in report["responses"]:
        mark = "★" if r["candidate_item_shapes"] else " "
        print(mark, r["url"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
