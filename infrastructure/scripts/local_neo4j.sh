#!/bin/sh
# Development Neo4j from the official tarball in .local/neo4j/server, on localhost only.
set -eu
root="$(cd "$(dirname "$0")/../.." && pwd)"
server="$root/.local/neo4j/server"
[ -x "$server/bin/neo4j" ] || { echo "Neo4j is not unpacked in .local/neo4j/server (see README)"; exit 1; }
: "${NEO4J_PASSWORD:?set NEO4J_PASSWORD in .env}"
if [ "${1:-start}" = "stop" ]; then exec "$server/bin/neo4j" stop; fi
if [ ! -f "$server/conf/.auditmind" ]; then
  # The shipped file already sets some of these keys, and Neo4j rejects duplicates: replace.
  for setting in \
    server.default_listen_address=127.0.0.1 \
    server.memory.heap.initial_size=256m \
    server.memory.heap.max_size=512m \
    server.memory.pagecache.size=128m \
    server.http.enabled=false \
    db.tx_log.preallocate=false \
    "db.tx_log.rotation.retention_policy=1 files" \
    dbms.usage_report.enabled=false
  do
    sed -i.bak "/^${setting%%=*}=/d" "$server/conf/neo4j.conf"
    echo "$setting" >> "$server/conf/neo4j.conf"
  done
  "$server/bin/neo4j-admin" dbms set-initial-password "$NEO4J_PASSWORD" >/dev/null
  touch "$server/conf/.auditmind"
fi
"$server/bin/neo4j" status >/dev/null 2>&1 || "$server/bin/neo4j" start
