#!/usr/bin/env bash
# Every test, backend and frontend. Both deploy scripts run this first and stop if anything fails.
#   ./test.sh            all
#   ./test.sh backend    pytest only
#   ./test.sh frontend   typecheck + vitest only
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
WHAT="${1:-all}"

if [[ "$WHAT" != frontend ]]; then
  echo "▶ backend: pytest (throwaway SQLite databases, no network, no real orders)"
  (cd "$ROOT/backend" && .venv/bin/python -m pytest)
fi
if [[ "$WHAT" != backend ]]; then
  echo "▶ frontend: TypeScript (strict)"
  (cd "$ROOT/frontend" && npm run --silent typecheck)
  echo "▶ frontend: vitest"
  (cd "$ROOT/frontend" && npm test --silent)
fi
echo "✓ all tests passed"
