from __future__ import annotations

import asyncio
import logging
import weakref
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select

from app.config import settings
from app.database import SessionLocal
from app.models import PublishRecord, SocialAccount, UsageLog, VideoTask, utc_now
from app.services.browser import login_flow, runtime
from app.services.browser.base import PLATFORM_LABELS, as_utc
from app.services.errors import ExternalServiceError

logger = logging.getLogger(__name__)

# inline 模式全局串行（同 loop 一把哨；celery 模式靠 -Q browser -c 1 + profile 文件锁）
_SEMS: "weakref.WeakKeyDictionary[Any, asyncio.Semaphore]" = weakref.WeakKeyDictionary()

# 错误分类 → 是否值得自动重试（captcha/blocked/login_expired 重试只会加重风控）
RETRYABLE = {"upload_timeout", "profile_locked", "browser_crash"}

USER_HINTS = {
    "login_expired": "登录已过期，请重新扫码",
    "captcha": "触发人工验证，请在浏览器中人工发布一次（勿自动重试）",
    "blocked": "账号疑似受限，请人工检查",
    "selector_drift": "平台页面结构变化，待适配",
    "upload_timeout": "上传超时，可稍后重试",
    "profile_locked": "账号浏览器被占用，可稍后重试",
    "manual_required": "平台要求人工完成一次初始化",
    "browser_crash": "浏览器进程异常，可重试",
}


def _semaphore() -> asyncio.Semaphore:
    loop = asyncio.get_running_loop()
    sem = _SEMS.get(loop)
    if sem is None:
        sem = asyncio.Semaphore(1)
        _SEMS[loop] = sem
    return sem


async def _run_job(spec: dict) -> dict:
    spec_path = runtime.write_spec(Path(spec["job_dir"]), spec)
    timeout = float(spec["timeout"])
    # 一律 to_thread + subprocess.run，绝不用 asyncio.create_subprocess_exec：
    # Windows 上 selector 事件循环（uvicorn --reload 子进程/受限策略实测踩中）不支持
    # 子进程 transport，await create_subprocess_exec 直接 NotImplementedError；
    # 线程里的 subprocess.run 与 loop policy 完全无关，两种模式统一走这条。
    # inline 全局串行仍由信号量保证（celery 模式另有 browser 队列 -c 1 + profile 文件锁）。
    async with _semaphore():
        return await asyncio.to_thread(runtime.run_blocking, spec_path, timeout)


async def process_browser_publish_record(record_id: int) -> None:
    """browser 发布入口。外壳保证：任何未预期异常都会写进记录（failed + browser_json），
    绝不再出现"协程炸了、记录永远停在待发布、只有控制台看得到"的静默卡死
    （SQLite 时区 TypeError 就这么藏了一下午）。"""
    try:
        await _process_browser_publish(record_id)
    except ExternalServiceError:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.exception("browser publish unexpected failure record_id=%s", record_id)
        import traceback as _tb

        async with SessionLocal() as db:
            record = await db.get(PublishRecord, record_id)
            if record is not None and record.status in ("pending", "publishing"):
                record.status = "failed"
                record.error_msg = f"发布执行异常：{type(exc).__name__}: {exc}"[:500]
                record.retry_count += 1
                record.browser_json = {
                    **record.browser_json,
                    "error_kind": "unknown",
                    "traceback": _tb.format_exc()[-2000:],
                }
                await db.commit()
        raise


