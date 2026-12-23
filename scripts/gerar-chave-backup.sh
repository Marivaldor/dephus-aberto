#!/bin/bash
# Execute no SEU computador, não na VPS. Cria o par usado para cifrar os backups:
#   backup.key  privada, protegida por senha. Guarde fora da VPS; sem ela não há restauração.
#   backup.crt  pública. É o único arquivo que vai para a VPS.
set -euo pipefail
umask 077
dir="${1:-.}"
mkdir -p "$dir"
[[ ! -e "$dir/backup.key" ]] || { echo "Já existe $dir/backup.key. Nada foi alterado." >&2; exit 1; }
openssl req -x509 -newkey rsa:4096 -sha256 -days 3650 -subj "/CN=Dephus backup" \
  -keyout "$dir/backup.key" -out "$dir/backup.crt"
echo "Criados $dir/backup.key (privada) e $dir/backup.crt (pública)."
