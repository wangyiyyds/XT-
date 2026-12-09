from celery import Celery
from celery.schedules import crontab

from app.config import settings


celery_app = Celery(
    "zhiying_ai",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
    include=[
        "app.tasks.video",
        "app.tasks.publishing",
        "app.tasks.sync",
        "app.tasks.lexiang",
        "app.tasks.daily_topics",
    ],
)
celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="Asia/Shanghai",
    enable_utc=True,
    task_track_started=True,
    worker_prefetch_multiplier=1,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    beat_schedule={
        "publish-due-records": {
            "task": "app.tasks.publishing.publish_due_records",
            "schedule": 30.0,
        },
        "sync-platform-interactions": {
            "task": "app.tasks.sync.sync_platform_interactions",
            "schedule": crontab(minute="*/5"),
        },
        "sync-lexiang-knowledge": {
            "task": "app.tasks.lexiang.sync_lexiang_sources",
            "schedule": crontab(
                minute=f"*/{settings.lexiang_sync_interval_minutes}"
            ),
        },
        "generate-daily-topics": {
            "task": "app.tasks.daily_topics.generate_daily_topics",
            "schedule": crontab(hour=settings.daily_topics_hour, minute=0),
        },
    },
)

