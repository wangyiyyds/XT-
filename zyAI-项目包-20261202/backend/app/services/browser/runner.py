"""浏览器作业子进程入口。

父侧写 job.json（见 runtime.py），以 `python -m app.services.browser.runner --job <path>` 启动；
本进程内跑 sync Playwright，产出 qr.png（登录）与 result.json（终态）+ 失败截图。
子进程模型解决：Windows asyncio 与 Playwright greenlet 的循环冲突、浏览器崩溃隔离、
profile 锁生命周期=进程生命周期。绝不在此进程碰 DB。
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from app.services.browser.errors import BrowserFlowError
from app.services.browser.profile_lock import acquire_profile_lock
from app.services.browser.registry import get_browser_publisher
from app.services.browser.stealth import ensure_ascii_driver, launch_context


def _write_json_atomic(path: Path, payload: dict) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def _heartbeat(job_dir: Path, stage: str, extra: dict | None = None) -> None:
    payload = {"pid": __import__("os").getpid(), "ts": time.time(), "stage": stage}
    if extra:
        payload.update(extra)
    _write_json_atomic(job_dir / "state.json", payload)


def _run_login(publisher, ctx, page, spec: dict, job_dir: Path) -> dict:
    publisher.open_login_page(page)
    qr_path = job_dir / "qr.png"
    deadline = spec["deadline_epoch"]
    _heartbeat(job_dir, "waiting_scan")
    last_reload = time.time()
    while time.time() < deadline:
        check = publisher.logged_in(ctx)
        if check.logged_in:
            profile = publisher.profile_info(ctx)
            return {
                "status": "success",
                "profile": {
                    "platform_uid": profile.platform_uid,
                    "nickname": profile.nickname,
                    "avatar": profile.avatar,
                },
            }
        if publisher.captcha_detected(page):
            raise BrowserFlowError("captcha", "登录触发安全验证，请人工处理一次后重试")
        png = publisher.capture_qr(page)
        if png:
            tmp = qr_path.with_suffix(".tmp")
            tmp.write_bytes(png)
            tmp.replace(qr_path)  # 原子替换，前端轮询不会读到半个 png
        else:
            publisher.refresh_qr_if_expired(page)
        if publisher.is_scanned(page):
            _heartbeat(job_dir, "scanned")
        else:
            _heartbeat(job_dir, "waiting_scan", {"qr_at": qr_path.stat().st_mtime if qr_path.exists() else None})
        # 出过码但 90s 没人扫：刷新防 DOM 卡死；从未出码：30s 也刷一次兜底。
        # 旧条件要求 qr.png 存在，"码从未渲染"的场景（iframe 慢/选择器漂移）
        # 会一直干等到超时也不自愈（2026-12-09 实跑踩坑，qr_at 恒 null）。
        # 计时基准取 max(mtime, last_reload)：刷新后 qr.png 的 mtime 不变，
        # 直接用 mtime 会立刻再次满足条件造成 reload 风暴
        qr_seen_at = max(qr_path.stat().st_mtime, last_reload) if qr_path.exists() else None
        if (qr_seen_at is not None and time.time() - qr_seen_at > 90) or (
            qr_seen_at is None and time.time() - last_reload > 30
        ):
            page.reload(wait_until="domcontentloaded")
            publisher.open_login_page(page)
            last_reload = time.time()
        time.sleep(2.5)
    return {"status": "expired", "error_msg": "扫码超时"}


def _run_publish(publisher, ctx, spec: dict, job_dir: Path) -> dict:
    outcome = publisher.publish(
        ctx,
        video_path=spec["video_path"],
        cover_path=spec["cover_path"],
        title=spec["title"],
        hashtags=spec.get("hashtags", []),
    )
    return {
        "status": "success",
        "video_id": outcome.video_id,
        "video_url": outcome.video_url,
        "pending_review": outcome.pending_review,
        "metrics": outcome.metrics,
    }


def _run_metrics(publisher, ctx, spec: dict, job_dir: Path) -> dict:
    rows = publisher.collect_metrics(ctx)
    # 私信统计是加分项：失败绝不拖垮作品指标回采
    try:
        dm = publisher.collect_dm_stats(ctx)
    except Exception:
        dm = None
    return {
        "status": "success",
        "dm": dm,
        "rows": [
            {
                "platform_video_id": r.platform_video_id,
                "title": r.title,
                "views": r.views,
                "likes": r.likes,
                "comments": r.comments,
                "shares": r.shares,
            }
            for r in rows
        ],
    }


def _run_recheck(publisher, ctx, spec: dict, job_dir: Path) -> dict:
    check = publisher.logged_in(ctx)
    result: dict = {"status": "success", "logged_in": check.logged_in, "reason": check.reason}
    if check.logged_in:
        profile = publisher.profile_info(ctx)
        result["profile"] = {
            "platform_uid": profile.platform_uid,
            "nickname": profile.nickname,
            "avatar": profile.avatar,
        }
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--job", required=True)
    args = parser.parse_args()
    spec = json.loads(Path(args.job).read_text(encoding="utf-8"))
    job_dir = Path(spec["job_dir"])
    profile_dir = Path(spec["profile_dir"])
    kind = spec["kind"]
    started = time.time()

    result: dict = {"kind": kind, "platform": spec["platform"]}
    exit_code = 0
    ctx = None
    publisher = get_browser_publisher(spec["platform"])
    publisher.job_dir = job_dir
    try:
        from playwright.sync_api import sync_playwright

        # 非 ASCII 安装路径会让 Playwright 内置 node 驱动段错误（本机实测中文目录必崩），
        # 启动 driver 前把驱动缓存到 LOCALAPPDATA 并改写路径；纯 ASCII 路径下为无操作。
        ensure_ascii_driver()

        with acquire_profile_lock(profile_dir), sync_playwright() as pw:
            ctx = launch_context(pw, profile_dir)
            try:
                if kind == "login":
                    page = ctx.new_page()
                    try:
                        result.update(_run_login(publisher, ctx, page, spec, job_dir))
                    finally:
                        page.close()
                elif kind == "publish":
                    result.update(_run_publish(publisher, ctx, spec, job_dir))
                elif kind == "metrics":
                    result.update(_run_metrics(publisher, ctx, spec, job_dir))
                elif kind == "recheck":
                    result.update(_run_recheck(publisher, ctx, spec, job_dir))
                else:
                    raise BrowserFlowError("unknown", f"未知作业类型: {kind}")
            finally:
                ctx.close()
    except BrowserFlowError as exc:
        result.update({"status": "failed", "error_kind": exc.kind, "error_msg": exc.message})
        if exc.screenshot:
            result["screenshot"] = exc.screenshot
        if exc.page_dump:
            result["page_dump"] = exc.page_dump
        exit_code = 1
    except PlaywrightTimeoutError as exc:
        # 元素等待/点击超时 = 页面结构或交互漂移，不是进程崩溃：
        # 归类 selector_drift（不进自动重试名单），并留全页截图+HTML 定位漂移点。
        screenshot = None
        try:
            from app.services.browser.helpers import dump_failure

            if ctx is not None and ctx.pages:
                screenshot, _ = dump_failure(ctx.pages[-1], job_dir, "drift")
        except Exception:
            pass
        result.update(
            {
                "status": "failed",
                "error_kind": "selector_drift",
                "error_msg": f"{type(exc).__name__}: {str(exc)[:300]}",
                "screenshot": screenshot,
            }
        )
        exit_code = 1
    except Exception as exc:  # noqa: BLE001 - 子进程边界，兜底一切并留现场
        screenshot = None
        try:
            from app.services.browser.helpers import dump_failure

            if ctx is not None and ctx.pages:
                screenshot, _ = dump_failure(ctx.pages[-1], job_dir, "crash")
        except Exception:
            pass
        result.update(
            {
                "status": "failed",
                "error_kind": "browser_crash",
                "error_msg": f"{type(exc).__name__}: {exc}",
                "screenshot": screenshot,
            }
        )
        exit_code = 1
    finally:
        result["duration_s"] = round(time.time() - started, 1)
        _write_json_atomic(job_dir / "result.json", result)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
