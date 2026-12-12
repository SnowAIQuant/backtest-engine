.PHONY: install lint format typecheck test dev worker migrate schema ingest-sample data-report calendar openapi

install:
	uv sync --extra kite

lint:
	uv run ruff check .
	uv run ruff format --check .

format:
	uv run ruff check --fix .
	uv run ruff format .

typecheck:
	uv run mypy

test:
	uv run pytest

dev:
	uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

worker:
	uv run celery -A app.workers.celery_app worker --loglevel=info

migrate:
	uv run alembic upgrade head

schema:
	uv run python -m app.spec.schema

openapi:
	uv run python -m app.api.openapi

SAMPLE_SYMBOLS := ^NSEI RELIANCE.NS HDFCBANK.NS ICICIBANK.NS INFY.NS TCS.NS
SAMPLE_START ?= 2016-12-06

# Daily sample data (needs network + a migrated database).
ingest-sample:
	for s in $(SAMPLE_SYMBOLS); do uv run python -m app.data.ingest --symbol "$$s" --timeframe 1d --start $(SAMPLE_START) || exit 1; done

data-report:
	uv run python -m app.data.report

# Regenerate the NSE holiday calendar from Yahoo history (review the diff!).
calendar:
	uv run python scripts/build_nse_calendar.py
