"""Celery tasks."""

from __future__ import annotations

from celery import chord, group

from app.core.config import get_settings
from app.workers.celery_app import celery_app
from app.workers.jobs import execute_run
from app.workers.kite_jobs import TIME_LIMIT, run_download
from app.workers.optimise_jobs import finalize, reveal_holdout, run_trial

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


@celery_app.task(name="optimise.trial", soft_time_limit=_timeout + 15, time_limit=_timeout + 60)
def optimise_trial_task(trial_id: int) -> str:
    return run_trial(trial_id)


@celery_app.task(
    name="optimise.finalize", soft_time_limit=_timeout * 3, time_limit=_timeout * 3 + 60
)
def optimise_finalize_task(_trial_statuses: list[str], optimisation_id: int) -> str:
    return finalize(optimisation_id)


@celery_app.task(name="optimise.holdout", soft_time_limit=_timeout + 15, time_limit=_timeout + 60)
def optimise_holdout_task(optimisation_id: int) -> str:
    return reveal_holdout(optimisation_id)


def enqueue_optimisation(optimisation_id: int, trial_ids: list[int]) -> str:
    """All trials in parallel, then ``finalize`` once every one has finished (a chord)."""
    header = group(optimise_trial_task.s(t) for t in trial_ids)
    return str(chord(header)(optimise_finalize_task.s(optimisation_id)).id)


def enqueue_holdout(optimisation_id: int) -> str:
    return str(optimise_holdout_task.delay(optimisation_id).id)


@celery_app.task(name="kite.download", soft_time_limit=TIME_LIMIT, time_limit=TIME_LIMIT + 60)
def kite_download_task(user_id: int, symbols: list[str], timeframe: str, start: str) -> str:
    return run_download(user_id, symbols, timeframe, start)


def enqueue_kite_download(user_id: int, symbols: list[str], timeframe: str, start: str) -> str:
    return str(kite_download_task.delay(user_id, symbols, timeframe, start).id)
