import asyncio
from collections.abc import Awaitable, Callable
from typing import TypeVar

from app.database import engine


ResultT = TypeVar("ResultT")


async def _run_and_release(factory: Callable[[], Awaitable[ResultT]]) -> ResultT:
    try:
        return await factory()
    finally:
        # Celery 的同步任务通过 asyncio.run 创建短生命周期事件循环。
        # 每次任务结束都释放连接池，避免 asyncpg 连接被下一个事件循环复用。
        await engine.dispose()


def run_async(factory: Callable[[], Awaitable[ResultT]]) -> ResultT:
    return asyncio.run(_run_and_release(factory))
