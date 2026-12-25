# Tarefas

## Próximas
- [x] Gemini como modelo principal, a pedido do dono, com a reserva e o teto de antes
- [ ] Primeiro teste com provedor real, com teto baixo
- [x] Retenção por contexto: o Dephus propõe a exclusão e espera aprovação
- [x] Entrega 1.3: memória com registro, revisão, edição, exclusão, exportação e importação
- [ ] Avaliar a qualidade das sugestões de memória com um modelo real
- [x] Entrega 1.4: monitoramento, avisos, aprovações e parada geral
- [x] Entrega 1.6: resumo do dia (F01 básico), com agenda própria
- [x] Entrega 2.1: arquivos no contexto e busca por significado (RAG), com fontes à vista
- [x] Entrega 2.2: automações editáveis, com modelos que nascem desligados
- [x] Entrega 2.3: ferramentas no chat e Skills, com executor isolado
- [x] Entrega 2.4: F09 Planejamento, F03 Mission Control e F02 Deep Research
- [x] Entrega 3.1: Telegram, com servidor simulado
- [x] Entrega 3.2: GitHub, com servidor simulado
- [x] Entrega 3.3: Google Agenda, com servidor simulado
- [x] Entrega 3.4: Notion, com servidor simulado
- [x] Entrega 3.5: servidores MCP, com servidores simulados
- [x] Entrega 3.6: Modo Reunião, com transcrições fictícias e IA simulada
- [x] Entrega 3.7: Modo Desenvolvedor, com projeto, GitHub e IA fictícios
- [ ] Demais entregas da Fase 3: Outlook, Microsoft Calendar e Teams esperam autorização formal

Fase 4, aplicativo:

- [x] Entrega 4.1: entrada, resumo, avisos, tarefas, aprovações, parada geral e uso sem rede
- [x] Entrega 4.2: chat, anexos e rascunhos sem rede
- [ ] Entrega 4.3: notificações no celular, sem conteúdo na tela bloqueada
- [ ] Entrega 4.4: Modo Voz (F07). Pronto no painel; falta o microfone no aplicativo

## Funcionalidades

| Código | Nome | Fase | Situação |
| --- | --- | --- | --- |
| F01 | Daily Briefing | 1 e 3 | pronto em desenvolvimento com Google Agenda e GitHub simulados; falta ligar as contas reais |
| F02 | Deep Research | 2 | pronto em desenvolvimento, com busca e IA simuladas; falta o teste real |
| F03 | Mission Control | 2 e 5 | pronto em desenvolvimento para os trabalhos de hoje; multiagentes na Fase 5 |
| F04 | Auto Skills | 6 | não iniciado |
| F05 | Modo Reunião | 3 | pronto em desenvolvimento, com IA simulada; falta um modelo real. Áudio entra com a F07 |
| F06 | Modo Desenvolvedor | 3 | pronto em desenvolvimento, com projeto e IA fictícios; faltam um modelo e um token reais |
| F07 | Modo Voz | 4 | pronto no painel, com transcrição real no servidor; faltam o aplicativo e a voz do dono |
| F08 | Mapa de Conhecimento | 5 | não iniciado |
| F09 | Modo Planejamento | 2 | pronto em desenvolvimento; rascunho pela IA só com o simulador |

Aceite do F01 básico, coberto por `backend/tests/test_briefing.py` e pelo teste de navegador:

- [x] Duas reuniões sobrepostas aparecem como conflito
- [x] Tarefa sem responsável continua visível como pendência
- [x] Fonte indisponível aparece como lacuna
- [x] Nenhum compromisso é criado
- [x] Repetir a execução atualiza o mesmo resumo do dia

Aceite da 2.4, coberto por `test_planning.py`, `test_research.py`, `test_operations.py` e pelo teste de navegador:

- [x] F09: adiar uma etapa mostra as atividades afetadas e a nova previsão como proposta
- [x] F09: responsáveis e prazos desconhecidos continuam em aberto
- [x] F09: só as mudanças selecionadas são aplicadas
- [x] F02: duas fontes divergentes são citadas, com o que permanece incerto (IA e páginas simuladas)
- [x] F02: ao fim do orçamento, o relatório parcial é salvo com as lacunas e nenhuma chamada nova é feita
- [x] F03: estado e histórico iguais em duas janelas, depois de interromper
- [x] F03: cancelamento pedido, confirmado e efeitos já feitos aparecem separados

