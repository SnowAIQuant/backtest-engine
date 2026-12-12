"""Shared pieces for optimisation tests (run jobs inline instead of through Celery)."""

from __future__ import annotations

from app.workers.optimise_jobs import finalize, reveal_holdout, run_trial

FAST = [["entry", "long", "left", "params", "period"], ["exit", "long", "left", "params", "period"]]
SLOW = [
    ["entry", "long", "right", "params", "period"],
    ["exit", "long", "right", "params", "period"],
]


def inline_optimise(optimisation_id: int, trial_ids: list[int]) -> str:
    for t in trial_ids:
        run_trial(t)
    finalize(optimisation_id)
    return "inline"


def inline_holdout(optimisation_id: int) -> str:
    reveal_holdout(optimisation_id)
    return "inline"
