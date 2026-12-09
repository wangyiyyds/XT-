from app.celery_app import celery_app
from app.services.lexiang_sync import sync_all_bindings, sync_binding
from app.tasks.async_runner import run_async


@celery_app.task(name="app.tasks.lexiang.sync_lexiang_sources")
def sync_lexiang_sources() -> dict[str, int]:
    return run_async(sync_all_bindings)


@celery_app.task(name="app.tasks.lexiang.sync_lexiang_source")
def sync_lexiang_source(binding_id: int, mode: str = "incremental") -> dict:
    async def _run() -> dict:
        from app.database import SessionLocal

        async with SessionLocal() as db:
            return await sync_binding(db, binding_id, mode=mode)

    return run_async(_run)