Aceite da 3.1, coberto por `test_telegram.py` e pelo teste de navegador:

- [x] Só a conta vinculada é atendida; grupos e desconhecidos não recebem resposta
- [x] Mensagem ou toque repetido tem efeito uma vez
- [x] Recusa, expiração ou pedido alterado não dispara a ação
- [x] Envio de resultado incerto não se repete
- [x] Desconectar apaga token e vínculo e cancela a fila
- [ ] Repetir com um bot e um celular reais

Aceite da 3.2, coberto por `test_github.py` e pelo teste de navegador:

- [x] Cada repositório aparece só no contexto escolhido; contexto sem autorização formal não recebe nenhum
- [x] Nada é escrito sem aprovação, nem com autorização permanente
- [x] Queda ou confirmação perdida não gera issue ou comentário em dobro
- [x] Token vencido suspende a leitura, avisa e mantém a fila
- [x] Desconectar apaga token, cópias, avisos e itens do resumo
- [ ] Repetir com uma conta e um repositório de teste reais

Aceite da 3.3, coberto por `test_gcalendar.py` e pelo teste de navegador:

- [x] Cada calendário aparece só no contexto escolhido; contexto sem autorização formal não recebe nenhum
- [x] Remarcação e cancelamento no Google chegam à agenda, também em uma série
- [x] Nada é criado sem aprovação, nem com autorização permanente
- [x] Queda ou confirmação perdida não gera compromisso em dobro
- [x] Chave recusada suspende a leitura, avisa e mantém a fila
- [x] Desconectar apaga chave, cópias, avisos e itens do resumo
- [ ] Repetir com uma conta de serviço e um calendário de teste reais, inclusive a remarcação de uma série inteira

Aceite da 3.4, coberto por `test_notion.py` e pelo teste de navegador:

- [x] Cada página de entrada, com o que está dentro, aparece só no contexto escolhido
- [x] Texto que imita a marca de subpágina não traz conteúdo de fora
- [x] Página mudada, movida, apagada ou sem acesso é corrigida na busca, nos trechos e nas citações
- [x] Nada é criado sem aprovação, nem com autorização permanente
- [x] Queda ou confirmação perdida não gera página em dobro
- [x] Desconectar apaga token, cópias, trechos e fila, e mantém os arquivos enviados pelo dono
- [ ] Repetir com uma conexão interna e uma página de teste reais, inclusive os formatos de texto mais usados

Aceite da 3.5, coberto por `test_mcp.py`, `test_mcp_oficial.py` e pelo teste de navegador:

- [x] Nenhuma ferramenta funciona antes de ser lida e ligada
- [x] Definição trocada pausa a ferramenta e não aproveita aprovação antiga
- [x] Ferramenta que altera algo sempre pergunta, mesmo que um resultado mande usá-la
- [x] Confirmação perdida ou queda não gera uso em dobro
- [x] Endereço que leva à rede interna é recusado
- [x] Remover o servidor apaga token e ferramentas e cancela a fila
- [x] O cliente conversa com o servidor do pacote oficial, na versão atual e na anterior
- [ ] Repetir com um serviço MCP real, com token de acesso mínimo

Aceite da 3.6, coberto por `test_meetings.py` e pelo teste de navegador:

- [x] "Precisamos validar a biometria" vira pendência sem responsável e sem prazo
- [x] Cada item da ata aponta a fala correspondente
- [x] Decisão e proposta discutida aparecem separadas
- [x] Nenhuma mensagem, tarefa ou página sai sem um pedido depois da aprovação
- [x] Ordem dita na transcrição não passa da revisão
- [x] Fim do orçamento ou queda deixa uma ata parcial declarada, que continua de onde parou
- [x] Sem declaração de autorização, a transcrição não entra
- [ ] Repetir com um modelo real e uma transcrição real, autorizada

