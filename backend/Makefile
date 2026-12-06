.PHONY: install lint format typecheck test dev worker migrate schema

install:
	uv sync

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
