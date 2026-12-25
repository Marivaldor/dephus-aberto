# Implantação na VPS

Este plano vale para um servidor Linux com Docker, inclusive um que já tenha outros serviços. Os limites do Dephus somam cerca de 5,9 GB de memória. O uso medido ficou entre 1,3 e 1,6 GB, sendo cerca de 300 MB do modelo de busca. Os arquivos enviados entram em cada backup: em disco pequeno, reduza `DEPHUS_FILES_LIMIT_MB`.

Antes de instalar:

1. Conferir memória e disco livres, portas ocupadas, firewall e se há snapshot.
2. Escolher uma porta livre em `DEPHUS_PORT`.
3. Usar um usuário Linux e uma pasta próprios. Quem está no grupo `docker` equivale a root.
4. Não rodar `docker prune` em servidor com outros sistemas.
5. Rodar `reader/tests/test_model.py` no servidor. O modelo compacto foi medido só em processadores com AVX512 VNNI (`grep -o -m1 avx512_vnni /proc/cpuinfo`). Sem esse recurso, a qualidade da busca pode mudar.

O projeto Compose se chama `dephus-assistente`. O nome não deve mudar após a instalação, porque o volume do banco depende dele.

## Escolher o acesso

| Opção | Como | Quando usar |
| --- | --- | --- |
| VPN | WireGuard ou Tailscale, sem porta pública | uso só pelo dono |
| Público com TLS | Caddy, Nginx ou Traefik no host, apontando para `127.0.0.1:8080` | se um serviço externo precisar chamar o Dephus |

No segundo caso, defina `DEPHUS_PUBLIC_URL=https://...` e `TRUSTED_PROXY_COUNT=2`. O proxy precisa sobrescrever `X-Forwarded-Proto` e acrescentar o cliente em `X-Forwarded-For`. A VPN também precisa de HTTPS para que o PWA funcione em outros aparelhos.

Com `TRUSTED_PROXY_COUNT=2`, a porta local (`http://localhost:8080`) recusa a entrada e mostra o endereço certo: por ela, o Dephus não sabe quem é o cliente.

Se o proxy do host for o Nginx, ele também precisa de:

```nginx
proxy_buffering off;        # sem isto, a resposta do chat chega toda no fim
proxy_read_timeout 200s;    # a transcrição de um ditado pode demorar
client_max_body_size 11m;   # arquivos e áudios de até 10 MB
```

O `proxy_buffering off` foi ensaiado com o Nginx 1.24. O cabeçalho `X-Accel-Buffering`, que o Dephus envia, não basta: o Nginx interno o consome.

## Instalar

1. Snapshot da VPS.
2. Clonar o repositório em uma pasta própria, com o usuário próprio do Dephus, que precisa poder usar o Docker.
3. Enviar só o `backup.crt` e seguir "Rodar na sua máquina" do README.
4. Ajustar `.env` e repetir `docker compose up --detach --build --wait`.
5. Conferir: `docker compose ps`, login, tela de auditoria e um teste de restauração ([BACKUP](BACKUP.md)).

## Atualizar

```bash
docker compose exec backup bash /usr/local/bin/backup.sh
docker image tag dephus-backend dephus-backend:anterior
docker image tag dephus-web dephus-web:anterior
docker image tag dephus-reader dephus-reader:anterior
docker image tag dephus-runner dephus-runner:anterior
git pull --ff-only
docker compose up --detach --build --wait
```

## Rollback

| Situação | Ação |
| --- | --- |
| Falha sem migração nova | `git checkout <versão anterior>` e `docker compose up --detach --build --wait` |
| Falha com migração | o mesmo, seguido de `scripts/restaurar.sh ... --substituir` com o backup feito antes |
| Desistir da instalação | `docker compose down`. Os dados ficam no volume `dephus-assistente_postgres` |
| Problema no servidor | voltar o snapshot |

## Riscos

| Risco | Tratamento |
| --- | --- |
| Conflito com aplicações existentes | porta local configurável, rede e volume próprios, diagnóstico antes |
| Falta de memória | limites por serviço que somam cerca de 5,9 GB. Uso medido fora da VPS: 1,3 a 1,6 GB, mais 830 MB durante um ditado |
| Construção das imagens pesar na VPS | construir fora do horário de uso ou passar a publicar imagens pela integração contínua |
| Perda da chave de backup | duas cópias fora da VPS e teste mensal |
