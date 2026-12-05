from fastapi import APIRouter

from app.api.routes import (
    auth,
    content_marketing,
    dashboard,
    interactions,
    knowledge_bases,
    publishing,
    scripts,
    social_accounts,
    system,
    topics,
    video_tasks,
    webhooks,
    workspace,
)


api_router = APIRouter()
api_router.include_router(system.router)
api_router.include_router(auth.router)
api_router.include_router(workspace.router)
api_router.include_router(content_marketing.router)
api_router.include_router(knowledge_bases.router)
api_router.include_router(topics.router)
api_router.include_router(scripts.router)
api_router.include_router(video_tasks.router)
api_router.include_router(social_accounts.router)
api_router.include_router(publishing.router)
api_router.include_router(interactions.router)
api_router.include_router(webhooks.router)
api_router.include_router(dashboard.router)
