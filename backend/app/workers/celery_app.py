"""Celery application used by the worker service."""

from celery import Celery

from app.core.config import get_settings

settings = get_settings()

celery_app = Celery(
    "backtest",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=["app.workers.tasks"],
)
celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    worker_prefetch_multiplier=1,  # long jobs: don't hoard tasks
    result_expires=3600,  # status lives in the database; Celery results are only for debugging
)


@celery_app.task(name="ping")
def ping() -> str:
    return "pong"
