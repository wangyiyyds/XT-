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


async def _due_records() -> list[tuple[int, bool]]:
    from app.models import SocialAccount

    async with SessionLocal() as db:
        rows = (
            await db.execute(
                select(PublishRecord.id, SocialAccount.auth_mode)
                .outerjoin(SocialAccount, PublishRecord.social_account_id == SocialAccount.id)
                .where(
                    PublishRecord.status == "scheduled",
                    PublishRecord.scheduled_at <= datetime.now(timezone.utc),
                )
            )
        ).all()
        return [(rid, mode == "browser") for rid, mode in rows]


@celery_app.task(name="app.tasks.publishing.publish_due_records")
def publish_due_records() -> None:
    from app.tasks.browser_publish import browser_publish_record

    for record_id, is_browser in run_async(_due_records):
        if is_browser:
            browser_publish_record.delay(record_id)
        else:
            publish_record.delay(record_id)
