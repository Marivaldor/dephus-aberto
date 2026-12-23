#!/bin/bash
# Restaura um backup cifrado.
#   scripts/restaurar.sh ARQUIVO.dump.cms backup.key                testa em um banco temporário
#   scripts/restaurar.sh ARQUIVO.dump.cms backup.key --substituir   troca o banco em uso
# Na troca, o banco anterior é mantido com outro nome, o que permite voltar atrás.
# DEPHUS_BACKUP_PASSIN aceita o formato -passin do openssl (ex.: file:/caminho) para automação.
set -euo pipefail
umask 077

file="$(realpath "${1:?Informe o arquivo de backup}")"
key="$(realpath "${2:?Informe a chave privada}")"
mode="${3:-}"
[[ -z "$mode" || "$mode" == "--substituir" ]] || { echo "Opção desconhecida: $mode" >&2; exit 1; }
cd "$(dirname "$0")/.."

(cd "$(dirname "$file")" && sha256sum --check --quiet "$(basename "$file").sha256")

plain="$(mktemp)"
trap 'rm -f "$plain"' EXIT
openssl cms -decrypt -binary -inform DER -in "$file" -inkey "$key" -out "$plain" \
  ${DEPHUS_BACKUP_PASSIN:+-passin "$DEPHUS_BACKUP_PASSIN"}

sql() { docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -qAtX -U postgres -d "$1" -c "$2"; }

docker compose up --detach --wait postgres
stamp="$(date -u +%Y%m%d%H%M%S)"
new="dephus_restauracao_$stamp"
sql postgres "CREATE DATABASE $new OWNER dephus_owner"
docker compose exec -T postgres \
  pg_restore -U postgres --dbname="$new" --exit-on-error --single-transaction <"$plain"

echo "Conteúdo restaurado:"
for table in accounts_user contexts_context audit_auditevent; do
  echo "  $table: $(sql "$new" "SELECT count(*) FROM $table") registros"
done

if [[ -z "$mode" ]]; then
  sql postgres "DROP DATABASE $new"
  echo "Teste concluído. O banco em uso não foi alterado."
  exit
fi

sql postgres "REVOKE ALL ON DATABASE $new FROM PUBLIC"
sql postgres "GRANT CONNECT ON DATABASE $new TO dephus_app, dephus_backup"
docker compose stop nginx backend worker backup
sql postgres "ALTER DATABASE dephus RENAME TO dephus_anterior_$stamp"
sql postgres "ALTER DATABASE $new RENAME TO dephus"
docker compose up --detach --wait backend worker web nginx
docker compose up --detach backup
echo "Banco substituído. O anterior ficou como dephus_anterior_$stamp."
