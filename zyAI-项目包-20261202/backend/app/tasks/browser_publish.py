from app.celery_app import celery_app
from app.services.browser.executor import process_browser_publish_record
from app.tasks.async_runner import run_async


# 与 publishing.publish_record 分开：独立任务名便于 task_routes 到 browser 队列
# （长耗时、需有头、同 profile 串行；部署用 `celery ... worker -Q browser -c 1 -P solo`）
@celery_app.task(
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 2},
    name="app.tasks.browser_publish.browser_publish_record",
)
def browser_publish_record(self, record_id: int) -> None:
    run_async(lambda: process_browser_publish_record(record_id))
