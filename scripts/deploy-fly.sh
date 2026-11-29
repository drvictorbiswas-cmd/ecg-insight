#!/usr/bin/env bash
# Deploy ECG Insight to Fly.io as two apps (API + web).
#
# Usage:  FLY_API_TOKEN=... scripts/deploy-fly.sh [api-app] [web-app]
# Defaults: ecg-insight-api / ecg-insight-web, region from the fly.toml files.
#
# Safe to re-run: app creation is idempotent, secrets are only set when missing
# from the environment, and the web image is rebuilt whenever ECG_API_URL changes.
set -euo pipefail

API_APP="${1:-ecg-insight-api}"
WEB_APP="${2:-ecg-insight-web}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
API_URL="https://${API_APP}.fly.dev"
WEB_URL="https://${WEB_APP}.fly.dev"

command -v flyctl >/dev/null || { echo "flyctl is not installed: curl -L https://fly.io/install.sh | sh" >&2; exit 1; }
[[ -n "${FLY_API_TOKEN:-}" ]] || { echo "FLY_API_TOKEN is not set (Settings -> Project settings -> Secrets)" >&2; exit 1; }

create_app() {  # app names are global; "already exists" is the normal re-run case
  flyctl apps create "$1" >/dev/null 2>&1 || echo "app $1 already exists — continuing"
}

echo "==> API: $API_APP ($API_URL)"
create_app "$API_APP"
( cd "$ROOT/backend" && flyctl deploy --remote-only --ha=false -a "$API_APP" )

if [[ -n "${ECG_SHARE_SECRET:-}" ]]; then
  flyctl secrets set ECG_SHARE_SECRET="$ECG_SHARE_SECRET" -a "$API_APP" >/dev/null
  echo "    set ECG_SHARE_SECRET"
else
  echo "    WARNING: ECG_SHARE_SECRET not set — share links use the dev default key" >&2
fi
flyctl secrets set ECG_ALLOWED_ORIGINS="$WEB_URL" -a "$API_APP" >/dev/null

echo "==> Web: $WEB_APP ($WEB_URL) proxying to $API_URL"
create_app "$WEB_APP"
( cd "$ROOT/frontend" && flyctl deploy --remote-only --ha=false -a "$WEB_APP" \
    --build-arg "ECG_API_URL=$API_URL" )

echo "==> Verifying"
for i in $(seq 1 30); do
  curl -fsS "$API_URL/api/health" >/dev/null 2>&1 && break
  sleep 5
done
curl -fsS "$API_URL/api/health" | head -c 200; echo
curl -fsS -o /dev/null -w "web %{http_code}\n" "$WEB_URL/"
curl -fsS "$WEB_URL/api/backend/health" | head -c 120; echo
echo "Done: $WEB_URL"
