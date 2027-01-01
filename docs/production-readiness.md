# Production readiness review (Phase 9)

30 December 2026. Reviewed by the author of the code; this is not an independent review.

**Verdict: suitable for a demonstration on your own machine. Not ready for real company data.**

## Blocking real use

1. CI has never run. The Docker stack has run only on one Mac, without HTTPS or a reverse proxy.
2. The language model has never been called, so verification of findings is untested for real.
3. Rule detection is weak outside its scenarios (2 of 11 new situations).
4. No malware scanning of uploads.
5. No independent security test. Open items are in the [evaluation report](evaluation-report.md).
6. No real company data or integrations have been tried.

## Found and fixed in this phase

| Severity | Problem | Fix | Checked by |
|---|---|---|---|
| High | The API believed `X-Forwarded-For` from local callers, so sign-in limits could be avoided by changing it | `--no-proxy-headers`; a proxy is trusted only if configured | Repeated the attack: blocked after 10 tries |
| Medium | A Neo4j or Redis outage marked the whole API unready | Reported as `degraded`, still serving | Test |
| Medium | No restart policy or log rotation in Compose | Added | `docker compose config` only |
| Medium | Stopping a container would cut a worker off mid-job | Workers stop between jobs | Code review only |
| Medium | No way to see queue backlogs or error rates | `/metrics`, request durations in logs | Test |
| Low | API documentation was public in deployment | Off in Compose | `docker compose config` only |
| Low | Demo seeding in the container had nowhere writable | Output goes to the storage volume | `docker compose config` only |
| Low | A fresh install could pick an untested Python version | Pinned to 3.12 | Fresh copy |

## Docker test

Built and started from empty volumes, then checked through the web container:

- All services healthy; API documentation off; the API and workers run as a non-root user.
- Demo data seeded, 247 documents processed, search, 19 investigations with no failed agent, graph view, an approval, audit chain intact, metrics refused without the token.
- Uploads of 9 MB and 15 MB stored whole; 21 MB refused.
- Stopping took 1 second; data survived removing and recreating the containers.
- The documented backup and restore commands worked.

It found two defects, both fixed:

| Severity | Problem | Fix |
|---|---|---|
| High | A new installation could not start on Docker Desktop for macOS: the database setup script was refused permission to run | Replaced with a plain SQL file |
| High | The web server cut request bodies off at 10 MB, so larger uploads failed (in development too) | Limit raised to just above the API's 20 MB |

The load test below was not run in Docker.

## Load test

`make load`, on a temporary copy with demo data: one API process on an 8 GB laptop that also ran the load generator. Read requests only, 10 seconds per level.

| Concurrent users | Requests per second | Median | p95 | Errors |
|---|---|---|---|---|
| 1 | 142 | 3 ms | 15 ms | 0 |
| 10 | 154 | 37 ms | 149 ms | 0 |
| 50 | 147 | 338 ms | 495 ms | 0 |

Throughput stops rising at about 150 requests per second, so one API process is the limit here; more users only wait longer. Three investigation workers handled 19 cases with no duplicated work. Not tested: writes, uploads, OCR under load, many organizations, long runs, and anything with the model on.

## Clean install

From a fresh copy of the project on the same laptop, with the system tools already installed and package caches present:

- Backend: dependencies, new database, migrations, API start, registration and both workers worked.
- Web: `npm ci`, production build and type check passed.
- The production build was checked in a browser: sign-in, overview and running the checks.

Not tested: a different computer or installing the system tools.

## Not built

Mock MCP server, OpenTelemetry and Langfuse tracing, PDF reports, case assignment, automated browser tests, screen-reader testing.