async def _process_browser_publish(record_id: int) -> None:
    """browser 账号的发布执行。由 processing.process_publish_record 按 auth_mode 分流进来。

    约定：可重试类错误在回写 failed 后抛异常（celery autoretry 接管）；
    login_expired/captcha/blocked 正常返回不再抛（避免对风控账号连环重试）。
    """
    async with SessionLocal() as db:
        record = await db.get(PublishRecord, record_id)
        if record is None or record.status == "published":
            return
        account = await db.get(SocialAccount, record.social_account_id)
        if account is None or account.status != "active":
            # 失败后用户常"解绑重扫"，记录却还挂在旧账号 id 上：重试永远秒回"账号不存在"、
            # 浏览器根本拉不起来，UI 又不展示 error_msg，看起来就像"点了没反应"（2026-12-10 实跑踩坑）。
            account = await _rebind_dead_account(db, record)
        if account is None:
            label = PLATFORM_LABELS.get(record.platform, record.platform)
            record.status = "failed"
            record.error_msg = f"{label}原绑定账号已解绑，且当前没有可改绑的{label}账号，请到「我的-平台账号」重新扫码后再重试"
            logger.warning(
                "browser publish record=%s platform=%s 无可改绑的活跃账号（原 social_account_id=%s）",
                record.id, record.platform, record.social_account_id,
            )
            await db.commit()
            return
        video = await db.get(VideoTask, record.video_task_id)
        if video is None or video.status != "completed" or not video.video_object_key:
            record.status = "failed"
            record.error_msg = "视频任务尚未完成"
            await db.commit()
            return

        # ① 登录态预检（视频号会话短，尤其靠这一步避免白开浏览器）
        if account.login_status != "valid":
            if account.login_status != "blocked":
                await _mark_waiting_login(db, record, account, "登录态未就绪")
            else:
                record.status = "failed"
                record.error_msg = USER_HINTS["blocked"]
                await db.commit()
            return

        last_login = as_utc(account.last_login_at)
        needs_recheck = last_login is None or (
            utc_now() - last_login
            > timedelta(hours=settings.browser_stale_after_hours)
        )

        # ② 同账号发布间隔（风控节流）
        if settings.browser_min_publish_gap_hours > 0:
            recent = await db.scalar(
                select(PublishRecord.id)
                .where(
                    PublishRecord.social_account_id == account.id,
                    PublishRecord.status.in_(("published", "pending_review")),
                    PublishRecord.published_at
                    >= utc_now() - timedelta(hours=settings.browser_min_publish_gap_hours),
                )
                .limit(1)
            )
            if recent is not None:
                record.status = "failed"
                record.error_msg = (
                    f"同账号发布间隔不足 {settings.browser_min_publish_gap_hours}h（风控保护），请稍后再试"
                )
                await db.commit()
                return

        record.status = "publishing"
        record.last_attempt_at = utc_now()
        record.error_msg = None
        await db.commit()

        video_key = video.video_object_key
        thumbnail_key = video.thumbnail_object_key
        title = record.title
        hashtags = [t for t in record.hashtags.split(" ") if t]
        platform = record.platform
        account_id = account.id

    # ③ stale 超阈值：发布前先跑 recheck 子作业验活（独立进程，不占主事务）。
    #    验活失败=登录确实掉了 → 转 waiting_login；作业本身崩溃则放行交给正式 publish 处理。
    if needs_recheck:
        recheck = await _run_job(
            runtime.make_recheck_exec_spec(record_id, account_id, platform)
        )
        if recheck.get("status") == "success" and not recheck.get("logged_in"):
            async with SessionLocal() as db:
                record = await db.get(PublishRecord, record_id)
                account = await db.get(SocialAccount, account_id)
                if record is not None and account is not None:
                    account.login_status = "expired"
                    await _mark_waiting_login(db, record, account, "登录态复检失败")
            return
        # recheck 成功在线（或未决）→ 刷新 last_login_at，避免每次发布都 recheck
        if recheck.get("status") == "success":
            async with SessionLocal() as db:
                account = await db.get(SocialAccount, account_id)
                if account is not None:
                    account.last_login_at = utc_now()
                    await db.commit()

    # ④ 下载成片到工作目录（与官方链路同目录规则，复用缓存）
    work_dir = settings.resolve_project_path(settings.video_work_root) / f"publish-{record_id}"
    work_dir.mkdir(parents=True, exist_ok=True)
    video_path = work_dir / "video.mp4"
    cover_path = work_dir / "cover.jpg"
    from app.services.storage import storage_service

    await storage_service.download(video_key, video_path)
    if not thumbnail_key:
        raise ExternalServiceError("视频封面不存在")
    await storage_service.download(thumbnail_key, cover_path)

    spec = runtime.make_publish_spec(
        record_id,
        platform,
        account_id,
        {
            "video_path": str(video_path),
            "cover_path": str(cover_path),
            "title": title,
            "hashtags": hashtags,
        },
    )
    result = await _run_job(spec)

    async with SessionLocal() as db:
        record = await db.get(PublishRecord, record_id)
        if record is None:
            return
        account = await db.get(SocialAccount, record.social_account_id)
        browser_meta: dict[str, Any] = {
            "job_dir": spec["job_dir"],
            "finished_at": datetime.now(timezone.utc).isoformat(),
            "duration_s": result.get("duration_s"),
            "flow_version": result.get("flow_version"),
        }
        status = result.get("status")
        if status == "success":
            record.status = "pending_review" if result.get("pending_review") else "published"
            record.platform_video_id = (result.get("video_id") or "")[:100] or None
            record.platform_video_url = (result.get("video_url") or "")[:500] or None
            record.published_at = datetime.now(timezone.utc)
            initial = result.get("metrics") or {}
            record.metrics_json = {
                **record.metrics_json,
                "views": int(initial.get("views") or 0),
                "likes": int(initial.get("likes") or 0),
                "comments": int(initial.get("comments") or 0),
            }
            record.error_msg = None
            if account is not None:
                account.last_login_at = utc_now()
            from app.services.processing import record_metric_snapshot

            await record_metric_snapshot(
                db, record, source="browser", captured_at=record.published_at
            )
            db.add(
                UsageLog(
                    agent_id=record.agent_id,
                    type="publish",
                    detail={"record_id": record_id, "platform": record.platform, "mode": "browser"},
                )
            )
            record.browser_json = browser_meta
            await db.commit()
            return

        error_kind = result.get("error_kind") or "unknown"
        error_msg = result.get("error_msg") or "浏览器发布失败"
        browser_meta["error_kind"] = error_kind
        if result.get("screenshot"):
            browser_meta["failure_screenshot"] = result["screenshot"]
        record.browser_json = {**record.browser_json, **browser_meta}
        record.retry_count += 1

        if error_kind == "login_expired":
            if account is not None:
                account.login_status = "expired"
            await _mark_waiting_login(db, record, account, error_msg, browser_meta)
            return
        if error_kind in ("captcha", "blocked"):
            record.status = "failed"
            record.error_msg = USER_HINTS.get(error_kind, error_msg)[:1000]
            if account is not None:
                account.login_status = "blocked"
            await db.commit()
            return
        if error_kind == "manual_required":
            record.status = "failed"
            record.error_msg = error_msg[:1000]
            await db.commit()
            return

        record.status = "failed"
        record.error_msg = (USER_HINTS.get(error_kind, error_msg))[:1000]
        await db.commit()
        if error_kind in RETRYABLE:
            raise ExternalServiceError(f"browser publish retryable: {error_kind} {error_msg}")


