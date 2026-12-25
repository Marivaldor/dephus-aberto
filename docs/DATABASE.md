# Banco de dados

PostgreSQL 18 com a extensão `vector`, usada na busca por significado.

## Papéis

| Papel | Uso | Privilégios |
| --- | --- | --- |
| `dephus_owner` | migrações | dono das tabelas |
| `dephus_app` | aplicação | leitura e escrita, sempre sujeito ao isolamento |
| `dephus_backup` | `pg_dump` | somente leitura, enxerga todas as linhas |

Os papéis nascem em `infra/postgres/10-roles.sh`, na criação do volume. As permissões das tabelas são reaplicadas após cada migração por `apps.core.db.apply_grants`.

## Tabelas próprias

**`accounts_user`**: conta do dono, com UUID e login por e-mail.

**`accounts_avatar`**: cor, olhos e acessório do Dephus, no máximo um registro por dono. Isolada por dono.

**`contexts_context`**: `slug`, `name`, `autonomy_level` (0 a 4), `external_ai_allowed`, `requires_authorization`, `authorization_reference`, `suggest_memories`, `chat_tools`, `retention_days`. Uma restrição do banco impede liberar IA externa sem autorização quando ela é exigida. Passado `retention_days` sem uso, a exclusão da conversa é proposta ao dono.

**`audit_auditevent`**: `created_at`, `user_id`, `context_id`, `action`, `target`, `ip`, `details`. Sem chave estrangeira, para que o registro sobreviva à exclusão do usuário.

**`ai_providercredential`**, **`ai_aisettings`**, **`ai_budget`**: chave cifrada por provedor, modelos e teto mensal, tetos por agente e tarefa. Isoladas por dono.

**`ai_usagerecord`**: contexto, agente, tarefa, modelo, tokens e custo de cada chamada. `status` é `reservado`, `informado` ou `estimado`. Excluir uma conversa não apaga o gasto.

**`chat_conversation`** e **`chat_message`**: isoladas por contexto. Uma restrição do banco permite só uma resposta em andamento por conversa. `finished_at` guarda quando a resposta terminou; as anteriores à 0.10.0 ficam sem essa data.

**`memory_memoryitem`**: tipo, texto, situação (`sugerida`, `ativa`, `substituida`), fato ou dedução, confiança, importância, validade, origem, memória que contradiz e memória que a substituiu. Guarda só o identificador da conversa de origem, para sobreviver à exclusão dela.

**`memory_forgottenmemory`**: impressão digital (HMAC) de cada memória excluída ou recusada, sem o texto. Impede que a mesma frase volte como sugestão. Trocar a `django_secret_key` invalida essas impressões.

**`chat_memoryuse`**: memórias entregues ao modelo em cada resposta. Some junto com a memória ou com a resposta.

**`knowledge_document`**, **`knowledge_documentfile`** e **`knowledge_chunk`**: arquivo e sua situação, conteúdo original e trechos com índice textual e vetor de 384 posições. `origin` diz de qual integração veio uma cópia; vazio é um arquivo enviado pelo dono. `embedding_model` guarda a receita usada: se ela mudar, os vetores são refeitos. A comparação de vetores é exata, sem índice aproximado: com 20 mil trechos, a consulta levou menos de 0,1 segundo.

**`chat_fileuse`**: trechos entregues ao modelo em cada resposta. Some junto com o arquivo ou com a resposta.

**`voice_preferences`**: escolhas de voz do dono. **`voice_recording`**: áudio cifrado e texto de um ditado, por contexto, só quando o dono pede para guardar.

**`push_connection`** e **`push_device`**: projeto do Firebase, com a chave cifrada, e os aparelhos registrados, cada um ligado a uma sessão. São do dono, sem contexto. **`push_sent`**: avisos que já tocaram o celular, por contexto, apagados depois de 30 dias.

**`chat_attachment`**: arquivos que o dono anexou a uma pergunta, sem repetição. Some junto com o arquivo ou com a pergunta. `chat_message.client_id` é o código que o aparelho dá à pergunta, único por dono, para ela não se repetir.

**`chat_toolcall`**: cada ferramenta pedida pelo modelo em uma resposta, com argumentos, resultado, duração e a proposta gerada. Some junto com a resposta. Da busca em arquivos, guarda só a quantidade de trechos.

**`skills_skill`** e **`skills_skillversion`**: nome, versão ativa e situação; e cada versão, com o `SKILL.md`, o script, os testes e o resultado deles. O conteúdo de uma versão não é alterado pela aplicação. Isoladas por contexto.

**`planning_plan`** e **`planning_planversion`**: título, versão atual, situação das atividades e ligações com tarefas e compromissos; e cada versão do documento, com o motivo da mudança. Uma versão não é alterada pela aplicação. Isoladas por contexto.

**`research_research`**, **`research_source`** e **`research_event`**: a pesquisa, com buscas, trechos aceitos, relatório, orçamento e prazo; as páginas encontradas, com o texto recebido; e o histórico em frases curtas. Excluir a pesquisa apaga as três. Isoladas por contexto.

**`ai_chatgptconnection`**: conexão com o plano do ChatGPT, por dono. Tokens cifrados, registro e identificador deste servidor.

**`todo_task`**: tarefas por contexto, com responsável, prazo e conclusão. `client_id` é único por dono e impede que um envio repetido do aplicativo crie outra tarefa.

