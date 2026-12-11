from app.celery_app import celery_app
from app.services.browser.collect import collect_browser_metrics, collect_for_accounts
from app.tasks.async_runner import run_async


@celery_app.task(name="app.tasks.browser_metrics.collect_browser_metrics")
def collect_browser_metrics_task() -> dict:
    return run_async(collect_browser_metrics)


@celery_app.task(name="app.tasks.browser_metrics.collect_accounts_metrics")
def collect_accounts_metrics(account_ids: list[int]) -> list[dict]:
    # 手动「刷新数据」：任务名在 app.tasks.browser_metrics.* 路由内，自动进 browser 队列
    return run_async(lambda: collect_for_accounts(account_ids))
