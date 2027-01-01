#!/usr/bin/env bash
# A private PostgreSQL for development without Docker. Data lives in .local/, port 54329.
# Usage: local_db.sh start | stop
set -euo pipefail
cd "$(dirname "$0")/../.."
export LC_ALL=en_US.UTF-8
DATA=.local/pg
PORT=${PG_PORT:-54329}

case "${1:-}" in
start)
  if [ ! -f .env ]; then
    owner=$(openssl rand -hex 16); app=$(openssl rand -hex 16)
    umask 077
    cat > .env <<ENV
POSTGRES_PASSWORD=$owner
APP_DB_PASSWORD=$app
NEO4J_PASSWORD=$(openssl rand -hex 16)
DATABASE_URL=postgresql+asyncpg://auditmind_app:$app@127.0.0.1:$PORT/auditmind
MIGRATION_DATABASE_URL=postgresql+asyncpg://auditmind_owner:$owner@127.0.0.1:$PORT/auditmind
ENV
    echo "Created .env with random secrets"
  fi
  # Added in Phase 2; older .env files do not have it.
  grep -q '^DATA_ENCRYPTION_KEY=' .env || echo "DATA_ENCRYPTION_KEY=$(openssl rand -hex 32)" >> .env
  set -a; . ./.env; set +a
  fresh=0
  if [ ! -d "$DATA" ]; then
    mkdir -p .local
    pwfile=$(mktemp); printf '%s' "$POSTGRES_PASSWORD" > "$pwfile"
    initdb -D "$DATA" -U auditmind_owner --auth=scram-sha-256 --pwfile="$pwfile" >/dev/null
    rm -f "$pwfile"
    fresh=1
  fi
  pg_ctl -D "$DATA" status >/dev/null 2>&1 || pg_ctl -D "$DATA" -l .local/pg.log -w \
    -o "-p $PORT -c listen_addresses=127.0.0.1 -c unix_socket_directories=''" start >/dev/null
  if [ "$fresh" = 1 ]; then
    export PGPASSWORD="$POSTGRES_PASSWORD"
    psql -q -h 127.0.0.1 -p $PORT -U auditmind_owner -d postgres -v ON_ERROR_STOP=1 \
      -c "CREATE DATABASE auditmind"
    psql -q -h 127.0.0.1 -p $PORT -U auditmind_owner -d auditmind -v ON_ERROR_STOP=1 \
      -v app_password="$APP_DB_PASSWORD" -f infrastructure/scripts/create_app_role.sql
  fi
  echo "PostgreSQL running on 127.0.0.1:$PORT"
  ;;
stop)
  pg_ctl -D "$DATA" -m fast -w stop
  ;;
*)
  echo "usage: $0 start|stop" >&2; exit 2
  ;;
esac
