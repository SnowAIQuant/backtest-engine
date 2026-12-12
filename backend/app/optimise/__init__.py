"""Guards against overfitting: parameter grids, walk-forward analysis and a holdout.

Pure pieces (no database, no Celery): ``space`` (ranges and grids), ``windows`` (holdout and
walk-forward splits), ``evaluate`` (one backtest cut at a date), ``robustness`` (warnings).
Jobs live in ``app/workers/optimise_jobs.py``.
"""
