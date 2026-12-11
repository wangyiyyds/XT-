"""「刷新数据」链路体检：真跑一次采集子进程，逐账号报 原始行 → 匹配结果 → 落库差异 + 耗时。

用法（cwd=backend）：
    .venv/Scripts/python.exe -X utf8 tools/diag_refresh_check.py            # 全部 active 浏览器账号
    .venv/Scripts/python.exe -X utf8 tools/diag_refresh_check.py 17 10      # 指定账号 id
    .venv/Scripts/python.exe -X utf8 tools/diag_refresh_check.py --dry      # 只采不写库

绕开 10 分钟冷却（直接调 _run_metrics_job），但除 --dry 外走的都是生产同一套落库函数，
所以这就是「点刷新按钮」的等价实测。headed Chrome 会真的弹窗口。
"""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from sqlalchemy import select  # noqa: E402

from app.database import SessionLocal  # noqa: E402
from app.models import PublishRecord, SocialAccount, utc_now  # noqa: E402
from app.services.browser import collect as C  # noqa: E402
from app.tasks.async_runner import run_async  # noqa: E402

FRESH = 30  # 与 collect.FRESH_DAYS 对齐


def _brief(value: object, limit: int = 90) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)[:limit]


async def check(account_ids: list[int], dry: bool) -> int:
    now = utc_now()
    async with SessionLocal() as db:
        if account_ids:
            accounts = list(await db.scalars(select(SocialAccount).where(
                SocialAccount.id.in_(account_ids))))
        else:
            accounts = list(await db.scalars(select(SocialAccount).where(
                SocialAccount.auth_mode == "browser",
                SocialAccount.status == "active",
            )))
        accounts.sort(key=lambda a: a.platform)
        print(f"待测账号 {len(accounts)} 个  dry={dry}  now={now.isoformat()[:19]}Z\n")
        for a in accounts:
            print(f"[{a.id}] {a.platform:<12} status={a.status} login={a.login_status} "
                  f"gate={C.account_gate_state(a, now)['gate']} "
                  f"last_collect={(a.metadata_json or {}).get('last_collect_at')}")

        timings: list[tuple[str, float, int, str]] = []
        for a in accounts:
            print("\n" + "=" * 78)
            print(f"[{a.id}] {a.platform} —— 采集")
            before = {}
            async with SessionLocal() as db:
                recs = list(await db.scalars(select(PublishRecord).where(
                    PublishRecord.social_account_id == a.id,
                    PublishRecord.status.in_(("published", "pending_review")),
                    PublishRecord.created_at >= now - timedelta(days=FRESH),
                )))
                for r in recs:
                    before[r.id] = dict(r.metrics_json or {})
                    print(f"  库内记录 rec{r.id} pvid={r.platform_video_id!r} "
                          f"title={ (r.title or '')[:60] !r}")
                    print(f"           metrics={_brief(r.metrics_json or {}, 200)}")

            t0 = time.monotonic()
            res = await C._run_metrics_job(a)
            took = time.monotonic() - t0
            rows = res.get("rows") or []
            print(f"  → status={res.get('status')} kind={res.get('error_kind')} "
                  f"err={str(res.get('error_msg'))[:160]}")
            print(f"  → rows={len(rows)} dm={_brief(res.get('dm'), 120)} 耗时={took:.1f}s")
            timings.append((a.platform, took, len(rows), str(res.get("status"))))
            for row in rows[:6]:
                print(f"     ROW {json.dumps({k: row.get(k) for k in
                      ('platform_video_id', 'views', 'likes', 'comments', 'shares')},
                      ensure_ascii=False)} title={(row.get('title') or '')[:64]!r}")

            # 匹配诊断：和 _apply_rows 完全同构，但把「为什么没匹配上」打出来
            by_pv = {r.platform_video_id: r for r in recs if r.platform_video_id}
            by_title: dict[str, PublishRecord] = {}
            for r in recs:
                by_title.setdefault((r.title or "").strip(), r)
            for row in rows:
                rv = (row.get("title") or "").strip()
                hit = by_pv.get(row.get("platform_video_id") or "")
                how = "pvid"
                if hit is None:
                    hit = by_title.get(rv[:200])
                    how = "title"
                if hit is None:
                    cands = list(by_title)
                    near = [c for c in cands if c[:12] and c[:12] == rv[:12]]
                    print(f"  [MISS] pvid={row.get('platform_video_id')!r} 平台标题={rv[:70]!r}")
                    print(f"         len(平台标题)={len(rv)} 截断阈值=200 前12字相同候选={_brief(near, 160)}")
                    if len(rv) > 200:
                        print("         ↑ 平台标题超过 200 字，by_title 用全长做 key、查值用 [:200]，必然 miss")
                else:
                    print(f"  [HIT {how}] rec{hit.id} views={row.get('views')} "
                          f"likes={row.get('likes')} comments={row.get('comments')}")

            if dry:
                print("  --dry 跳过落库")
                continue
            if res.get("status") != "success":
                continue
            updated = await C._apply_rows(a.id, rows)
            await C._apply_dm(a.id, res.get("dm"))
            print(f"  落库 updated={updated}")
            async with SessionLocal() as db:
                for r in await db.scalars(select(PublishRecord).where(
                        PublishRecord.social_account_id == a.id)):
                    after = dict(r.metrics_json or {})
                    delta = {k: (before.get(r.id, {}).get(k), after.get(k))
                             for k in after if before.get(r.id, {}).get(k) != after.get(k)}
                    print(f"           rec{r.id} 变化={_brief(delta, 200) if delta else '无'}")
                row = await db.get(SocialAccount, a.id)
                print(f"           dm_stats={_brief((row.metadata_json or {}).get('dm_stats'), 160)}")

        print("\n" + "=" * 78)
        print("耗时小结（决定评论能不能做分钟级轮询）：")
    return 0


def main() -> int:
    args = [x for x in sys.argv[1:]]
    dry = "--dry" in args
    ids = [int(x) for x in args if x.isdigit()]
    return run_async(lambda: check(ids, dry))


if __name__ == "__main__":
    sys.exit(main())
