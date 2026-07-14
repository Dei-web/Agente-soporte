.PHONY: help install sync lint typecheck test test-unit test-integration audit run dry clean

help:
	@echo "install         - uv sync (instala deps + Python 3.12 si hace falta)"
	@echo "lint            - ruff check + format check"
	@echo "fix             - ruff check --fix + ruff format"
	@echo "typecheck       - mypy strict"
	@echo "test            - pytest (todos)"
	@echo "test-unit       - pytest solo unit"
	@echo "test-integration - pytest solo integration (requiere docker-compose up)"
	@echo "audit           - ejecuta audit-states contra Freshservice real"
	@echo "audit-json      - audit-states con output JSON"
	@echo "run             - ejecuta el daemon (espera al cron)"
	@echo "run-once        - ejecuta una vez ignorando el cron"
	@echo "dry             - run-once en modo dry-run"

install:
	uv sync --all-extras

lint:
	uv run ruff check .
	uv run ruff format --check .

fix:
	uv run ruff check --fix .
	uv run ruff format .

typecheck:
	uv run mypy src

test:
	uv run pytest

test-unit:
	uv run pytest tests/unit

test-integration:
	uv run pytest tests/integration -m integration

audit:
	uv run audit-states

audit-json:
	uv run audit-states --json

run:
	uv run agent run

run-once:
	uv run agent run --once

dry:
	uv run agent run --once --dry-run

clean:
	rm -rf .pytest_cache .mypy_cache .ruff_cache .coverage htmlcov build dist *.egg-info
