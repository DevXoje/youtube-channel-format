#!/bin/sh
# The exact quality gate CI runs. If this passes locally, CI has no surprises.
set -eu
cd "$(dirname "$0")/.."
uv sync --locked
uv run ruff format --check .
uv run ruff check .
uv run pyright
uv run pytest -q
gitleaks git --redact --no-banner .
