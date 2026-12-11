from fastapi import APIRouter

from app.api.routes import (
    admin_applications,
    auth,
    browser_accounts,
    content_marketing,
    dashboard,
    interactions,
    knowledge_bases,
    lexiang,
    personas,
    publishing,
    scripts,
    social_accounts,
    system,
    topics,
    video_tasks,
    webhooks,
    workspace,
)
from app.config import settings


api_router = APIRouter()
api_router.include_router(admin_applications.router)
api_router.include_router(system.router)
api_router.include_router(auth.router)
api_router.include_router(personas.router)
api_router.include_router(workspace.router)
api_router.include_router(content_marketing.router)
api_router.include_router(knowledge_bases.router)
api_router.include_router(lexiang.router)
api_router.include_router(topics.router)
api_router.include_router(scripts.router)
api_router.include_router(social_accounts.router)
api_router.include_router(interactions.router)
api_router.include_router(webhooks.router)
api_router.include_router(dashboard.router)

if not settings.content_only_mode:
    api_router.include_router(video_tasks.router)
    api_router.include_router(publishing.router)
    api_router.include_router(browser_accounts.router)
