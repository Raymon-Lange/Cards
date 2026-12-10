#!/usr/bin/env bash

# Run the web client's checks: type-check, Vitest unit tests, production build,
# and the Playwright smoke test (which starts Server.py on ports 15550/15551/18080).
#
# Usage: scripts/run_web_tests.sh [--unit-only]
# Env:   PYTHON=/path/to/python   interpreter with requirements.txt installed
#                                 (default: ./venv/bin/python if present, else python3)

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
WEB_DIR="$ROOT_DIR/web"

if [[ -z "${PYTHON:-}" ]]; then
    if [[ -x "$ROOT_DIR/venv/bin/python" ]] && "$ROOT_DIR/venv/bin/python" -c "import websockets, pygame" 2>/dev/null; then
        PYTHON="$ROOT_DIR/venv/bin/python"
    else
        PYTHON="python3"
    fi
fi
export PYTHON

cd "$WEB_DIR"
[[ -d node_modules ]] || npm ci

echo "==> Unit tests (Vitest)"
npx vitest run

[[ "${1:-}" == "--unit-only" ]] && exit 0

echo "==> Type-check and build"
npm run build

echo "==> Smoke test (Playwright, server: $PYTHON)"
npx playwright test
