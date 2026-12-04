.PHONY: install test lint format typecheck check clean

install:
	uv sync --group dev

test:
	uv run pytest

lint:
	uv run ruff check .

format:
	uv run ruff check --fix .
	uv run ruff format .

typecheck:
	uv run pyright

check:
	uv run ruff check .
	uv run ruff format --check .
	uv run pyright
	uv run pytest

clean:
	rm -rf .pytest_cache .ruff_cache .coverage htmlcov dist build
