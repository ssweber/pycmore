# Makefile for development workflows.
# GitHub Actions call uv directly, not this Makefile.

.DEFAULT_GOAL := default

.PHONY: default install lint test upgrade build clean

default: install lint test

install:
	uv sync --locked --all-extras --dev

lint:
	uv run devtools/lint.py

test:
	uv run pytest

upgrade:
	uv lock --upgrade
	uv sync --locked --all-extras --dev

build:
	uv build

clean:
	uv run python -c "import shutil; [shutil.rmtree(p, ignore_errors=True) for p in ('dist', '.pytest_cache')]"
