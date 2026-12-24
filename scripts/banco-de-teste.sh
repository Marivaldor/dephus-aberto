#!/bin/bash
# Sobe PostgreSQL e Redis descartáveis para desenvolvimento e testes, com os mesmos papéis
# da produção. Senhas fixas: nunca use fora da máquina local ou da integração contínua.
# Uso: scripts/banco-de-teste.sh && source .env.teste
set -euo pipefail
cd "$(dirname "$0")/.."
secrets="$(mktemp -d)"
chmod 755 "$secrets"
for role in owner app backup; do printf 'dev_%s' "$role" >"$secrets/db_${role}_password"; done

docker rm --force dephus-teste-db dephus-teste-redis >/dev/null 2>&1 || true
docker run --detach --name dephus-teste-db --publish 127.0.0.1:55432:5432 \
  --env POSTGRES_PASSWORD=dev --volume "$secrets:/run/secrets:ro" \
  --volume "$PWD/infra/postgres:/docker-entrypoint-initdb.d:ro" pgvector/pgvector:pg18 >/dev/null
docker run --detach --name dephus-teste-redis --publish 127.0.0.1:56379:6379 redis:8 >/dev/null

until docker exec dephus-teste-db pg_isready --quiet --host=127.0.0.1 --username=postgres; do sleep 1; done
# Só para testes: criar o banco de teste e assumir o papel da aplicação dentro dele.
docker exec dephus-teste-db psql -v ON_ERROR_STOP=1 -qU postgres \
  -c "ALTER ROLE dephus_owner CREATEDB" -c "GRANT dephus_app TO dephus_owner"

# O banco de teste nasce do modelo template1, e só o superusuário cria esta extensão.
docker exec dephus-teste-db psql -v ON_ERROR_STOP=1 -qU postgres -d template1 \
  -c "CREATE EXTENSION IF NOT EXISTS vector"

cat >.env.teste <<'ENV'
export DJANGO_SECRET_KEY=somente-testes
export DEPHUS_ENCRYPTION_KEYS=kCorGULS78EDfS9c3GBVX2z10omFRFWxMtGj_aMPwpI=
export DB_HOST=127.0.0.1 DB_PORT=55432 DB_USER=dephus_owner DB_PASSWORD=dev_owner
export REDIS_URL=redis://127.0.0.1:56379/0
export DEPHUS_SIMULATED_AI=1
ENV
echo "Pronto. Rode: source .env.teste"