async def _rebind_dead_account(db, record: PublishRecord) -> SocialAccount | None:
    """记录绑定的账号已解绑/删除时，自动改绑同平台当前活跃的浏览器账号（取最新）。
    返回新账号；没有可用账号返回 None（调用方负责置 failed）。"""
    replacement = await db.scalar(
        select(SocialAccount)
        .where(
            SocialAccount.agent_id == record.agent_id,
            SocialAccount.platform == record.platform,
            SocialAccount.auth_mode == "browser",
            SocialAccount.status == "active",
        )
        .order_by(SocialAccount.created_at.desc())
        .limit(1)
    )
    if replacement is None:
        return None
    logger.warning(
        "browser publish record=%s 原账号 %s 已解绑，自动改绑活跃账号 %s",
        record.id, record.social_account_id, replacement.id,
    )
    record.social_account_id = replacement.id
    await db.commit()
    return replacement


async def _mark_waiting_login(
    db,
    record: PublishRecord,
    account: SocialAccount | None,
    reason: str,
    browser_meta: dict | None = None,
) -> None:
    record.status = "waiting_login"
    record.error_msg = USER_HINTS["login_expired"][:1000]
    record.browser_json = {
        **record.browser_json,
        **(browser_meta or {}),
        "error_kind": "login_expired",
        "reason": reason,
    }
    if account is not None and settings.browser_auto_login_session:
        try:
            await login_flow.start_login_session(db, account, kind="login")
        except Exception:
            pass  # 扫码会话发起失败不覆盖记录状态
    await db.commit()
