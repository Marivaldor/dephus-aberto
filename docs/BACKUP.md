# Backup e restauração

## O que guardar fora da VPS

| Item | Sem ele |
| --- | --- |
| `backup.key` e sua senha | nenhum backup pode ser aberto |
| `secrets/encryption_keys` | o banco volta, mas o segundo fator precisa ser recadastrado |
| Arquivos de `backups/` | a perda da VPS leva os backups junto |

A cópia automática para fora da VPS **ainda não existe**: falta escolher o destino. Até lá, copie a pasta `backups/` com `rsync` ou `scp` a partir do seu computador.

## Como funciona

- O serviço `backup` roda todo dia às 03:15 (`BACKUP_TIME`) e guarda 14 dias (`BACKUP_RETENTION_DAYS`).
- Se não houver backup nas últimas 25 horas, ele faz um assim que inicia.
- O arquivo é um `pg_dump` cifrado com AES-256-GCM usando o certificado público. A VPS cria backups que ela mesma não consegue abrir.
- Passadas 26 horas sem sucesso, `docker compose ps` mostra o serviço como `unhealthy`. O aviso ativo chega com o Heartbeat (entrega 1.4).
- Os arquivos enviados ficam no banco e entram em todos os backups. O espaço em `backups/` pode chegar ao total dos arquivos vezes os dias guardados.

Backup manual:

```bash
docker compose exec backup bash /usr/local/bin/backup.sh
```

## Testar um backup (todo mês)

Restaura em um banco temporário, mostra a contagem e apaga. Não toca no banco em uso.

```bash
scripts/restaurar.sh backups/dephus-AAAAMMDDTHHMMSSZ.dump.cms ~/chaves-dephus/backup.key
```

Faça isso no seu computador, com uma instalação local do Dephus, para que a chave privada não vá para a VPS.

## Restaurar em ambiente limpo

1. Clone o repositório e copie para `backups/` o arquivo `.cms` e o `.sha256`.
2. Crie a pasta `secrets/`, coloque nela a cópia de `encryption_keys` e rode `scripts/preparar.sh caminho/backup.crt`.
3. `docker compose up --detach --build --wait`
4. `scripts/restaurar.sh backups/ARQUIVO.dump.cms caminho/backup.key --substituir`
5. Entre com sua senha e o segundo fator de sempre.

O banco substituído continua no servidor como `dephus_anterior_DATA`. Para voltar atrás, pare `nginx`, `backend` e `backup` e troque os nomes com `ALTER DATABASE ... RENAME TO`. Apague-o quando tiver certeza.

## Registro de testes

| Data | Ambiente | Resultado |
| --- | --- | --- |
| 23/12/2026 | desenvolvimento, volume novo | conteúdo de contextos, auditoria e segundo fator idêntico ao original. Arquivo adulterado foi recusado |
