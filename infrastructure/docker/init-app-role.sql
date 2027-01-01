-- Run by the PostgreSQL image on first start. Plain SQL, so it needs no execute permission:
-- a mounted shell script fails with "Permission denied" on Docker Desktop for macOS.
\getenv app_password APP_DB_PASSWORD
\i /scripts/create_app_role.sql
