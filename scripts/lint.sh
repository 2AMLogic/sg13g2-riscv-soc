#!/usr/bin/env bash
# ruff at a pinned version over the four harnesses, each with its own ruff.toml.
# Uses an installed ruff of exactly that version, else fetches it with uvx.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

RUFF_VERSION=0.17.1

if command -v ruff >/dev/null && [ "$(ruff --version)" = "ruff $RUFF_VERSION" ]; then
    ruff=(ruff)
elif command -v uvx >/dev/null; then
    ruff=(uvx "ruff@$RUFF_VERSION")
else
    echo "lint: needs ruff $RUFF_VERSION (pipx install ruff==$RUFF_VERSION) or uvx" >&2
    exit 1
fi

"${ruff[@]}" check flow/area flow/timing flow/cve2-par verification/footprint
