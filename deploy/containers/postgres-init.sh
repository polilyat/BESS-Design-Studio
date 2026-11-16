#!/bin/sh
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
\set app_password `cat /run/secrets/postgres_app_password`
CREATE ROLE bess_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'app_password';
ALTER DATABASE bess_studio OWNER TO bess_app;
REVOKE ALL ON DATABASE bess_studio FROM PUBLIC;
SQL
