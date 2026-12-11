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
        "app.tasks.browser_publish",
        "app.tasks.browser_metrics",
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
    # 浏览器作业隔离到独立队列：长耗时+有头+串行，别和常规任务抢 worker 槽位。
    # 部署需额外起一个专用 worker（Windows 必须 -P solo）：
    #   celery -A app.celery_app worker -Q browser -c 1 -P solo
    task_routes={
        "app.tasks.browser_publish.*": {"queue": "browser"},
        "app.tasks.browser_metrics.*": {"queue": "browser"},
    },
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
        # 每小时开一个采样窗口；实际频率由 collect_browser_metrics 内 next_collect_at 随机 4-8h 控制
        "collect-browser-metrics": {
            "task": "app.tasks.browser_metrics.collect_browser_metrics",
            "schedule": crontab(minute="0"),
        },
    },
)

