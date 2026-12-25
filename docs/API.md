# API

Mesma origem das telas. A autenticação usa cookie de sessão. Métodos que alteram dados exigem o cabeçalho `X-CSRFToken` com o valor do cookie `csrftoken`.

## Endpoints do Dephus

| Método e caminho | Função | Exige |
| --- | --- | --- |
| `GET /healthz` | o processo responde | nada |
| `GET /readyz` | banco, Redis e isolamento (só na rede interna) | nada |
| `GET /api/v1/me` | dados do dono | segundo fator |
| `GET, PATCH /api/v1/avatar` | visual do Dephus, um por dono: `color` (`buriti`, `ipe`, `guara`, `arara`, `quaresmeira`, `jabuticaba`), `eyes` (`redondos`, `pontinhos`, `risonhos`) e `accessory` (`nenhum`, `broto`, `oculos`, `fones`, `chapeu`) | segundo fator |
| `GET /api/v1/contexts` | lista de contextos | segundo fator |
| `GET /api/v1/contexts/{slug}` | um contexto | segundo fator |
| `PATCH /api/v1/contexts/{slug}` | altera nome, autonomia, IA externa, autorização, sugestão de memórias e retenção | confirmação nos últimos 5 minutos |
| `GET /api/v1/audit` | eventos, do mais novo ao mais antigo, com `next` para a próxima página | segundo fator |
| `GET, POST /api/v1/contexts/{slug}/conversations` | lista ou inicia conversa com `{"content", "client_id", "attachments"}`. Só `content` é obrigatório. `client_id` (UUID) repetido devolve a conversa já criada, com 200. `attachments` recebe até 5 códigos de arquivos prontos do mesmo contexto | segundo fator |
| `GET, PATCH, DELETE /api/v1/conversations/{id}` | lê com as mensagens, renomeia ou exclui | segundo fator |
| `POST /api/v1/conversations/{id}/messages` | envia mensagem, com o mesmo corpo | segundo fator |
| `GET, PATCH /api/v1/voice` | preferências de voz e prazo de retenção | segundo fator |
| `POST /api/v1/contexts/{slug}/dictation` | áudio (`audio`, até 10 MB e dois minutos) vira texto. Não envia nada ao chat | segundo fator |
| `GET, DELETE /api/v1/voice/recordings` | gravações guardadas; `DELETE` apaga todas. Com `/{id}`, ouve ou apaga uma | segundo fator |
| `POST /api/v1/tool-calls/{id}/choose` | escolhe uma das opções de um pedido ambíguo (`option`, a partir de 0) | segundo fator |
| `GET, PUT, DELETE /api/v1/push` | situação das notificações no celular, gravação dos arquivos do Firebase (`key` e `app`, como texto) ou desligamento | segundo fator; recente para gravar |
| `POST /api/v1/push/test` | envia um aviso de teste aos aparelhos | segundo fator |
| `GET, PUT, DELETE /api/v1/push/device` | usado pelo aplicativo: identificação do projeto, registro com `{"fid", "name"}` e retirada. Vale para a sessão atual | segundo fator |
| `GET /api/v1/messages/{id}/events` | resposta em tempo real (SSE): `delta`, `reset`, `done`. Aceita `Last-Event-ID` | segundo fator |
| `POST /api/v1/messages/{id}/stop` | interrompe a resposta | segundo fator |
| `GET, POST /api/v1/contexts/{slug}/memories` | lista (com `?status=`) ou cria memória. `replaces` indica a que será substituída | segundo fator |
| `PATCH, DELETE /api/v1/memories/{id}` | edita, exclui ou recusa | segundo fator |
| `POST /api/v1/memories/{id}/confirm` | confirma uma sugestão. `{"replace": true}` substitui a que ela contradiz | segundo fator |
| `GET /api/v1/contexts/{slug}/memories/export` | arquivo Markdown com as memórias ativas | segundo fator |
| `POST /api/v1/contexts/{slug}/memories/import` | com `content`, só compara. Com `selected` (lista de `key`), grava os itens escolhidos | segundo fator |
| `GET, POST /api/v1/contexts/{slug}/documents` | lista, com espaço usado, ou recebe um arquivo (`multipart/form-data`, campo `file`). Com `reuse=true`, um arquivo igual já guardado é devolvido no lugar do erro | segundo fator |
| `GET /api/v1/contexts/{slug}/documents/search?q=` | busca. `meaning: false` indica que só as palavras foram usadas | segundo fator |
| `GET, PATCH, POST, DELETE /api/v1/documents/{id}` | lê o texto, muda `use_in_chat`, tenta ler de novo ou exclui. Cópia de integração não é excluída aqui | segundo fator |
| `GET /api/v1/documents/{id}/file` | baixa o original | segundo fator |
| `GET, POST /api/v1/contexts/{slug}/tasks` | lista ou cria tarefa. Com `client_id` (UUID), repetir o envio devolve a mesma tarefa, com 200 | segundo fator |
| `PATCH, DELETE /api/v1/tasks/{id}` | edita, conclui (`{"done": true}`) ou exclui. Com `seen` (o `updated_at` lido), responde 409 `task_changed` se a tarefa mudou depois | segundo fator |
| `GET /api/v1/events` | compromissos dos próximos 60 dias, de todos os contextos | segundo fator |
| `POST /api/v1/contexts/{slug}/events` | cria compromisso | segundo fator |
| `PATCH, DELETE /api/v1/events/{id}` | edita ou exclui. Recusa o que veio de calendário externo | segundo fator |
| `GET, POST /api/v1/briefing` | resumo de hoje e configuração; `POST` gera ou atualiza | segundo fator |
| `PATCH /api/v1/briefing/settings` | liga o automático e define horários | segundo fator |
| `GET /api/v1/automations` | automações, últimas 30 execuções e opções do editor | segundo fator |
| `POST /api/v1/contexts/{slug}/automations` | cria, sempre desligada | segundo fator |
| `POST /api/v1/contexts/{slug}/automations/simulate` | mostra o que aconteceria agora, sem gravar | segundo fator |
| `POST /api/v1/contexts/{slug}/automations/draft` | pede à IA um rascunho a partir de `{"text": "..."}`; devolve o `id` | segundo fator |
| `GET /api/v1/automations/drafts/{id}` | `status` pendente, pronto (com `definition`) ou falhou (com `error`) | segundo fator |
| `PUT, DELETE /api/v1/automations/{id}` | edita ou exclui | segundo fator |
| `POST /api/v1/automations/{id}/switch` | liga ou pausa com `{"enabled": true}` | segundo fator |
| `GET, DELETE /api/v1/automations/runs/{id}` | consulta uma execução ou desiste da nova tentativa | segundo fator |
| `GET, POST /api/v1/contexts/{slug}/plans` | planos do contexto, ou cria um com `title` e `document` | segundo fator |
| `POST /api/v1/contexts/{slug}/plans/draft` | pede um rascunho à IA a partir de `text`; responde 202 com o `id` | segundo fator |
| `GET /api/v1/plans/drafts/{id}` | situação do rascunho, guardado por 30 minutos | segundo fator |
| `GET, PUT, DELETE /api/v1/plans/{id}` | detalhe, nova versão (exige a `version` que estava na tela) ou exclusão | segundo fator |
| `GET /api/v1/plans/{id}/versions/{n}` | documento de uma versão | segundo fator |
| `POST /api/v1/plans/{id}/progress` | situação de uma atividade: `a-fazer`, `fazendo` ou `feita` | segundo fator |
| `POST /api/v1/plans/{id}/delay` | sem `apply`, mostra a proposta; com `apply`, grava só os ids indicados | segundo fator |
| `POST /api/v1/plans/{id}/tasks` | cria tarefas das atividades escolhidas | segundo fator |
| `GET, POST /api/v1/plans/{id}/blocks` | propõe horários livres, ou reserva os escolhidos | segundo fator |
| `GET, POST /api/v1/contexts/{slug}/researches` | pesquisas do contexto, ou cria uma | segundo fator |
| `GET, DELETE /api/v1/researches/{id}` | detalhe com buscas, fontes, relatório e histórico, ou exclusão | segundo fator |
| `POST /api/v1/researches/{id}/approve` | aprova os textos de `searches`, os únicos que saem | segundo fator |
| `POST /api/v1/researches/{id}/pause`, `resume`, `cancel` | pedem pausa ou cancelamento, ou retomam com novo limite; respondem 202 | segundo fator |
| `GET /api/v1/researches/{id}/markdown` | baixa o relatório | segundo fator |
| `GET /api/v1/operations` | trabalhos, com filtros `context`, `kind`, `project`, `state` e `days` | segundo fator |
| `GET /api/v1/operations/{kind}/{id}` | etapas, histórico e chamadas de um trabalho | segundo fator |
| `POST /api/v1/operations/{kind}/{id}/{comando}` | `pausar`, `retomar`, `tentar` ou `cancelar`; responde 202 | segundo fator |
| `GET /api/v1/contexts/{slug}/skills` | Skills do contexto, modelos e se as ferramentas do chat estão ligadas | segundo fator |
| `POST /api/v1/contexts/{slug}/skills` | cria uma Skill ou uma versão nova, com `document`, `script` e `tests` | segundo fator |
| `POST /api/v1/contexts/{slug}/skills/import` | o mesmo, a partir de um pacote .zip no campo `file` | segundo fator |
| `GET, DELETE /api/v1/skills/{id}` | detalhe com as versões, ou exclusão | segundo fator; confirmação recente para excluir |
| `POST /api/v1/skills/{id}/disable` | desliga | segundo fator |
| `POST /api/v1/skills/versions/{id}/activate` | liga a Skill nesta versão | confirmação nos últimos 5 minutos |
| `POST /api/v1/skills/versions/{id}/test` | repete os testes de uma versão reprovada | segundo fator |
| `GET /api/v1/skills/versions/{id}/package` | baixa o pacote .zip | segundo fator |
| `GET /api/v1/status` | avisos não lidos, aprovações pendentes e parada geral | segundo fator |
| `GET /api/v1/notifications` | últimos 100 avisos entregues | segundo fator |
| `POST /api/v1/notifications/read` | marca todos como lidos | segundo fator |
| `PATCH /api/v1/notifications/{id}` | retorno: `{"feedback": 1}`, `-1` ou `null` | segundo fator |
| `GET, PATCH /api/v1/notifications/settings` | silêncio e limite diário | segundo fator |
| `GET, POST /api/v1/heartbeat` | situações e regras; `POST` pede uma rodada agora | segundo fator |
| `PATCH /api/v1/heartbeat/collectors/{chave}` | liga, desliga ou muda o limite | segundo fator |
| `GET /api/v1/actions` | pedidos pendentes e histórico | segundo fator |
| `POST /api/v1/actions/{id}/approve` | aprova com `{"fingerprint": "..."}` do que estava na tela | segundo fator; confirmação recente se a ação for destrutiva |
| `POST /api/v1/actions/{id}/reject` | recusa | segundo fator |
| `GET, PUT /api/v1/authorizations` | autorizações permanentes por contexto | confirmação nos últimos 5 minutos para alterar |
| `GET, POST, DELETE /api/v1/stop` | consulta, ativa ou encerra a parada geral | segundo fator; confirmação recente para encerrar |
| `GET /api/v1/ai/chatgpt` | situação da conexão, sem os tokens; 404 se a opção estiver desligada | segundo fator |
| `POST, PATCH, DELETE /api/v1/ai/chatgpt` | importa o login, troca o modelo (sem `model`, atualiza a lista) ou desconecta | confirmação nos últimos 5 minutos |
| `GET /api/v1/ai` | modelos, provedores, tetos e gasto do mês | segundo fator |
| `PATCH /api/v1/ai` | modelo principal, reserva e teto mensal | confirmação nos últimos 5 minutos |
| `PUT, DELETE /api/v1/ai/providers/{slug}` | grava ou remove a chave | confirmação nos últimos 5 minutos |
| `PUT, DELETE /api/v1/ai/budgets` | teto por agente e tarefa | confirmação nos últimos 5 minutos |
| `GET /api/v1/github` | situação, repositórios e últimos envios. Nunca traz o token | segundo fator |
| `PUT /api/v1/github` | grava o token | confirmação nos últimos 5 minutos |
| `DELETE /api/v1/github` | desconecta e apaga token, cópias e fila | segundo fator |
| `POST /api/v1/github/refresh` | antecipa a leitura | segundo fator |
| `POST /api/v1/github/retry` | tenta de novo uma conexão suspensa | confirmação nos últimos 5 minutos |
| `POST /api/v1/github/repositories` | acompanha um repositório: `id` e `context` | confirmação nos últimos 5 minutos |
| `GET, DELETE /api/v1/github/repositories/{id}` | lista o que está em aberto; remove do Dephus | segundo fator |
| `PATCH /api/v1/github/repositories/{id}` | liga ou desliga a leitura do código pelo chat, com `can_read_code`, a escrita, com `can_write`, ou o envio de código, com `can_push` | confirmação nos últimos 5 minutos |
| `GET /api/v1/google-calendar` | situação, calendários e últimos envios. Nunca traz a chave | segundo fator |
| `PUT /api/v1/google-calendar` | grava a chave: `key`, com o texto do arquivo JSON | confirmação nos últimos 5 minutos |
| `DELETE /api/v1/google-calendar` | desconecta e apaga chave, cópias e fila | segundo fator |
| `POST /api/v1/google-calendar/refresh` | antecipa a leitura | segundo fator |
| `POST /api/v1/google-calendar/retry` | tenta de novo uma conexão suspensa | confirmação nos últimos 5 minutos |
| `POST /api/v1/google-calendar/calendars` | acompanha um calendário: `external_id` e `context` | confirmação nos últimos 5 minutos |
| `PATCH /api/v1/google-calendar/calendars/{id}` | liga ou desliga a escrita, com `can_write` | confirmação nos últimos 5 minutos |
| `DELETE /api/v1/google-calendar/calendars/{id}` | remove o calendário e a cópia | segundo fator |
| `GET /api/v1/notion` | situação, páginas de entrada e últimos envios. Nunca traz o token | segundo fator |
| `PUT /api/v1/notion` | grava o token: `token` | confirmação nos últimos 5 minutos |
| `DELETE /api/v1/notion` | desconecta e apaga token, cópias e fila | segundo fator |
| `POST /api/v1/notion/refresh` | antecipa a leitura | segundo fator |
| `POST /api/v1/notion/retry` | tenta de novo uma conexão suspensa | confirmação nos últimos 5 minutos |
| `POST /api/v1/notion/sources` | acompanha uma página ou base: `link` e `context` | confirmação nos últimos 5 minutos |
| `PATCH /api/v1/notion/sources/{id}` | muda `can_write` ou `use_in_chat` | confirmação nos últimos 5 minutos |
| `DELETE /api/v1/notion/sources/{id}` | remove a página de entrada e as cópias | segundo fator |
| `GET /api/v1/mcp` | servidores, ferramentas e últimos usos. Nunca traz o token | segundo fator |
| `POST /api/v1/mcp` | adiciona um servidor: `name`, `url`, `token` e `context` | confirmação nos últimos 5 minutos |
| `PATCH /api/v1/mcp/servers/{id}` | troca o `token` | confirmação nos últimos 5 minutos |
| `DELETE /api/v1/mcp/servers/{id}` | remove o servidor, o token e as ferramentas, e cancela a fila | segundo fator |
| `POST /api/v1/mcp/servers/{id}/refresh` | antecipa a leitura das ferramentas | segundo fator |
| `POST /api/v1/mcp/servers/{id}/retry` | tenta de novo um servidor suspenso | confirmação nos últimos 5 minutos |
| `PATCH /api/v1/mcp/tools/{id}` | muda o uso: `mode` e o `fingerprint` que estava na tela | confirmação nos últimos 5 minutos |
| `DELETE /api/v1/mcp/tools/{id}` | desliga a ferramenta | segundo fator |
| `GET /api/v1/contexts/{slug}/meetings` | reuniões do contexto e próximos compromissos sem preparação | segundo fator |
| `POST /api/v1/contexts/{slug}/meetings` | cria: `title`, `starts_at` e, se quiser, `event`, `participants` e `agenda` | segundo fator |
| `GET, PATCH, DELETE /api/v1/meetings/{id}` | lê, altera a pauta ou exclui com a transcrição e a ata | segundo fator |
| `GET /api/v1/meetings/{id}/preparation` | histórico do assunto e sugestões de pauta | segundo fator |
| `GET, POST, DELETE /api/v1/meetings/{id}/transcript` | lê, importa (`text` ou `file`, com `consent`) ou apaga as falas | segundo fator |
| `POST /api/v1/meetings/{id}/read` | manda a IA organizar a ata: `budget_usd` | segundo fator |
| `POST /api/v1/meetings/{id}/cancel` | pede a interrupção | segundo fator |
| `POST /api/v1/meetings/{id}/items` e `PATCH, DELETE .../items/{item}` | escreve, altera ou tira um item. O trecho de origem não muda | segundo fator |
| `POST /api/v1/meetings/{id}/approve` e `/reopen` | aprova a `version` lida, ou reabre | segundo fator |
| `POST /api/v1/meetings/{id}/tasks` e `/decisions` | cria tarefas ou guarda decisões, só dos `items` escolhidos | segundo fator |
| `POST /api/v1/meetings/{id}/file` e `/notion` | guarda em Arquivos, ou prepara uma página, que espera aprovação | segundo fator |
| `GET /api/v1/meetings/{id}/markdown` | baixa a ata | segundo fator |
| `GET /api/v1/contexts/{slug}/fixes` | correções do contexto, repositórios e issues que podem ser usados | segundo fator |
| `POST /api/v1/contexts/{slug}/fixes` | copia e analisa: `repository` e, se quiser, `issue`, ou `package` (.zip); `title`, `problem` e `budget_usd` | segundo fator |
| `GET, DELETE /api/v1/fixes/{id}` | plano, testes, diferenças e envios; ou exclui com a cópia | segundo fator |
| `POST /api/v1/fixes/{id}/analyze` | repete uma análise que parou | segundo fator |
| `POST /api/v1/fixes/{id}/authorize` | autoriza a edição da cópia: `guidance` e `budget_usd` | segundo fator |
| `POST /api/v1/fixes/{id}/cancel` | pede a interrupção | segundo fator |
| `POST /api/v1/fixes/{id}/branch` e `/pull` | prepara o envio da `version` lida, com `message` ou `title`. Espera aprovação | segundo fator |
| `GET /api/v1/fixes/{id}/patch` | baixa as alterações no formato do Git | segundo fator |
| `GET /api/v1/telegram` | situação, permissões por contexto e últimos envios. Nunca traz o token | segundo fator |
| `PUT, PATCH /api/v1/telegram` | grava o token ou, com `can_approve`, liga a aprovação pelo celular | confirmação nos últimos 5 minutos |
| `DELETE /api/v1/telegram` | desconecta e apaga token, vínculo e permissões | segundo fator |
| `POST /api/v1/telegram/code` | cria o código de vínculo, mostrado só nesta resposta | confirmação nos últimos 5 minutos |
| `POST /api/v1/telegram/retry` | tenta de novo uma conexão suspensa | confirmação nos últimos 5 minutos |
| `PATCH /api/v1/telegram/contexts/{slug}` | `notices`, `content` e `chat` do contexto | confirmação nos últimos 5 minutos |
| `GET /api/v1/empresa/{recurso}` | `estoque`, `pedidos`, `clientes`, `compras`, `fornecedores`, `documentos-fiscais` | segundo fator |