Aceite da 3.7, coberto por `test_coding.py`, `runner/tests/test_sandbox.py` e pelo teste de navegador:

- [x] F06: em um repositório de teste, a falha é reproduzida, corrigida e mostrada com as diferenças e os testes antes e depois
- [x] F06: teste que não pode rodar aparece com o motivo
- [x] F06: nenhum envio remoto sem autorização; ramo e pull request pedem aprovações separadas
- [x] O arquivo de alterações aplica e desfaz com o Git
- [x] Ordem escrita em uma issue não altera CI, ganchos nem segredos
- [x] Confirmação perdida não gera ramo nem pull request em dobro
- [x] Queda do `worker`, do banco ou do `runner` não perde o trabalho
- [ ] Repetir com um modelo e um token reais

Aceite da 4.1, coberto por `test_app.py` e, em `app/`, por `test`, `test_servidor` e `integration_test`:

- [x] A senha sozinha não abre nada, e a sessão do aplicativo é encerrada pela web
- [x] Tarefa criada sem rede sobrevive ao fechamento e chega uma única vez, mesmo com a confirmação perdida
- [x] Mudança feita em outro lugar não é apagada por um envio atrasado
- [x] Sem rede, nada é aprovado; ação sem volta pede o código
- [x] Sessão encerrada ou saída apaga os dados do aparelho
- [x] O armazenamento cifrado guarda e apaga em um emulador com Android 15
- [x] Entrar em um Android real (25/12/2026)
- [ ] Com domínio próprio e VPN: entrar pelo aplicativo, recusar sem VPN e simular a renovação do certificado
- [ ] Em um Android real: tarefa em modo avião e sessão encerrada pela web
- [ ] Usar em um iPhone real

Aceite da 4.2, coberto por `test_chat_attachments.py`, pelo teste de navegador e, em `app/`, por `test`, `test_servidor` e `integration_test`:

- [x] Pergunta com confirmação perdida é enviada de novo sem se repetir
- [x] Rascunho sobrevive ao fechamento e só sai quando o dono envia
- [x] Resposta em tempo real continua do ponto em que a conexão caiu
- [x] Anexo de outro contexto, desmarcado ou não lido é recusado
- [x] Contexto sem autorização não deixa conversa nem rascunho gravados no aparelho
- [x] O chat responde em um Android real (25/12/2026)
- [ ] Em um celular real: resposta aos poucos, queda, anexos e rascunhos

Aceite da 4.3, coberto por `test_push.py`, pelo teste de navegador e, em `app/`, por `test`:

- [x] A notificação leva só a quantidade, sem assunto e sem contexto
- [x] Aviso lido, antigo ou de contexto sem autorização não toca o celular
- [x] Sessão encerrada deixa de receber
- [x] Pausa pedida pelo Google é respeitada, e chave recusada suspende os envios
- [x] Confirmar a escolha do Firebase com o dono
- [x] Compilar o instalador e passar no emulador (25/12/2026, na cópia aberta)
- [ ] Receber um aviso em um Android real, com um projeto real do Firebase

Aceite da F07, coberto por `voice/tests`, `test_voice.py`, `test_reschedule.py` e pelo teste de navegador, que usa o modelo real:

- [x] Comando ambíguo sobre remarcar uma reunião apresenta as opções de horário e aguarda
- [x] Com o microfone negado, o chat por texto continua
- [x] O texto ditado volta para revisão e nunca é enviado sozinho
- [x] A leitura pode ser interrompida
- [x] Áudio não é guardado por padrão, e o prazo é respeitado
- [ ] Ditado e leitura no aplicativo (depende de compilar o instalador)
- [ ] Repetir com a voz do dono, em celular, Safari e Firefox
- [ ] Repetir com um modelo de IA real no chat

Análise de projetos no chat, a pedido do dono, coberta por `test_github.py` e pelo teste de navegador:

