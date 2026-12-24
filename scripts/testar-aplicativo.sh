#!/usr/bin/env bash
# Roda o aplicativo contra a instalação local, com dados fictícios. Só para instalação de teste:
# lê o segundo fator da conta e cria tarefas.
# Uso: DEPHUS_EMAIL=... DEPHUS_PASSWORD=... scripts/testar-aplicativo.sh
set -euo pipefail
cd "$(dirname "$0")/.."

export DEPHUS_URL=${DEPHUS_URL:-http://localhost:8080}
DEPHUS_TOTP=$(docker compose exec -T -e DEPHUS_EMAIL="$DEPHUS_EMAIL" backend python manage.py shell -v0 -c '
import os
from allauth.mfa.adapter import get_adapter
from allauth.mfa.models import Authenticator
found = Authenticator.objects.get(type="totp", user__email=os.environ["DEPHUS_EMAIL"])
print(get_adapter().decrypt(found.data["secret"]))
' | tail -1)
export DEPHUS_TOTP

cd app
flutter test test_servidor
