from app.celery_app import celery_app
from app.config import settings
from app.services.daily_topics import generate_daily_topics_all, generate_daily_topics_for_agent
from app.tasks.async_runner import run_async


@celery_app.task(name="app.tasks.daily_topics.generate_daily_topics")
def generate_daily_topics() -> dict[str, int]:
    if not settings.daily_topics_enabled:
        return {"disabled": 1}
    return run_async(generate_daily_topics_all)


@celery_app.task(name="app.tasks.daily_topics.generate_daily_topics_for_agent")
def generate_daily_topics_for_agent_task(agent_id: int, force: bool = True) -> dict:
    async def _run() -> dict:
        from app.database import SessionLocal

        async with SessionLocal() as db:
            return await generate_daily_topics_for_agent(db, agent_id, force=force)

    return run_async(_run)