- [x] O chat lista os arquivos, lê o README e abre os arquivos de um repositório liberado
- [x] Sem a permissão, em outro contexto ou com cara de segredo, nada é aberto
- [x] Com algo desligado, o chat diz o que ligar
- [x] Repetir com a conta do GitHub e o modelo de IA do dono (25/12/2026, Gemini 3.5 Flash-Lite, um projeto em Django: a resposta citou os arquivos de cada risco)
- [ ] Conferir as conclusões com o código. O terceiro risco apontado parece consequência do primeiro, sinal de análise rasa
- [x] Comparar com o Gemini Helium (25/12/2026): citou o trecho do código e propôs a correção, e o dono o deixou como principal
- [x] 0.21.2: valor de senha ou chave escrita no código não vai mais à IA, no chat e na tela Código
- [x] 0.22.1: OpenCode Go no lugar do OpenCode Zen
- [ ] Testar o OpenCode Go com a assinatura real, no chat e com ferramentas
- [ ] Enviar uma correção real pela tela Código, com o token em Contents e Pull requests de leitura e escrita


Visual novo, com avatar (0.22.0), a pedido do dono, coberto por `test_avatar.py`, `screens_test.dart` e pelo teste de navegador:

- [x] Personagem com expressões, na web e no aplicativo
- [x] Tela Aparência, com a mesma escolha nos dois
- [x] Início com a conversa, menu em grupos, tema claro e escuro e uso no celular
- [ ] Conferir o ícone, a barra de status e as fontes em um Android real, com o instalador 0.22.0
- [ ] Dono avaliar o visual e dizer o que ajustar

## Melhorias
- [ ] Fazer uma pesquisa real, com orçamento baixo, e avaliar a qualidade das fontes e da síntese
- [ ] Ligar tarefas, automações e conversas a um plano, para filtrar tudo por projeto na Operação
- [ ] Salvar o relatório de uma pesquisa em Arquivos
- [ ] Considerar feriados e horário de trabalho configurável no planejamento
- [ ] Avaliar as ferramentas do chat e as Skills com um modelo real
- [ ] Experimentar uma Skill com dados próprios antes de ativar
- [ ] Usar Skills em automações
- [ ] Automações com dados do ERP e dos chamados, quando os conectores existirem (Fase 3)
- [ ] Avaliar os rascunhos de automação com um modelo real
- [ ] Enviar o relatório completo de uma automação pelo Telegram ou e-mail. Hoje vai só o aviso
- [ ] Pesquisas: retomar sozinha quando o banco reinicia no meio, como as reuniões já fazem
- [ ] Reuniões: aceitar .docx e áudio, este com o serviço `voice`, que hoje aceita até dois minutos
- [ ] Remarcar também no Google Agenda, pela fila de `gcalendar/outbox.py`
- [ ] Reuniões: prazo para apagar transcrições antigas, por contexto
- [ ] Código: testes de projetos com dependências ou em outras linguagens, em área isolada própria
- [ ] MCP: login por OAuth, quando houver um servidor real que o exija
- [ ] Notion: atualizar uma página existente, sempre com aprovação, e avisar mudanças em páginas escolhidas
- [ ] Google Agenda: mudar e cancelar compromissos, sempre com aprovação, e criar direto pela tela da agenda
- [ ] GitHub: reconhecer revisão pedida a um time e ler resultados de serviços fora do Actions
- [ ] Adiar um aviso ou item do resumo
- [ ] Preparar o resumo antes de uma reunião próxima, e não só no horário fixo
- [ ] Limite de gasto por execução e por dia, além do mensal
- [ ] Registrar o tempo de resposta de cada chamada de IA
- [ ] Documentação OpenAPI
- [ ] Instalar a tela no celular como aplicativo (PWA)
- [ ] Avisar antes de o saldo da DeepSeek acabar, pela consulta oficial `GET /user/balance`
- [ ] Testar o plano do ChatGPT com uma conta real
- [ ] Coletores de disponibilidade de serviços e de idade do backup
- [ ] Considerar feriados ao sugerir novo prazo
- [ ] Busca de memórias por significado, com o modelo local da 2.1
- [ ] Rever a nota de corte da busca com arquivos reais do dono
- [ ] Ler páginas digitalizadas (OCR), se fizer falta
- [ ] Publicar imagens pela integração contínua (necessário antes de instalar na VPS)
- [ ] Fixar imagens de terceiros por hash
