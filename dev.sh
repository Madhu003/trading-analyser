#!/usr/bin/env bash
# Start backend (FastAPI :8000) and frontend (Vite :5173) together.
# First run creates backend/.venv and installs frontend deps. Ctrl+C stops both.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
BACK="$ROOT/backend"
FRONT="$ROOT/frontend"

if [ ! -x "$BACK/.venv/bin/python" ]; then
  echo "▶ Creating backend/.venv and installing Python deps…"
  python3 -m venv "$BACK/.venv"
  "$BACK/.venv/bin/pip" install -q -r "$BACK/requirements.txt"
fi
if [ ! -d "$FRONT/node_modules" ]; then
  echo "▶ Installing frontend deps…"
  (cd "$FRONT" && npm install)
fi
[ -f "$BACK/.env" ] || echo "ℹ No backend/.env — copy backend/.env.example to use Upstox / Google Sheets."

cleanup() {
  trap - INT TERM EXIT
  echo; echo "▶ Stopping backend and frontend…"
  kill 0 2>/dev/null || true   # whole process group: uvicorn, vite, sed
}
trap cleanup INT TERM EXIT

(cd "$BACK" && .venv/bin/uvicorn api:app --reload --port 8000 2>&1 | sed -l 's/^/[api] /') &
(cd "$FRONT" && npm run dev -- --strictPort 2>&1 | sed -l 's/^/[web] /') &

echo "▶ Backend  http://localhost:8000/docs"
echo "▶ Frontend http://localhost:5173   (Ctrl+C stops both)"
wait
