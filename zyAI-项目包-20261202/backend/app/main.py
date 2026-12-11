from __future__ import annotations

import asyncio
import logging
import sys
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.router import api_router
from app.config import settings
from app.database import create_schema
from app.tasks.recovery import recover_orphan_tasks

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    if settings.browser_enabled and not settings.browser_ready:
        logger.warning(
            "BROWSER_ENABLED=true 但当前解释器无法导入 playwright（%s）："
            "浏览器自动发布/扫码登录将全部失败。多半是用了系统 Python 而非 backend\\.venv 启动，"
            "请检查 IDE 运行配置解释器，并在正确环境执行 pip install -r requirements.txt。",
            sys.executable,
        )
    if settings.auto_create_schema:
        await create_schema()
    # inline 模式断点续跑：扫描被进程重启杀掉的 pending/processing 任务
    recovery = asyncio.create_task(_guarded_recovery())
    yield
    if not recovery.done():
        recovery.cancel()


async def _guarded_recovery() -> None:
    try:
        await recover_orphan_tasks()
    except asyncio.CancelledError:
        raise
    except Exception:
        logger.exception("startup task recovery failed")


app = FastAPI(
    title=f"{settings.app_name} API",
    version="0.1.0",
    description="AI 内容营销自动化平台 API。演示模式与正式外部服务状态会明确区分。",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.frontend_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
)


@app.middleware("http")
async def request_context(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    return response


@app.exception_handler(Exception)
async def unhandled_exception_handler(_: Request, __: Exception) -> JSONResponse:
    return JSONResponse(
        status_code=500,
        content={"detail": "服务暂时不可用，请稍后重试"},
    )


app.include_router(api_router, prefix=settings.api_v1_prefix)

frontend_dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
frontend_index = frontend_dist / "index.html"
local_media = settings.resolve_project_path(settings.local_media_root)
local_media.mkdir(parents=True, exist_ok=True)
app.mount("/media", StaticFiles(directory=local_media), name="local-media")


@app.get("/", include_in_schema=False)
async def root():
    if frontend_index.is_file():
        return FileResponse(frontend_index, headers={"Cache-Control": "no-cache"})
    return {
        "service": settings.app_name,
        "docs": "/docs",
        "health": f"{settings.api_v1_prefix}/health",
    }


if frontend_index.is_file():
    app.mount(
        "/assets",
        StaticFiles(directory=frontend_dist / "assets"),
        name="frontend-assets",
    )

    @app.get("/{full_path:path}", include_in_schema=False)
    async def frontend_route(full_path: str) -> FileResponse:
        return FileResponse(frontend_index, headers={"Cache-Control": "no-cache"})
