from datetime import datetime, timezone

from sqlalchemy import select

from app.celery_app import celery_app
from app.database import SessionLocal
from app.models import PublishRecord
from app.services.processing import process_publish_record
from app.tasks.async_runner import run_async


@celery_app.task(
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 2},
    name="app.tasks.publishing.publish_record",
)
def publish_record(self, record_id: int) -> None:
    run_async(lambda: process_publish_record(record_id))


async def _due_record_ids() -> list[int]:
    async with SessionLocal() as db:
        records = (
            await db.scalars(
                select(PublishRecord.id).where(
                    PublishRecord.status == "scheduled",
                    PublishRecord.scheduled_at <= datetime.now(timezone.utc),
                )
            )
        ).all()
        return list(records)


@celery_app.task(name="app.tasks.publishing.publish_due_records")
def publish_due_records() -> None:
    for record_id in run_async(_due_record_ids):
        publish_record.delay(record_id)
