#!/bin/bash
# Gera um backup cifrado do banco. Sem argumento, faz um backup e termina.
# Com --agendar, repete todos os dias no horário BACKUP_TIME (fuso em TZ).
# O contêiner só tem o certificado público: ele cria backups, mas não consegue lê-los.
set -euo pipefail
umask 077

DIR=/backups
CERT=/run/secrets/backup_certificate

backup() {
  local name partial
  name="dephus-$(date -u +%Y%m%dT%H%M%SZ).dump.cms"
  partial="$DIR/.$name.parcial"
  PGPASSWORD="$(cat /run/secrets/db_backup_password)" \
    pg_dump --host=postgres --username=dephus_backup --format=custom dephus |
    openssl cms -encrypt -binary -stream -aes-256-gcm -outform DER -out "$partial" "$CERT"
  mv "$partial" "$DIR/$name"
  (cd "$DIR" && sha256sum "$name" >"$name.sha256")
  find "$DIR" -maxdepth 1 -name 'dephus-*.dump.cms*' -mtime "+${BACKUP_RETENTION_DAYS:-14}" -delete
  touch "$DIR/.ultimo-sucesso"
  echo "Backup concluído: $name ($(stat -c %s "$DIR/$name") bytes)"
}

if [[ "${1:-}" != "--agendar" ]]; then
  backup
  exit
fi

trap 'exit 0' TERM
# Instalação nova ou máquina que ficou desligada: não espera até o próximo horário.
if [[ -z "$(find "$DIR/.ultimo-sucesso" -mmin -1500 2>/dev/null)" ]]; then
  bash "$0" || echo "FALHA no backup inicial" >&2
fi
while true; do
  now=$(date +%s)
  next=$(date -d "today ${BACKUP_TIME:-03:15}" +%s)
  ((next > now)) || next=$(date -d "tomorrow ${BACKUP_TIME:-03:15}" +%s)
  sleep $((next - now)) &
  wait $!
  # Em subprocesso, para que uma falha não encerre o agendamento. A verificação de saúde a acusa.
  bash "$0" || echo "FALHA no backup de $(date)" >&2
done
