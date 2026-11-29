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
for port in 8000 5173; do
  if lsof -nP -iTCP:$port -sTCP:LISTEN >/dev/null 2>&1; then
    echo "✖ Port $port is already in use — is the app already running? (open http://localhost:5173)"
    exit 1
  fi
done
[ -f "$BACK/.env" ] || echo "ℹ No backend/.env — copy backend/.env.example to use Upstox / Google Sheets."

# Stop only what this script started (uvicorn + reload worker, npm + vite, sed),
# never the caller's process group — safe when launched from another script or cron.
kill_tree() {
  local child
  for child in $(pgrep -P "$1"); do kill_tree "$child"; done
  kill -TERM "$1" 2>/dev/null || true
}
cleanup() {
  trap - INT TERM EXIT
  echo; echo "▶ Stopping backend and frontend…"
  for child in $(pgrep -P $$); do kill_tree "$child"; done
  wait 2>/dev/null || true
}
trap cleanup INT TERM EXIT

(cd "$BACK" && .venv/bin/uvicorn api:app --reload --port 8000 2>&1 | sed -l 's/^/[api] /') &
(cd "$FRONT" && npm run dev -- --strictPort 2>&1 | sed -l 's/^/[web] /') &

echo "▶ Backend  http://localhost:8000/docs"
echo "▶ Frontend http://localhost:5173   (Ctrl+C stops both)"
wait
