-- Run once by a database administrator: psql -v app_password=... -f create_app_role.sql
CREATE ROLE auditmind_app LOGIN PASSWORD :'app_password'
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
