#!/usr/bin/env bash
# Runs once while the image is built: create the database and fill it with made-up data.
set -euo pipefail
PG=/usr/lib/postgresql/17/bin
state=/srv/state
# The database listens only inside the container. The key protects fictional numbers only.
cat > $state/env <<ENV
DATABASE_URL=postgresql+asyncpg://auditmind_app:local@127.0.0.1:5432/auditmind
MIGRATION_DATABASE_URL=postgresql+asyncpg://auditmind_owner:local@127.0.0.1:5432/auditmind
DATA_ENCRYPTION_KEY=$(python -c 'import secrets; print(secrets.token_hex(32))')
STORAGE_DIR=$state/storage
MODEL_CACHE_DIR=/tmp/models
ENV
set -a; . $state/env; set +a

$PG/initdb -D $state/pg -U admin --auth=trust >/dev/null
cat >> $state/pg/postgresql.conf <<CONF
listen_addresses = '127.0.0.1'
unix_socket_directories = ''
shared_buffers = 16MB
max_connections = 30
CONF
$PG/pg_ctl -D $state/pg -l /tmp/pg.log -w start
sql() { $PG/psql -q -h 127.0.0.1 -U admin -v ON_ERROR_STOP=1 "$@"; }
sql -d postgres -c "CREATE ROLE auditmind_owner LOGIN" \
    -c "CREATE ROLE auditmind_app LOGIN NOSUPERUSER NOBYPASSRLS" \
    -c "CREATE DATABASE auditmind OWNER auditmind_owner"
sql -d auditmind -c "CREATE EXTENSION vector"

cd /srv/backend
.venv/bin/alembic upgrade head
SEED_OUTPUT_DIR=/tmp/seed .venv/bin/python -m app.demo.seed
.venv/bin/python -m app.workers.documents --once
PYTHONPATH=. .venv/bin/python /srv/build_demo.py
$PG/pg_ctl -D $state/pg -m fast -w stop
rm -rf /tmp/models /tmp/seed
# start.sh copies the database, possibly as another user. It holds made-up data only.
chmod -R a+rX $state