Exemplo de automação, com sexta como dia 4 (segunda é 0):

```http
POST /api/v1/contexts/pessoal/automations
{
  "name": "Fechamento da semana",
  "trigger": {"type": "horario", "time": "16:00", "weekdays": [4], "month_day": null},
  "conditions": [{"measure": "tarefas-abertas", "operator": "minimo", "value": 1}],
  "actions": [{"type": "relatorio", "report": "fechamento"}]
}
```

Exemplo de contexto:

```http
PATCH /api/v1/contexts/empresa
{"external_ai_allowed": true}
```

## Erros

O corpo traz `detail` e `code`. Erros de validação trazem o nome do campo.

| Status | `code` | O que fazer |
| --- | --- | --- |
| 401 | `not_authenticated` | entrar |
| 403 | `second_factor_required` | cadastrar ou confirmar o segundo fator |
| 403 | `reauthentication_required` | confirmar o código em `/_allauth/browser/v1/auth/2fa/reauthenticate` e repetir |
| 409 | `reply_in_progress` | aguardar ou interromper a resposta atual |
| 409 | `plan_changed` | o plano ou a agenda mudou: ler de novo antes de gravar |
| 503 | `erp_unavailable` | tentar mais tarde |

## Autenticação

Fornecida pelo django-allauth em `/_allauth/browser/v1/`. Referência: [documentação do modo headless](https://docs.allauth.org/en/latest/headless/openapi-specification/). O cadastro público está fechado.

O aplicativo usa `/_allauth/app/v1/`, sem cookies nem CSRF: o código da sessão vem em `meta.session_token` e volta no cabeçalho `X-Session-Token`, aceito por todos os endpoints. É a mesma sessão da web, com as mesmas exigências.
