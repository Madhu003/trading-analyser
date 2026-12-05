#!/usr/bin/env bash
# Update the backend on the AWS Lightsail server: pull the latest code, install packages, restart.
#
#   ./deploy-lightsail.sh            # pull + install + restart + health check
#   ./deploy-lightsail.sh logs       # follow the backend logs
#   ./deploy-lightsail.sh status     # service / nginx / certificate status
#   ./deploy-lightsail.sh setup-sqlite   # once: copy Supabase into the server's SQLite file, push keys, daily backup
#   ./deploy-lightsail.sh backup     # download the newest database backup to backend/db/backups/
#
# Server layout (set up once, see the deployment guide):
#   ~/trading-analyser/backend   code + venv/ + .env (secrets live only on the server)
#   systemd service  myapp       uvicorn api:app on 127.0.0.1:8000
#   nginx + Let's Encrypt        https://$DOMAIN -> 127.0.0.1:8000
set -euo pipefail

HOST="${LIGHTSAIL_HOST:-15.206.160.110}"
DOMAIN="${LIGHTSAIL_DOMAIN:-15-206-160-110.sslip.io}"
KEY_SRC="${LIGHTSAIL_KEY:-$HOME/Downloads/Lightsail Default Key.pem}"
KEY="$HOME/.ssh/lightsail-trading.pem"

# ssh refuses keys other users can read: keep a private copy
if [[ ! -f "$KEY" ]]; then
  [[ -f "$KEY_SRC" ]] || { echo "✗ key not found: $KEY_SRC (set LIGHTSAIL_KEY)"; exit 1; }
  mkdir -p "$HOME/.ssh" && cp "$KEY_SRC" "$KEY" && chmod 600 "$KEY"
fi
remote() { ssh -i "$KEY" -o StrictHostKeyChecking=accept-new "ubuntu@$HOST" "$@"; }

case "${1:-deploy}" in
  logs)   remote 'sudo journalctl -u myapp -f -n 50' ;;
  status) remote 'systemctl is-active myapp nginx; sudo certbot certificates 2>/dev/null | grep -E "Domains|Expiry"; free -m | sed -n "1,3p"' ;;
  deploy)
    # 1. every test on this machine, and only code that is pushed (the server pulls from git)
    "$(dirname "$0")/test.sh" || { echo "✗ tests failed — not deploying"; exit 1; }
    git -C "$(dirname "$0")" fetch -q origin
    if [[ "$(git -C "$(dirname "$0")" rev-parse HEAD)" != "$(git -C "$(dirname "$0")" rev-parse '@{u}')" ]]; then
      echo "✗ local commits are not pushed (or the branch is behind) — push first, then deploy"; exit 1
    fi
    # 2. pull on the server and run the backend tests THERE; roll back without restarting if they fail
    remote 'set -e
      cd ~/trading-analyser
      PREV=$(git rev-parse HEAD)
      git pull --ff-only
      backend/venv/bin/pip install -q -r backend/requirements-dev.txt
      if ! (cd backend && venv/bin/python -m pytest -q); then
        echo "✗ server tests failed — rolling back to $PREV, the running app is untouched"
        git reset -q --hard "$PREV"
        backend/venv/bin/pip install -q -r backend/requirements.txt
        exit 1
      fi
      sudo systemctl restart myapp
      sleep 3
      systemctl is-active myapp
      git log --oneline -1'
    curl -fsS "https://$DOMAIN/api/health" && echo "  ✓ https://$DOMAIN is up" \
      || echo "✗ https://$DOMAIN not reachable from here — is port 443 open in the Lightsail firewall?"
    ;;
  setup-sqlite)
    # stop the API so nothing is written to Supabase between the copy and the switch, then copy + start
    remote 'set -e
      cd ~/trading-analyser
      sudo systemctl stop myapp
      git pull --ff-only
      backend/venv/bin/pip install -q -r backend/requirements.txt
      cd backend
      venv/bin/python -m scripts.migrate_from_postgres
      grep -q "^VAPID_PRIVATE_KEY=." .env || venv/bin/python main.py vapid
      grep -q "^PUSH_REMINDERS=" .env || printf "\nPUSH_REMINDERS=on\nPUSH_REMINDER_TIMES=09:00\n" >> .env
      venv/bin/python -m scripts.backup_sqlite
      { crontab -l 2>/dev/null | grep -v scripts.backup_sqlite || true
        echo "30 20 * * * cd $HOME/trading-analyser/backend && venv/bin/python -m scripts.backup_sqlite >> db/backup.log 2>&1"; } | crontab -
      sudo systemctl start myapp
      sleep 3
      systemctl is-active myapp
      git log --oneline -1'
    curl -fsS "https://$DOMAIN/api/health" && echo "  ✓ https://$DOMAIN is up on SQLite"
    ;;
  backup)
    mkdir -p "$(dirname "$0")/backend/db/backups"
    latest="$(remote 'ls -1t ~/trading-analyser/backend/db/backups/*.sqlite3 | head -1')"
    scp -i "$KEY" "ubuntu@$HOST:$latest" "$(dirname "$0")/backend/db/backups/" && echo "  ✓ downloaded $(basename "$latest")"
    ;;
  *) echo "usage: $0 [deploy|logs|status|setup-sqlite|backup]"; exit 1 ;;
esac
