SHELL := /bin/bash
.SHELLFLAGS := -o pipefail -c

.PHONY: install sync dev test lint format typecheck prose check db-create \
	migrate-local migrate-remote secrets deploy clean

install:
	uv sync --all-groups

sync:
	uv run pywrangler sync

dev:
	@umask 077 && mkdir -p logs && \
		uv run pywrangler dev 2>&1 | \
		tee -a "logs/worker-dev-$$(date +%F).log"

test:
	uv run pytest

lint:
	uv run ruff check .

format:
	uv run ruff check --fix .
	uv run ruff format .

typecheck:
	uv run pyright

prose:
	vale sync
	vale README.md docs src tests

check:
	uv run python -m compileall -q src tests
	uv run ruff check .
	uv run ruff format --check .
	uv run interrogate src
	vale sync
	vale README.md docs src tests
	uv run pyright
	uv run pytest

db-create:
	uv run pywrangler d1 create auth-thavarshan-com

migrate-local:
	uv run pywrangler d1 migrations apply auth-thavarshan-com --local

migrate-remote:
	uv run pywrangler d1 migrations apply auth-thavarshan-com --remote

secrets:
	uv run pywrangler secret put JWT_PRIVATE_KEY
	uv run pywrangler secret put ARGONAUT_HMAC_SECRET
	uv run pywrangler secret put RESEND_API_KEY
	uv run pywrangler secret put EMAIL_FROM

deploy:
	uv run pywrangler deploy

clean:
	rm -rf .pytest_cache .ruff_cache .coverage htmlcov coverage.xml dist build \
		python_modules .venv-workers pylock.toml
