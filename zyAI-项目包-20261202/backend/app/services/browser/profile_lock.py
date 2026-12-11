from __future__ import annotations

import ctypes
import os
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import portalocker

from app.config import settings
from app.services.browser.errors import BrowserFlowError


def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if sys.platform == "win32":
        # 注意不能用 os.kill(pid, 0)——Windows 上那会直接 TerminateProcess 杀掉目标
        SYNCHRONIZE = 0x0010_0000
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(
            SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION, False, pid
        )
        if not handle:
            return False
        try:
            exit_code = ctypes.c_ulong()
            if kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return exit_code.value == STILL_ACTIVE
            return True
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


@contextmanager
def acquire_profile_lock(profile_dir: Path) -> Iterator[None]:
    """per-profile 互斥：锁文件记 pid，持有者已死（崩溃残留）则强占。

    唯一入口在 runner 子进程内——浏览器生命周期 == 持锁生命周期。
    """
    profile_dir.mkdir(parents=True, exist_ok=True)
    lock_file = profile_dir / ".browser.lock"
    deadline = time.monotonic() + settings.browser_lock_wait_seconds
    forced_stale = False
    fh = None
    while fh is None:
        handle = open(lock_file, "a+", encoding="utf-8")
        try:
            # 锁的生命周期 = 句柄的生命周期，全程持有直到浏览器退出
            portalocker.lock(handle, portalocker.LOCK_EX | portalocker.LOCK_NB)
            fh = handle
        except portalocker.AlreadyLocked:
            handle.close()
            holder = _read_holder_pid(lock_file)
            if holder and not pid_alive(holder):
                # 死锁残留（进程崩溃未释放）：删掉重来，仅强占一次防竞态循环
                if not forced_stale:
                    forced_stale = True
                    try:
                        lock_file.unlink(missing_ok=True)
                    except OSError:
                        pass
                    continue
            if time.monotonic() >= deadline:
                raise BrowserFlowError(
                    "profile_locked",
                    f"浏览器 profile 被占用（等待 {settings.browser_lock_wait_seconds}s 超时）",
                )
            time.sleep(2.0)
    fh.seek(0)
    fh.truncate(0)
    fh.write(str(os.getpid()))
    fh.flush()
    try:
        yield
    finally:
        try:
            portalocker.unlock(fh)
        finally:
            fh.close()


def _read_holder_pid(lock_file: Path) -> int:
    try:
        return int(lock_file.read_text(encoding="utf-8").strip() or "0")
    except (OSError, ValueError):
        return 0
