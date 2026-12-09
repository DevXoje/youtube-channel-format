#!/bin/sh
# Idempotent setup: check tools, install dependencies, enable versioned hooks.
set -eu
cd "$(dirname "$0")/.."
for tool in uv git gitleaks; do
    command -v "$tool" >/dev/null 2>&1 || {
        echo "setup: missing required tool: $tool" >&2
        exit 1
    }
done
uv sync --locked
git config --local core.hooksPath .githooks
echo "setup: dependencies installed and hooks enabled (.githooks)."
