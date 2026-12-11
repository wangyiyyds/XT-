from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from app.config import settings

BACKEND_DIR = Path(__file__).resolve().parents[3]

RUNNER_MODULE = "app.services.browser.runner"


def profile_dir_for(profile_key: str) -> Path:
    return settings.resolve_project_path(settings.browser_profile_root) / profile_key


def job_dir_for(kind: str, ident: "int | str") -> Path:
    path = settings.resolve_project_path(settings.browser_work_root) / f"{kind}-{ident}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def write_spec(job_dir: Path, spec: dict[str, Any]) -> Path:
    # 清掉上一轮陈旧产物：runner 若启动即死（缺依赖/解释器不对等），父侧 read_result
    # 会把上一轮 result.json 当本轮结果——"假失败/假成功"都源于此（2026-12-09 实跑踩坑）
    for stale in ("result.json", "state.json"):
        p = job_dir / stale
        try:
            p.unlink()
        except OSError:
            pass
    spec_path = job_dir / "job.json"
    spec_path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
    return spec_path


def make_login_spec(session_id: int, account_id: int, platform: str, kind: str = "login") -> dict:
    profile_key = f"{platform}-{account_id}"
    job_dir = job_dir_for(f"login-{kind}", session_id)
    timeout = (
        settings.browser_login_session_timeout
        if kind == "login"
        else 120
    )
    return {
        "job_id": session_id,
        "kind": kind,
        "platform": platform,
        "profile_key": profile_key,
        "profile_dir": str(profile_dir_for(profile_key)),
        "job_dir": str(job_dir),
        "deadline_epoch": time.time() + timeout - 10,  # 留 10s 收尾
        "timeout": timeout,
        "account_id": account_id,
    }


def make_recheck_exec_spec(record_id: int, account_id: int, platform: str) -> dict:
    """执行器发布前的内联验活：目录命名空间 recheck-exec-<record_id>，
    与 login_flow 会话的 recheck-<session_id> 隔离（两张表的自增 id 会撞号）。"""
    profile_key = f"{platform}-{account_id}"
    job_dir = job_dir_for("recheck-exec", record_id)
    return {
        "job_id": record_id,
        "kind": "recheck",
        "platform": platform,
        "profile_key": profile_key,
        "profile_dir": str(profile_dir_for(profile_key)),
        "job_dir": str(job_dir),
        "deadline_epoch": time.time() + 110,
        "timeout": 120,
        "account_id": account_id,
    }


def make_publish_spec(record_id: int, platform: str, account_id: int, paths: dict) -> dict:
    profile_key = f"{platform}-{account_id}"
    job_dir = job_dir_for("publish", record_id)
    return {
        "job_id": record_id,
        "kind": "publish",
        "platform": platform,
        "profile_key": profile_key,
        "profile_dir": str(profile_dir_for(profile_key)),
        "job_dir": str(job_dir),
        "deadline_epoch": time.time() + settings.browser_publish_timeout - 15,
        "timeout": settings.browser_publish_timeout,
        **paths,
    }


def make_metrics_spec(run_ident: int, platform: str, account_id: int) -> dict:
    profile_key = f"{platform}-{account_id}"
    job_dir = job_dir_for("metrics", run_ident)
    return {
        "job_id": run_ident,
        "kind": "metrics",
        "platform": platform,
        "profile_key": profile_key,
        "profile_dir": str(profile_dir_for(profile_key)),
        "job_dir": str(job_dir),
        "deadline_epoch": time.time() + 300,
        "timeout": 300,
        "account_id": account_id,
    }


def _base_env() -> dict[str, str]:
    env = dict(os.environ)
    env.setdefault("PYTHONIOENCODING", "utf-8")
    return env


def read_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def read_state(job_dir: Path) -> dict | None:
    return read_json(job_dir / "state.json")


def read_result(job_dir: Path) -> dict | None:
    return read_json(job_dir / "result.json")


def _cmd(spec_path: Path) -> list[str]:
    return [sys.executable, "-m", RUNNER_MODULE, "--job", str(spec_path)]


def run_blocking(spec_path: Path, timeout: float) -> dict:
    """线程语境（celery worker）：Popen + communicate + 读回 result.json。

    用 Popen 而非 subprocess.run：后者超时只 kill 直接子进程（python runner），
    Windows 上 node 驱动/Chrome 是孙进程会变成孤儿窗口悬在桌面上
    （2026-12-10 "视频号发布窗口卡住"实跑）；这里超时统一走 kill_pid 的 taskkill /T /F 树杀。
    """
    job_dir = spec_path.parent
    proc = subprocess.Popen(
        _cmd(spec_path),
        cwd=str(BACKEND_DIR),
        env=_base_env(),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        kill_pid(proc.pid)
        stage = (read_state(job_dir) or {}).get("stage")
        return {
            "status": "failed",
            "error_kind": "upload_timeout",
            "error_msg": f"浏览器作业超时（{int(timeout)}s）" + (f"，最后阶段: {stage}" if stage else ""),
        }
    result = read_result(job_dir)
    if result is not None and "status" not in result:
        # runner 的 finally 无条件落盘，而它只捕 Exception：控制台/Chrome 窗口被关掉时
        # 抛的是 KeyboardInterrupt（BaseException），于是写出 {kind,platform,duration_s} 这种
        # 没有终态的文件（2026-12-11 17:00 实跑）。原样返回会被上层当成「无错误」静默吞掉。
        return {
            **result,
            "status": "failed",
            "error_kind": "browser_crash",
            "error_msg": (
                f"runner 未写入终态（exit={proc.returncode}，{result.get('duration_s')}s），"
                "多为浏览器窗口/控制台被人工关闭"
            ),
        }
    if result is None:
        tail = (stderr or stdout or "")[-500:]
        return {
            "status": "failed",
            "error_kind": "browser_crash",
            "error_msg": f"runner 未产出 result.json（exit={proc.returncode}）: {tail}",
        }
    return result


def spawn_login(spec_path: Path) -> int:
    """登录会话由 API 进程直接 Popen（交互式，不走任务体系）；立即返回 pid。

    CREATE_NEW_PROCESS_GROUP：uvicorn --reload / Ctrl+C 不连带杀死正在扫码的浏览器。
    """
    flags = 0
    if os.name == "nt":
        flags = subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]
    proc = subprocess.Popen(
        _cmd(spec_path),
        cwd=str(BACKEND_DIR),
        env=_base_env(),
        creationflags=flags,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return proc.pid


def kill_pid(pid: int) -> None:
    if pid <= 0:
        return
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                capture_output=True,
                timeout=10,
            )
        else:
            os.kill(pid, 15)
    except Exception:
        pass


def qr_path_for(spec: dict) -> Path:
    return Path(spec["job_dir"]) / "qr.png"
