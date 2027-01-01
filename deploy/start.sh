#!/usr/bin/env bash
# Start the database, the API (inside the container only) and the website.
set -euo pipefail
set -a; . /srv/state/env; set +a
export HOME=/tmp   # the running user may have no usable home
export READ_ONLY=true SEARCH_MODE=text LLM_ENABLED=false API_DOCS=false API_RATE_PER_MINUTE=3000
export ALLOWED_ORIGINS='[]'
# The host may give a read-only disk or another user, so the database runs from a copy in /tmp.
# PostgreSQL refuses to run as root.
if [ "$(id -u)" = 0 ]; then exec setpriv --reuid=app --regid=app --init-groups bash "$0"; fi
rm -rf /tmp/pg
cp -r /srv/state/pg /tmp/pg
chmod 700 /tmp/pg
/usr/lib/postgresql/17/bin/pg_ctl -D /tmp/pg -l /tmp/pg.log -w start || { cat /tmp/pg.log; exit 1; }
cd /srv/backend
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers &
# Open the public port only when the API answers, so the first visitor never sees an error.
for _ in $(seq 100); do (exec 3<>/dev/tcp/127.0.0.1/8000) 2>/dev/null && break; sleep 0.2; done
cd /srv/web
HOSTNAME=0.0.0.0 PORT="${PORT:-10000}" node server.js &
wait -n   # if either stops, stop the container so the host restarts it
