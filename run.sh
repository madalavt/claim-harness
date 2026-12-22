#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export UV_CACHE_DIR="${UV_CACHE_DIR:-/tmp/harness-poc-uv}"
uv sync --frozen
.venv/bin/python -m playwright install chromium
npm --prefix frontend ci --cache "${NPM_CONFIG_CACHE:-/tmp/harness-poc-npm}"
npm --prefix frontend run build
exec .venv/bin/python -m uvicorn server:app --host 127.0.0.1 --port 8787
