#!/usr/bin/env bash
# Deploy everything to the Firebase / Google Cloud project:
#   backend  -> Cloud Run service (FastAPI container; secrets from Secret Manager)
#   frontend -> Firebase Hosting site (React build, calls the Cloud Run API directly)
#
#   ./deploy.sh            # backend + frontend
#   ./deploy.sh backend    # only the API
#   ./deploy.sh frontend   # only the web app
#
# Needs: the project on the Blaze (pay-as-you-go) plan, `gcloud` and `firebase` logged in,
# backend/.env and frontend/.env.local filled in. Secrets are read from backend/.env and stored in
# Secret Manager — they never go into the image, the repo or the frontend bundle.
set -euo pipefail

PROJECT=paper-trading-003
REGION=asia-south1                       # Mumbai
SERVICE=trading-api
SITE=upstox-trading-003-268eb            # Firebase Hosting site of the web app
SECRETS=(DATABASE_URL UPSTOX_API_KEY UPSTOX_API_SECRET)

ROOT="$(cd "$(dirname "$0")" && pwd)"
WHAT="${1:-all}"
WEB_URL="https://$SITE.web.app"
NUMBER="$(gcloud projects describe "$PROJECT" --format='value(projectNumber)')"
# API address the web app calls. Default: the Cloud Run service. Override for another server, e.g.
#   API_URL=https://15-206-160-110.sslip.io ./deploy.sh frontend      (AWS Lightsail, see deploy-lightsail.sh)
API_URL="${API_URL:-https://$SERVICE-$NUMBER.$REGION.run.app}"

envval() {  # value of KEY in backend/.env (never printed)
  "$ROOT/backend/.venv/bin/python" -c "import sys; from dotenv import dotenv_values; print(dotenv_values(sys.argv[1]).get(sys.argv[2]) or '', end='')" \
    "$ROOT/backend/.env" "$1"
}

if [[ "$WHAT" != frontend && "$(gcloud billing projects describe "$PROJECT" --format='value(billingEnabled)')" != "True" ]]; then
  echo "✗ $PROJECT is on the free Spark plan. Cloud Run needs Blaze:"
  echo "  https://console.firebase.google.com/project/$PROJECT/usage/details  → Modify plan → Blaze"
  [[ "$WHAT" == frontend ]] || exit 1
fi

deploy_backend() {
  echo "▶ tests (backend)"
  "$ROOT/test.sh" backend || { echo "✗ tests failed — not deploying"; exit 1; }
  echo "▶ enabling APIs"
  gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com \
    secretmanager.googleapis.com --project "$PROJECT" --quiet

  echo "▶ secrets → Secret Manager"
  local runtime_sa="$NUMBER-compute@developer.gserviceaccount.com"
  for name in "${SECRETS[@]}"; do
    value="$(envval "$name")"
    [[ -n "$value" ]] || { echo "✗ $name is empty in backend/.env"; exit 1; }
    if ! gcloud secrets describe "$name" --project "$PROJECT" >/dev/null 2>&1; then
      gcloud secrets create "$name" --replication-policy=automatic --project "$PROJECT" --quiet >/dev/null
    fi
    current="$(gcloud secrets versions access latest --secret "$name" --project "$PROJECT" 2>/dev/null || true)"
    if [[ "$current" != "$value" ]]; then
      printf '%s' "$value" | gcloud secrets versions add "$name" --data-file=- --project "$PROJECT" --quiet >/dev/null
      echo "  $name updated"
    fi
    gcloud secrets add-iam-policy-binding "$name" --member "serviceAccount:$runtime_sa" \
      --role roles/secretmanager.secretAccessor --project "$PROJECT" --quiet >/dev/null
  done

  echo "▶ Cloud Run: $SERVICE ($REGION)"
  local envfile; envfile="$(mktemp)"; trap 'rm -f "$envfile"' RETURN
  cat > "$envfile" <<EOF
FIREBASE_PROJECT_ID: "$(envval FIREBASE_PROJECT_ID)"
AUTH_ALLOWED_EMAILS: "$(envval AUTH_ALLOWED_EMAILS)"
FRONTEND_URL: "$WEB_URL"
CORS_ORIGINS: "$WEB_URL,https://$SITE.firebaseapp.com,http://localhost:5173"
UPSTOX_REDIRECT_URI: "$API_URL/api/upstox/callback"
LOG_LEVEL: "INFO"
EOF
  # max-instances 1: Upstox login states and order-confirmation tokens live in memory
  gcloud run deploy "$SERVICE" --source "$ROOT/backend" --region "$REGION" --project "$PROJECT" \
    --allow-unauthenticated --max-instances 1 --min-instances 0 --cpu 2 --memory 2Gi --timeout 600 \
    --env-vars-file "$envfile" \
    --set-secrets "$(IFS=,; for s in "${SECRETS[@]}"; do printf '%s=%s:latest,' "$s" "$s"; done | sed 's/,$//')" \
    --quiet
  curl -fsS "$API_URL/api/health" && echo "  ✓ $API_URL is up"
}

deploy_frontend() {
  echo "▶ tests (frontend)"
  "$ROOT/test.sh" frontend || { echo "✗ tests failed — not deploying"; exit 1; }
  echo "▶ allowing $SITE domains for Firebase sign-in"
  local token; token="$(gcloud auth print-access-token)"
  "$ROOT/backend/.venv/bin/python" - "$PROJECT" "$SITE" "$token" <<'PY'
import sys
import requests  # brings its own CA certificates
project, site, token = sys.argv[1:4]
url = f"https://identitytoolkit.googleapis.com/admin/v2/projects/{project}/config"
h = {"Authorization": f"Bearer {token}", "x-goog-user-project": project}
cfg = requests.get(url, headers=h, timeout=20)
cfg.raise_for_status()
domains = cfg.json().get("authorizedDomains", [])
want = [f"{site}.web.app", f"{site}.firebaseapp.com"]
if not all(d in domains for d in want):
    r = requests.patch(url, params={"updateMask": "authorizedDomains"}, headers=h, timeout=20,
                       json={"authorizedDomains": domains + [d for d in want if d not in domains]})
    r.raise_for_status()
    print("  added", ", ".join(want))
else:
    print("  already allowed")
PY

  echo "▶ building the web app (API: $API_URL)"
  (cd "$ROOT/frontend" && VITE_API_BASE="$API_URL/api" npm run build)
  echo "▶ Firebase Hosting: $SITE"
  (cd "$ROOT" && firebase deploy --only hosting:web --project "$PROJECT" --non-interactive)
}

case "$WHAT" in
  backend) deploy_backend ;;
  frontend) deploy_frontend ;;
  all) deploy_backend; deploy_frontend ;;
  *) echo "usage: $0 [all|backend|frontend]"; exit 1 ;;
esac

cat <<EOF

✓ Web app : $WEB_URL
✓ API     : $API_URL   (docs: $API_URL/docs)

Upstox: the redirect URL registered on your Upstox app must be
        $API_URL/api/upstox/callback
EOF
