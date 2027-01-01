"""Background work. The same task functions run on Celery, in a local thread, or eagerly in tests."""

import logging
from concurrent.futures import ThreadPoolExecutor

from celery import Celery, Task

from app.config import settings

log = logging.getLogger(__name__)

celery_app = Celery("app", broker=settings.redis_url or "memory://", include=["app.tasks"])
celery_app.conf.update(
    task_acks_late=True,  # a task lost with its worker is delivered again, so tasks are idempotent
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_ignore_result=True,
    task_time_limit=300,
    broker_connection_retry_on_startup=True,
    timezone="UTC",
)
_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="task")


def enqueue(task: Task, *args) -> None:
    """Call after the transaction commits, so the worker can see the rows it needs."""
    if settings.task_mode == "celery":
        task.delay(*args)
    elif settings.task_mode == "eager":
        task.run(*args)
    else:
        _pool.submit(_run_logged, task, *args)


def _run_logged(task: Task, *args) -> None:
    try:
        task.run(*args)
    except Exception:
        log.exception("background task failed", extra={"task": task.name})
