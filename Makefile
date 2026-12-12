.PHONY: setup test lint format run desktop hud clean

setup:
	uv sync --extra dev

test:
	uv run pytest tests/ -q

lint:
	uv run ruff check src/ tests/
	uv run ruff format --check src/ tests/

format:
	uv run ruff format src/ tests/

run:
	uv run walmai

desktop:
	uv run python -m walmai.desktop

hud:
	cd frontend && npm run dev

clean:
	Clean-Item -Recurse -Force dist, build, *.egg-info -ErrorAction SilentlyContinue
