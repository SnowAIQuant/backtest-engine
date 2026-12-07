"""Celery tasks."""

from __future__ import annotations

from app.core.config import get_settings
from app.workers.celery_app import celery_app
from app.workers.jobs import execute_run

_timeout = get_settings().job_timeout_seconds


@celery_app.task(
    name="backtests.run",
    soft_time_limit=_timeout + 15,
    time_limit=_timeout + 60,
    acks_late=False,
)
def run_backtest_task(run_id: int) -> str:
    return execute_run(run_id)


def enqueue_backtest(run_id: int) -> str:
    """Queue a run; returns the Celery task id."""
    return str(run_backtest_task.delay(run_id).id)
