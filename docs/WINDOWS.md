# Rodar no Windows

Serve para experimentar o Dephus no seu computador, sem servidor. Conferido em 23/12/2026.

> **Use um computador pessoal.** Em um computador da empresa, a instalação pode depender da área de TI, o uso profissional do Docker Desktop pode exigir assinatura paga e suas chaves e conversas ficariam em um equipamento que não é seu.

## O que é preciso

| Item | Exigência |
| --- | --- |
| Windows | 10 versão 22H2 ou 11 versão 23H2, 64 bits. A lista do Docker cita as edições Pro, Enterprise e Education. A Home aparece na mesma página só como capaz de rodar contêineres Linux, que são os que o Dephus usa |
| Memória | 8 GB no mínimo |
| Processador | virtualização ligada na BIOS |
| Permissão | administrador, para ativar o WSL |
| Celular | aplicativo autenticador, para o segundo fator |

Fontes: [Docker Desktop no Windows](https://docs.docker.com/desktop/setup/install/windows-install/) e [instalação do WSL](https://learn.microsoft.com/en-us/windows/wsl/install). O Docker Desktop é gratuito para uso pessoal e para empresas com menos de 250 pessoas e menos de US$ 10 milhões de receita anual.

## 1. Preparar o Windows

1. Abra o PowerShell como administrador, rode `wsl --install` e reinicie o computador.
2. Abra o **Ubuntu** no menu Iniciar e crie o usuário e a senha que ele pedir.
3. Instale o [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/) com a opção **Use WSL 2 instead of Hyper-V**.
4. No Docker Desktop, abra **Settings > Resources > WSL Integration**, ligue o **Ubuntu** e clique em **Apply**.

Daqui em diante, os comandos são digitados na janela do **Ubuntu**, exceto quando o texto disser PowerShell. Para conferir:

```bash
docker compose version
```

## 2. Instalar o Dephus

```bash
sudo apt update && sudo apt install -y git openssl
cd ~
git clone https://github.com/Marivaldor/dephus-aberto
cd dephus-aberto
scripts/gerar-chave-backup.sh ~/chaves-dephus
scripts/preparar.sh ~/chaves-dephus/backup.crt
docker compose up --detach --build --wait
```

- O terceiro passo pede uma senha para a chave dos backups. Guarde fora do computador a senha, a pasta `chaves-dephus` e uma cópia de `secrets/encryption_keys`: sem elas não há restauração completa.
- A primeira construção baixa imagens e demora alguns minutos.
- Mantenha a pasta dentro do Ubuntu, e não em `/mnt/c`, para não ter lentidão nem erro de permissão.

Crie a sua conta. A senha precisa de 14 caracteres ou mais:

```bash
docker compose exec backend python manage.py create_owner voce@exemplo.com
```

Abra <http://localhost:8080> no navegador do Windows, entre e ative o segundo fator com o aplicativo autenticador. Guarde os códigos de recuperação.

## 3. Gravar a chave do Gemini

1. No [Google AI Studio](https://aistudio.google.com/api-keys), crie uma chave. Na coluna **Billing Tier**, clique em **Set up billing** e coloque um saldo pequeno, a partir de US$ 5. Sem isso a chave fica no nível gratuito, em que o Google usa as conversas para melhorar os produtos dele.
2. No Dephus, abra **IA e custos**. Em **Provedores**, linha **Google Gemini**, clique em **Gravar chave**, cole e clique em **Gravar**.
3. Em **Modelo principal**, escolha **Gemini Helium**, ou **Gemini 3.5 Flash-Lite** para gastar menos. Ajuste o teto mensal e clique em **Salvar modelos e teto**.
4. Em **Contextos**, no cartão **Pessoal**, marque **IA externa** e clique em **Salvar alterações**. Todo contexto nasce bloqueado.
5. Abra **Chat** e envie uma mensagem.

A DeepSeek e os outros provedores funcionam do mesmo jeito. Preços e regras de cada um estão em [PROVIDERS](PROVIDERS.md).

A chave só deve ser colada nessa tela. Não a escreva em arquivo, no `.env` ou em conversa. O Dephus a grava cifrada e não volta a exibi-la. Ao gravar, ele pode pedir o código do autenticador.

## 4. Ligar o ChatGPT como reserva (opcional)

Leia antes as condições em [PROVIDERS](PROVIDERS.md). É preciso ter plano Plus ou Pro e o [Python](https://www.python.org/downloads/) 3.10 ou mais novo no Windows.

```bash
sed -i 's/^DEPHUS_CHATGPT_PLAN=.*/DEPHUS_CHATGPT_PLAN=true/' .env
docker compose up --detach --wait
```

1. Em **IA e custos**, seção **Plano do ChatGPT**, baixe o programa de conexão.
2. No PowerShell, entre na pasta Downloads com `cd ~\Downloads` e rode o comando exibido na tela. Se `python` não for encontrado, troque por `py`.
3. Entre na página da OpenAI que se abrir, importe o arquivo gerado e apague-o.
4. Em **Modelo reserva**, escolha **Plano do ChatGPT** e salve.

## No dia a dia

| Para | Comando, na pasta `dephus-aberto` |
| --- | --- |
| Parar sem perder dados | `docker compose stop` |
| Ligar de novo | `docker compose up --detach --wait` |
| Ver se está tudo bem | `docker compose ps` |
| Ver os erros | `docker compose logs --tail 100 backend worker` |
| Atualizar | `git pull --ff-only` e `docker compose up --detach --build --wait` |

Com o computador desligado ou suspenso, não há monitoramento, avisos nem backup diário.

Não use `docker compose down --volumes`: ele apaga o banco, com conversas, memórias e chaves.

## Se algo falhar

| Sinal | O que fazer |
| --- | --- |
| `docker: command not found` no Ubuntu | abrir o Docker Desktop e repetir o item 4 da preparação |
| Porta 8080 ocupada | mudar `DEPHUS_PORT` e `DEPHUS_PUBLIC_URL` no `.env` e ligar de novo |
| "A conta no provedor está sem saldo" | recarregar no provedor ou ligar um modelo reserva |
| "A IA externa está bloqueada" | repetir o item 4 da chave do Gemini |
