#!/usr/bin/env bash
# Start the database, the API (inside the container only) and the website.
set -euo pipefail
set -a; . /srv/state/env; set +a
export READ_ONLY=true SEARCH_MODE=text LLM_ENABLED=false API_DOCS=false API_RATE_PER_MINUTE=3000
export ALLOWED_ORIGINS='[]'
/usr/lib/postgresql/17/bin/pg_ctl -D /srv/state/pg -l /tmp/pg.log -w start
cd /srv/backend
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers &
cd /srv/web
HOSTNAME=0.0.0.0 PORT="${PORT:-10000}" node server.js &
wait -n   # if either stops, stop the container so the host restarts it
