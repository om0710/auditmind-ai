# Operations

The whole stack was built and tested on one Mac with Docker Desktop (4 GB given to Docker). It has not been run on a Linux server or behind HTTPS. Allow about 8 GB of free disk for the first build.

## Deploying

**There is no sign-in, so this must not be deployed where anyone else can reach it.** Docker
Compose publishes its ports on 127.0.0.1 only; keep it that way.

1. Copy `.env.example` to `.env` and set the four secrets (`openssl rand -hex 32`, or `-hex 16` for passwords).
2. Keep a copy of `DATA_ENCRYPTION_KEY` somewhere else. Without it, stored bank and tax numbers are lost.
3. `docker compose up --build -d`. Migrations run before the API starts.
4. Load the demo data (below). It creates the user the app acts as.

The first document processed downloads about 150 MB of search models, so the server needs outbound access once.

## Demo data

```bash
docker compose exec api .venv/bin/python -m app.demo.seed
docker compose exec api cat /srv/storage/.local/demo-company-accounts.txt
```

Never seed a system that holds real data.

## If the first start fails

The database creates its application role only when its volume is empty. If that first start was interrupted, `migrate` fails with `role "auditmind_app" does not exist`. On a **new** installation only, `docker compose down -v` deletes all volumes, and the next start repeats the setup.

## Monitoring

| What | How |
|---|---|
| Process is up | `GET /health/live` |
| Can serve | `GET /health/ready`. 503 only if the database is unusable; `degraded` means Redis or Neo4j is down |
| Metrics | `GET /metrics` with `Authorization: Bearer $METRICS_TOKEN` (off until the token is set) |
| Logs | JSON on standard output, with request and organization IDs and request duration |
| Audit log integrity | Audit log page, or `GET /api/audit-logs/verify` |

Alert on: responses with status 5xx; `auditmind_queue_items{queue="..._waiting"}` staying above zero (a worker has stopped); readiness failing or degraded.

Metrics are counted per API process and reset on restart. There are no traces (OpenTelemetry and Langfuse are not integrated), dashboards or alert rules.

## Backup and restore

Three things must be backed up together: the database, the uploaded files and `.env`.

```bash
docker compose exec -T postgres pg_dump -U auditmind_owner -Fc auditmind > auditmind.dump
docker compose exec -T api tar -C /srv/storage -cf - . > documents.tar
```

Restore into an empty database. The `auditmind_app` role must exist first (the Compose database creates it on first start):

```bash
docker compose exec -T postgres pg_restore -U auditmind_owner -d auditmind --clean --if-exists < auditmind.dump
docker compose exec -T api tar -C /srv/storage -xf - < documents.tar
```

These commands were run against a test stack: the dump restored and row counts matched. That restore went over the same database, not onto a new server. Neo4j needs no backup: the graph is rebuilt from the database.

## Stopping and upgrading

Workers finish their current job when asked to stop. A killed investigation resumes from its checkpoint. To upgrade: back up, then `docker compose up --build -d`.
