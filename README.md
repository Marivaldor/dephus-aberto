# Dephus

Assistente pessoal de IA próprio, proativo e modular, hospedado na VPS do dono.

**Situação:** entregas 1.1 (fundação), 1.2 (chat), 1.3 (memória), 1.4 (monitoramento e aprovações), 1.5 (reserva do chat), 1.6 (resumo do dia), 2.1 (arquivos), 2.2 (automações), 2.3 (ferramentas no chat e Skills), 2.4 (planejamento, pesquisas e central de operação), 3.1 (Telegram), 3.2 (GitHub), 3.3 (Google Agenda), 3.4 (Notion), 3.5 (servidores MCP), 3.6 (Modo Reunião), 3.7 (Modo Desenvolvedor), 4.1 (base do aplicativo) e 4.2 (chat e anexos no aplicativo) prontas em desenvolvimento, ainda não instaladas na VPS. A 4.3 (notificações no celular) espera compilar o instalador. A 4.4 (voz) está pronta no painel e falta no aplicativo. Nenhuma chamada a um provedor real foi feita até aqui: chat e memória foram testados com um provedor simulado, e o chat também com um servidor local que fala o mesmo protocolo. As ferramentas do chat nascem desligadas em cada contexto, e nenhuma age sem aprovação.

| Funciona hoje | Como foi verificado |
| --- | --- |
| Login com segundo fator obrigatório e códigos de recuperação | testes do backend e do navegador |
| Lista de sessões e encerramento à distância | testes do backend e do navegador |
| Avatar com expressões e tela Aparência, com o mesmo visual na web e no aplicativo | testes do backend, do aplicativo e do navegador. Falta ver em um celular real |
| Cinco contextos isolados no próprio banco | testes com o papel real da aplicação |
| Bloqueio de IA externa por contexto (o contexto Profissional exige autorização formal) | testes do backend e do navegador |
| Chat em tempo real, com interrupção e retomada após queda | testes do backend e do navegador, com reinício da API no meio da resposta |
| Troca automática para o modelo reserva | testes do backend e do navegador |
| Teto de gasto mensal, por agente e por tarefa | testes do backend |
| Memória por contexto: sugestão, confirmação, substituição, uso com origem visível | testes do backend e do navegador |
| Exportar e importar memórias em Markdown, com comparação | testes do backend e do navegador |
| Reserva quando o saldo ou o teto acaba, inclusive pelo plano do ChatGPT | testes do backend com servidor local; sem conta real |
| Agenda própria e resumo do dia, com conflitos, intervalos livres, pendências e fontes indisponíveis | testes do backend e do navegador, e reinício do `worker`. Sem calendário externo |
| Arquivos por contexto: leitura isolada, busca por palavras e por significado, citação no chat | testes do backend, do leitor com o modelo real e do navegador; queda forçada do `worker` e do `reader` |
| Automações por horário, situação ou compromisso, que nascem desligadas | testes do backend e do navegador, e queda forçada do `worker`. O rascunho por texto livre só foi testado com o provedor simulado |
| Ferramentas no chat: consultar tarefas, agenda e arquivos, usar Skills e propor tarefas ou compromissos | testes do backend com um modelo simulado que obedece a ordens escritas nos dados, e do navegador. Sem provedor real |
| Skills com versão, testes, ativação e retorno, rodando em WebAssembly | testes de fuga com o interpretador real, dentro e fora do contêiner; testes do backend e do navegador; queda forçada do `runner` e do `worker` |
| Planos com versões, adiamento por proposta, tarefas e horários na agenda | testes do backend e do navegador. O rascunho pela IA só foi testado com o provedor simulado |
| Pesquisas com buscas aprovadas, orçamento, prazo e relatório com fontes | testes do backend e do navegador com busca e IA simuladas, e com um servidor local que imita a Tavily; queda forçada do `worker`, fim do orçamento e parada geral no meio. Sem busca real |
| Central de operação, com filtros, pausa, retomada, cancelamento e nova tentativa | testes do backend e do navegador, com duas janelas abertas |
| Telegram: avisos, resumo, decisões, conversa e parada geral | testes do backend e do navegador com um Telegram fictício, e com um servidor local que imita a Bot API; queda forçada do serviço. Sem bot real |
| GitHub: issues, revisões e testes por contexto, avisos, resumo, análise do código no chat e propostas de issue ou comentário | testes do backend e do navegador com um GitHub fictício, e com um servidor local que imita a API; queda forçada do `worker` e do banco durante envios. Com conta real, só a conexão e a análise do código no chat |
| Google Agenda: calendários por contexto na agenda, no resumo e nos avisos, e propostas de compromisso | testes do backend e do navegador com um Google fictício, e com um servidor local que imita a API; queda forçada do `worker` e do banco durante envios. Sem conta real |
| Notion: páginas e bases por contexto na busca e no chat, e propostas de página | testes do backend e do navegador com um Notion fictício, e com um servidor local que imita a API; queda forçada do `worker` e do banco durante envios. Sem conta real |
| Servidores MCP: ferramentas de outros sistemas no chat, liberadas uma a uma | testes do backend e do navegador com servidores fictícios, com um servidor local que se comporta mal e com o servidor do pacote oficial do MCP, nas duas gerações do protocolo. Sem serviço real |
| Reuniões: pauta com o histórico do assunto e ata com trechos de origem, a partir de uma transcrição | testes do backend e do navegador com transcrições fictícias e IA simulada. Sem modelo real |
| Código: plano, correção em uma cópia, testes antes e depois, e envio de ramo e pull request com aprovação | testes do backend e do navegador com projeto, GitHub e IA fictícios; queda forçada do `worker`, do banco e do `runner`. Sem modelo nem conta real |
| Tarefas por contexto, com aviso de atraso e de falta de atualização | testes do backend e do navegador |
| Monitoramento de disco, memória, gasto de IA, tarefas e retenção de conversas | testes do backend e medição real na instalação completa |
| Avisos com silêncio, agrupamento, limite diário e seu retorno | testes do backend e do navegador |
| Ações só com aprovação, executadas uma vez | testes do backend e do navegador, e queda forçada do `worker` |
| Parada geral | testes do backend e do navegador |
| Consulta ao ERP da empresa com dados fictícios | teste de contrato e navegador |
| Auditoria que aceita só inserção | testes do banco |
| Backup diário cifrado e restauração | restauração em volume novo |

