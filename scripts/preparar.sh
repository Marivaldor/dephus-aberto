#!/bin/bash
# Prepara uma instalação nova: cria .env, segredos aleatórios e a pasta de backups.
# Uso: scripts/preparar.sh caminho/do/backup.crt
# Pode ser repetido: nunca substitui um segredo existente.
set -euo pipefail
cd "$(dirname "$0")/.."
cert="${1:-}"

if [[ ! -e secrets/backup_certificate ]]; then
  [[ -n "$cert" ]] || { echo "Informe o certificado criado por scripts/gerar-chave-backup.sh." >&2; exit 1; }
  if grep -q "PRIVATE KEY" "$cert"; then
    echo "Este arquivo contém a chave privada. Envie somente o backup.crt." >&2
    exit 1
  fi
  openssl x509 -in "$cert" -noout
fi

# A pasta é fechada para outros usuários do host. Os arquivos precisam ser legíveis
# pelos usuários sem privilégios dos contêineres que recebem cada segredo.
mkdir -p secrets backups
chmod 700 secrets backups

create() {
  [[ -e "secrets/$1" ]] || printf '%s' "$2" >"secrets/$1"
  chmod 644 "secrets/$1"
}
for name in postgres_password db_owner_password db_app_password db_backup_password; do
  create "$name" "$(openssl rand -hex 32)"
done
create django_secret_key "$(openssl rand -hex 48)"
create encryption_keys "$(openssl rand -base64 32 | tr '+/' '-_')"
if [[ ! -e secrets/backup_certificate ]]; then
  install -m 644 "$cert" secrets/backup_certificate
fi

if [[ ! -e .env ]]; then
  sed -e "s/^BACKUP_UID=.*/BACKUP_UID=$(id -u)/" -e "s/^BACKUP_GID=.*/BACKUP_GID=$(id -g)/" \
    .env.example >.env
fi
echo "Pronto. Guarde uma cópia de secrets/encryption_keys fora da VPS, junto da backup.key."
