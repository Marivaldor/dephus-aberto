#!/bin/bash
# Executado uma única vez, na criação do volume do PostgreSQL.
# dephus_owner:  dono das tabelas, usado apenas nas migrações
# dephus_app:    usado pela aplicação, sujeito ao isolamento por linha
# dephus_backup: somente leitura, enxerga todas as linhas para o backup
set -euo pipefail

secret() { cat "/run/secrets/$1"; }

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
  -v owner_pw="$(secret db_owner_password)" \
  -v app_pw="$(secret db_app_password)" \
  -v backup_pw="$(secret db_backup_password)" <<'SQL'
CREATE ROLE dephus_owner LOGIN PASSWORD :'owner_pw' NOSUPERUSER NOCREATEROLE NOBYPASSRLS;
CREATE ROLE dephus_app LOGIN PASSWORD :'app_pw' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
CREATE ROLE dephus_backup LOGIN PASSWORD :'backup_pw' NOSUPERUSER NOCREATEDB NOCREATEROLE BYPASSRLS;
GRANT pg_read_all_data TO dephus_backup;
ALTER ROLE dephus_app SET statement_timeout = '30s';
ALTER ROLE dephus_app SET idle_in_transaction_session_timeout = '60s';
CREATE DATABASE dephus OWNER dephus_owner;
REVOKE ALL ON DATABASE dephus FROM PUBLIC;
GRANT CONNECT ON DATABASE dephus TO dephus_app, dephus_backup;
SQL

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname dephus <<'SQL'
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT ALL ON SCHEMA public TO dephus_owner;
GRANT USAGE ON SCHEMA public TO dephus_app, dephus_backup;
CREATE EXTENSION IF NOT EXISTS vector;
SQL
