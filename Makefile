.PHONY: sync dev test format lint typecheck migrate db-up

sync:
	uv sync --locked

dev:
	uv run uvicorn itr_api.main:app --app-dir apps/api/src --reload

test:
	uv run pytest

format:
	uv run ruff format apps tests migrations

lint:
	uv run ruff check .

typecheck:
	uv run mypy apps/api/src

migrate:
	uv run alembic upgrade head

db-up:
	docker compose up -d postgres
