from fastapi import APIRouter
from sqlalchemy import text

from app.config import settings
from app.dependencies import DatabaseSession
from app.services.capabilities import get_capabilities


router = APIRouter(tags=["system"])


@router.get("/health")
async def health(db: DatabaseSession) -> dict:
    await db.execute(text("SELECT 1"))
    return {"status": "ok", "service": settings.app_name}


@router.get("/system/capabilities")
async def capabilities() -> dict:
    return get_capabilities()
