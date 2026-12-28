#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

if ! command -v uv >/dev/null 2>&1; then
  echo "uv is required: https://docs.astral.sh/uv/" >&2
  exit 1
fi

if [ ! -d .venv ]; then
  uv venv .venv --python python3
fi

uv pip install --python .venv/bin/python -e tools/ticket-adapter -e harness/langchain "pytest>=8"
echo "installed: report-agent (harness/langchain), ticket-adapter (tools/ticket-adapter)"
