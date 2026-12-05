from app.celery_app import celery_app
from app.services.processing import sync_interactions
from app.tasks.async_runner import run_async


@celery_app.task(name="app.tasks.sync.sync_platform_interactions")
def sync_platform_interactions() -> dict[str, int]:
    return run_async(sync_interactions)
