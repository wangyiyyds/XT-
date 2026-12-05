from app.celery_app import celery_app
from app.services.processing import process_video_task
from app.tasks.async_runner import run_async


@celery_app.task(
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 2},
    name="app.tasks.video.generate_video",
)
def generate_video(self, task_id: int) -> None:
    run_async(lambda: process_video_task(task_id))
