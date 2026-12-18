# Makefile for development workflows.
# GitHub Actions call uv directly, not this Makefile.

.DEFAULT_GOAL := default

.PHONY: default install lint test upgrade build clean docs-generate docs-serve docs-build docs-check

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

docs-generate:
	uv run --group docs python devtools/prepare_docs.py
	uv run --group docs python docs/gen_reference.py --output-dir docs_build
	uv run --group docs python docs/gen_llms.py --docs-dir docs_build --output-file docs_build/llms.txt

docs-serve: docs-generate
	uv run --group docs zensical serve

docs-build: docs-generate
	uv run --group docs zensical build --clean --strict

docs-check: docs-build
	uv run --group docs python devtools/check_docs_site.py docs_build site
	uv run --group docs python .github/scripts/check_public_site.py site

clean:
	uv run python -c "import shutil; [shutil.rmtree(p, ignore_errors=True) for p in ('dist', '.pytest_cache', 'docs_build', 'site')]"
