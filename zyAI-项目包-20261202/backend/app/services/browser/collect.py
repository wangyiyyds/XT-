from __future__ import annotations

import asyncio
import random
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import select

from app.config import settings
from app.database import SessionLocal
from app.models import PublishRecord, SocialAccount, utc_now
from app.services.browser import runtime

FRESH_DAYS = 30  # 只回采近 30 天发布/审核中的记录
MANUAL_COOLDOWN_MINUTES = 10  # 手动「刷新数据」同账号冷却：采集走真实登录环境，频繁拉后台有风控风险


_TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)


def norm_title(text: str | None) -> str:
    """标题归一后再比。平台会改写标点：视频号实测库里存「北京东城区招AI岗**，**要求悄悄变了」，
    post_list 回来的 description 是「北京东城区招AI岗 **空格** 要求悄悄变了」——
    严格按 strip() 相等匹配必然 miss，然后整行数据被静默丢弃（2026-12-11 实跑定罪）。"""
    return _TITLE_NOISE_RE.sub("", text or "").lower()


def _parse_iso(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def account_gate_state(account: SocialAccount, now: datetime) -> dict:
    """手动刷新前置判定：queued / cooldown / login_invalid / unbound（含剩余冷却分钟）。"""
    if account.status != "active":
        return {"gate": "unbound", "minutes_left": 0}
    if account.login_status != "valid":
        return {"gate": "login_invalid", "minutes_left": 0}
    last = _parse_iso((account.metadata_json or {}).get("last_collect_at"))
    if last is not None:
        left = MANUAL_COOLDOWN_MINUTES - (now - last).total_seconds() / 60
        if left > 0:
            return {"gate": "cooldown", "minutes_left": int(left) + 1}
    return {"gate": "queued", "minutes_left": 0}


async def collect_for_accounts(account_ids: list[int]) -> list[dict]:
    """手动定向回采（内容表现「刷新数据」）：绕过 next_collect_at 窗口，但冷却照常。

    串行跑子进程（profile 锁天然互斥），不做自动回采的 30-120s 账号间随机睡。
    """
    results: list[dict] = []
    now = utc_now()
    async with SessionLocal() as db:
        accounts = list(
            await db.scalars(
                select(SocialAccount).where(SocialAccount.id.in_(account_ids))
            )
        )
    by_id = {a.id: a for a in accounts}
    for account_id in account_ids:
        account = by_id.get(account_id)
        if account is None:
            results.append({"account_id": account_id, "platform": "", "login_status": "unknown",
                            "gate": "unbound", "minutes_left": 0})
            continue
        state = account_gate_state(account, now)
        if state["gate"] != "queued":
            results.append({
                "account_id": account.id, "platform": account.platform,
                "login_status": account.login_status, **state,
            })
            continue
        result = await _run_metrics_job(account)
        updated = 0
        error: str | None = None
        if result.get("status") == "success":
            updated = await _apply_rows(account.id, result.get("rows") or [])
            await _apply_dm(account.id, result.get("dm"))
        else:
            # 兜底成非空：error 为空串时 metadata.last_collect_error 会被前端当成「无错误」，
            # 失败又重新变得看不见（2026-12-11 实测小红书一轮 job 就没写出任何原因）
            error = str(
                result.get("error_msg")
                or result.get("error_kind")
                or f"采集未成功（status={result.get('status') or '缺失'}）"
            )[:300]
            if (result.get("error_kind") or "") in ("login_expired", "blocked", "captcha"):
                async with SessionLocal() as db:
                    row = await db.get(SocialAccount, account.id)
                    if row is not None:
                        row.login_status = (
                            "expired" if result["error_kind"] == "login_expired" else "blocked"
                        )
                        await db.commit()
        async with SessionLocal() as db:
            row = await db.get(SocialAccount, account.id)
            if row is not None:
                row.metadata_json = {
                    **(row.metadata_json or {}),
                    "next_collect_at": (now + timedelta(hours=random.uniform(4, 8))).isoformat(),
                    "last_collect_at": now.isoformat(),
                    "last_collect_error": error,
                }
                await db.commit()
        results.append({
            "account_id": account.id, "platform": account.platform,
            "login_status": account.login_status,
            "gate": "done" if error is None else "failed",
            "minutes_left": 0, "updated": updated, "error": error,
        })
    return results


async def collect_browser_metrics() -> dict[str, int]:
    """低频随机回采：每轮最多 browser_collect_batch 个账号，账号间随机间隔。

    仅 celery 模式（beat）调度；inline 开发模式手动 `python -m app.services.browser.collect` 触发。
    """
    if not settings.browser_enabled:
        return {"accounts": 0, "updated": 0, "skipped": 1}
    now = utc_now()
    async with SessionLocal() as db:
        accounts = list(
            await db.scalars(
                select(SocialAccount).where(
                    SocialAccount.auth_mode == "browser",
                    SocialAccount.status == "active",
                    SocialAccount.login_status == "valid",
                )
            )
        )
    due: list[SocialAccount] = []
    for account in accounts:
        next_at = (account.metadata_json or {}).get("next_collect_at")
        if next_at:
            try:
                if datetime.fromisoformat(next_at) > now:
                    continue
            except (TypeError, ValueError):
                pass
        due.append(account)
    random.shuffle(due)
    batch = due[: settings.browser_collect_batch]

    updated = 0
    for account in batch:
        result = await _run_metrics_job(account)
        if result.get("status") == "success":
            updated += await _apply_rows(account.id, result.get("rows") or [])
            await _apply_dm(account.id, result.get("dm"))
        elif (result.get("error_kind") or "") in ("login_expired", "blocked", "captcha"):
            async with SessionLocal() as db:
                row = await db.get(SocialAccount, account.id)
                if row is not None:
                    row.login_status = (
                        "expired" if result["error_kind"] == "login_expired" else "blocked"
                    )
                    await db.commit()
        # 无论成败都推后下一轮，防失败风暴
        async with SessionLocal() as db:
            row = await db.get(SocialAccount, account.id)
            if row is not None:
                row.metadata_json = {
                    **(row.metadata_json or {}),
                    "next_collect_at": (
                        now + timedelta(hours=random.uniform(4, 8))
                    ).isoformat(),
                    "last_collect_at": now.isoformat(),
                    "last_collect_error": None
                    if result.get("status") == "success"
                    else str(result.get("error_msg") or "")[:300],
                }
                await db.commit()
        await asyncio.sleep(random.uniform(30, 120))
    return {"accounts": len(batch), "updated": updated, "skipped": max(0, len(due) - len(batch))}


async def _run_metrics_job(account: SocialAccount) -> dict:
    spec = runtime.make_metrics_spec(int(time.time()) % 10_000_000 + account.id, account.platform, account.id)
    spec_path = runtime.write_spec(Path(spec["job_dir"]), spec)
    # 同 executor：to_thread+subprocess.run，与事件循环策略解耦
    return await asyncio.to_thread(runtime.run_blocking, spec_path, float(spec["timeout"]))


async def _apply_dm(account_id: int, dm: dict | None) -> None:
    """私信统计存账号 metadata_json（账号级指标，不落作品记录——平台无法按作品归因私信）。"""
    if not dm:
        return
    async with SessionLocal() as db:
        row = await db.get(SocialAccount, account_id)
        if row is not None:
            row.metadata_json = {
                **(row.metadata_json or {}),
                "dm_stats": {**dm, "collected_at": utc_now().isoformat()},
            }
            await db.commit()


async def _apply_rows(account_id: int, rows: list[dict]) -> int:
    from app.services.processing import record_metric_snapshot

    updated = 0
    now = utc_now()
    async with SessionLocal() as db:
        records = list(
            await db.scalars(
                select(PublishRecord).where(
                    PublishRecord.social_account_id == account_id,
                    PublishRecord.status.in_(("published", "pending_review")),
                    PublishRecord.created_at >= now - timedelta(days=FRESH_DAYS),
                )
            )
        )
        by_video_id = {r.platform_video_id: r for r in records if r.platform_video_id}
        by_title = {}
        by_norm = {}
        for r in records:
            key = (r.title or "").strip()
            by_title.setdefault(key, r)
            nk = norm_title(key)
            if nk:
                by_norm.setdefault(nk, r)
        for row in rows:
            row_title = (row.get("title") or "").strip()
            record = (
                by_video_id.get(row.get("platform_video_id") or "")
                or by_title.get(row_title[:200])
                or by_norm.get(norm_title(row_title))
            )
            if record is None:
                continue
            record.metrics_json = {
                **record.metrics_json,
                "views": int(row.get("views") or 0),
                "likes": int(row.get("likes") or 0),
                "comments": int(row.get("comments") or 0),
                "shares": int(row.get("shares") or 0),
                "last_synced_at": now.isoformat(),
            }
            if record.status == "pending_review":
                record.status = "published"
            if not record.platform_video_id and row.get("platform_video_id"):
                # 回填作品 id：发布落地取不到 id 时（小红书 /new/note-manager 死路由，
                # _latest_note 返回空）记录只能一直靠标题匹配，平台侧改标题或带话题后缀就断
                record.platform_video_id = str(row["platform_video_id"])[:100]
            changed = await record_metric_snapshot(db, record, source="browser", captured_at=now)
            updated += 1 if changed else 0
        await db.commit()
    return updated


if __name__ == "__main__":
    from app.tasks.async_runner import run_async

    print(run_async(collect_browser_metrics))