## Rodar na sua máquina

Requisitos: Docker com Compose, Bash e OpenSSL 3.

```bash
scripts/gerar-chave-backup.sh ~/chaves-dephus      # pede uma senha para a chave privada
scripts/preparar.sh ~/chaves-dephus/backup.crt     # cria .env e secrets/
docker compose up --detach --build --wait
docker compose exec backend python manage.py create_owner voce@exemplo.com
```

Depois, abra <http://localhost:8080> e configure o segundo fator. Para experimentar o chat sem chave nem custo, use `DEPHUS_SIMULATED_AI=true` no `.env`. Para usar um provedor real, grave a chave em **IA e custos** e libere a IA externa no contexto desejado.

## Desenvolver e testar

```bash
scripts/banco-de-teste.sh && source .env.teste
cd backend && uv sync && uv run pytest
uv run ruff check . && uv run lint-imports

cd ../voice && uv sync && uv run python download_model.py /tmp/voz && MODEL_DIR=/tmp/voz uv run pytest   # 486 MB, uma vez
cd ../reader && uv sync && uv run python download_model.py /tmp/modelo   # 123 MB, uma vez
MODEL_DIR=/tmp/modelo uv run pytest && uv run ruff check .

cd ../runner && uv sync && uv run python download_python.py /tmp/python   # 26 MB, uma vez
PYTHON_WASM=/tmp/python/python.wasm uv run pytest && uv run ruff check .

cd ../web && pnpm install && pnpm typecheck && pnpm lint

cd ../app && flutter pub get && flutter analyze && flutter test   # Flutter 3.50.4
```

O teste de navegador (`pnpm e2e`) percorre uma instalação de pé e recém-criada. Veja as variáveis em `.github/workflows/ci.yml`. Depois dele, `scripts/testar-aplicativo.sh` roda o aplicativo contra a mesma instalação.

## Licença

[AGPL-3.0](LICENSE). Quem oferecer uma versão modificada pela rede precisa disponibilizar o código dela aos usuários.

## Documentação

| Arquivo | Conteúdo |
| --- | --- |
| [ARCHITECTURE](docs/ARCHITECTURE.md) | módulos, serviços e caminho de uma requisição |
| [DATABASE](docs/DATABASE.md) | tabelas, papéis e isolamento por linha |
| [API](docs/API.md) | endpoints e erros |
| [PROVIDERS](docs/PROVIDERS.md) | provedores de IA validados, preços e o que as assinaturas permitem |
| [SECURITY](docs/SECURITY.md) | controles, limites conhecidos e recuperação de acesso |
| [DEPLOY](docs/DEPLOY.md) | plano para a VPS, riscos e rollback |
| [TELEGRAM](docs/TELEGRAM.md) | conectar o bot, permissões, comandos e falhas |
| [GITHUB](docs/GITHUB.md) | conectar com token restrito, o que é lido, escrita e falhas |
| [GOOGLE-AGENDA](docs/GOOGLE-AGENDA.md) | conectar com conta de serviço, o que é lido, escrita e falhas |
| [NOTION](docs/NOTION.md) | conectar com conexão interna, o que é lido, escrita e falhas |
| [MCP](docs/MCP.md) | conectar servidores, liberar ferramentas, limites e falhas |
| [REUNIOES](docs/REUNIOES.md) | preparar reuniões, importar transcrições e revisar atas |
| [CODIGO](docs/CODIGO.md) | corrigir código em uma cópia, ler o resultado e enviar |
| [APLICATIVO](docs/APLICATIVO.md) | instalar no celular, uso sem rede, segurança e plataformas testadas |
| [WINDOWS](docs/WINDOWS.md) | passo a passo para rodar no Windows com Docker |
| [SKILLS](docs/SKILLS.md) | como escrever, testar e importar uma Skill |
| [BACKUP](docs/BACKUP.md) | backup, restauração e guarda das chaves |
| [DECISIONS](docs/DECISIONS.md) | decisões e motivos |
| [ROADMAP](docs/ROADMAP.md) e [TASKS](docs/TASKS.md) | fases e próximos passos |
| [CHANGELOG](CHANGELOG.md) e [CLAUDE](CLAUDE.md) | histórico e regras para agentes de código |
