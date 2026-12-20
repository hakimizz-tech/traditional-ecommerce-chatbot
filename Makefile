.PHONY: install up down run migrate lint format typecheck arch flows test test-all check

PORT ?= 8000

install:
	uv sync --locked

up:
	docker compose up -d

down:
	docker compose down

run:
	uv run --locked uvicorn chatbot.entrypoints.web:app --host 0.0.0.0 --port $(PORT) --reload

migrate:
	uv run --locked alembic upgrade head

lint:
	uv run --locked ruff check .
	uv run --locked ruff format --check .

format:
	uv run --locked ruff format .
	uv run --locked ruff check --fix .

typecheck:
	uv run --locked mypy src

arch:
	uv run --locked lint-imports

flows:
	uv run --locked chatbot flows validate

test:
	uv run --locked pytest tests/unit

test-all:
	uv run --locked pytest

check: lint typecheck arch flows test-all
