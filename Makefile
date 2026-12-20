.PHONY: check lint format-check test format

check: lint format-check test

lint:
	uv lock --check
	uv run ruff check .

format-check:
	uv run ruff format --check .

test:
	uv run pytest

format:
	uv run ruff format .