**`agenda_event`**: compromissos por contexto, com início, fim, local e confirmação. Instantes em UTC. Os copiados de fora têm calendário, código de origem e endereço, sem descrição nem convidados. **`agenda_calendar`**: calendário externo e seu contexto, permissão de escrita e situação da leitura; o banco impede o mesmo em dois contextos, e apagar o calendário apaga os compromissos dele.

**`briefing_briefing`**: um registro por dono e dia, com horários livres, situação das fontes e a marca de envio automático. Não guarda texto de nenhum contexto. **`briefing_briefingitem`**: itens do resumo, isolados por contexto. Só o resumo de hoje é mantido: ao gerar o do dia seguinte, o anterior é apagado. **`briefing_briefingsettings`**: horários, por dono.

**`heartbeat_signal`** e **`heartbeat_decision`**: situação em aberto e cada decisão tomada sobre ela, com pontuação e motivo. Só há um sinal aberto por contexto, coletor e assunto. **`heartbeat_collectorrule`** e **`heartbeat_heartbeatrun`** guardam limites e as rodadas dos últimos 7 dias, por dono.

**`automations_automation`**: gatilho, condições e ações em JSON, conferidos pelo código, situação (ligada ou não) e próximo horário. **`automations_run`**: cada execução, com o que a causou, resultado, relatório, tentativas e uma chave única por automação. Fica por 90 dias. Os textos livres enviados à IA para rascunho não vão para o banco: ficam no Redis por até 15 minutos.

**`notifications_notification`**: avisos, com motivo de retenção, entrega, grupo, leitura e retorno do dono. **`notifications_notificationsettings`**: silêncio e limite diário.

**`github_connection`**: uma por dono, com token cifrado, conta e lista de repositórios. **`github_repository`**: repositório escolhido e seu contexto, permissões de leitura do código, de escrita e de envio de código, e situação da leitura; o banco impede o mesmo em dois contextos. **`github_item`** e **`github_check`**: cópia das issues, pull requests e testes, só com títulos. **`github_submission`**: cada envio aprovado e sua situação. O texto é apagado quando o envio termina, e o registro fica por 30 dias.

**`gcalendar_connection`**: uma por dono, com a chave da conta de serviço cifrada. **`gcalendar_submission`**: cada compromisso aprovado para o Google e sua situação. Fica por 30 dias.

**`notion_connection`**: uma por dono, com o token cifrado. **`notion_source`**: página de entrada, seu contexto, uso no chat e permissão de escrita. **`notion_page`**: cada página ou base da árvore, a próxima leitura e a cópia em `knowledge_document`; o banco impede a mesma em dois contextos. **`notion_submission`**: cada página aprovada e sua situação. O texto é apagado ao terminar, e o registro fica por 30 dias.

**`mcp_server`**: endereço, token cifrado, contexto e versão combinada. **`mcp_servertool`**: cada ferramenta anunciada, o modo de uso e a impressão digital do que o dono leu. **`mcp_call`**: cada uso aprovado e sua situação. Os dados enviados são apagados ao terminar; o resultado e o registro ficam por 30 dias.

**`meetings_meeting`**: assunto, horário, pauta, situação, versão da ata e andamento da leitura. **`meetings_transcript`**: as falas importadas e quando a autorização foi declarada, em tabela separada para as listas não a carregarem. **`meetings_item`**: cada item da ata, com o trecho de origem, e a tarefa ou a memória criada a partir dele. Excluir a reunião apaga os três e a cópia em Arquivos.

**`coding_fix`**: o problema, o plano, os testes antes e depois, o resultado e o limite de gasto. **`coding_workspace`**: a cópia do projeto e as alterações propostas, em tabela separada para as listas não a carregarem. Excluir a correção apaga os dois.

**`telegram_connection`**: uma por dono, com token cifrado, conta vinculada, código em hash, posição de leitura e falhas. **`telegram_permission`**: o que cada contexto envia. **`telegram_delivery`**: cada envio e sua situação, sem o texto. Fica por 30 dias. O banco impede dois envios do mesmo aviso ou da mesma resposta.

**`policy_actionrequest`**: ação com argumentos fixos, impressão digital, situação e validade. O banco permite um só pedido aberto por impressão digital. Em ações destrutivas, o texto mostrado ao dono é apagado ao final. **`policy_toolauthorization`**: autorizações permanentes por contexto. **`policy_policystate`**: parada geral.

As tabelas `mfa_authenticator`, `usersessions_usersession`, `account_*` e `django_session` pertencem ao Django e ao allauth. Elas não têm isolamento por linha. A semente do TOTP é gravada cifrada.

## Isolamento por linha

Duas variáveis valem só dentro da transação: `dephus.user_id` e `dephus.context_id`.

- Sem usuário definido, nenhuma linha aparece.
- Com usuário, aparecem as linhas dele.
- Com contexto definido, aparecem só as linhas daquele contexto. É assim que chat e agentes vão operar.

`FORCE ROW LEVEL SECURITY` aplica a regra também ao dono das tabelas. `/readyz` e `manage.py check_isolation` falham se uma tabela obrigatória ficar sem política ou se a aplicação usar um papel que ignora as regras.

## Auditoria

O papel da aplicação não tem permissão de `UPDATE`, `DELETE` nem `TRUNCATE`, e um gatilho recusa essas operações para todos. Limite: o superusuário `postgres` pode remover o gatilho. A trilha protege contra a aplicação e contra erros, não contra quem controla o servidor.
