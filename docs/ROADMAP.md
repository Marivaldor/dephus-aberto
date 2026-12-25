# Roadmap

| Fase | Entrega | Condição para avançar | Situação |
| --- | --- | --- | --- |
| 0. Preparação | Repositório, integração contínua, diagnóstico da VPS | testes a cada envio | repositório e integração contínua prontos; diagnóstico por servidor |
| 1.1 Fundação | Login com segundo fator, contextos, auditoria, backup | restauração em ambiente limpo | pronta em desenvolvimento |
| 1.2 Chat | Conversas com streaming, provedores, custos e limites | troca automática de provedor testada | pronta em desenvolvimento; falta validar com um provedor real |
| 1.3 Memória | Registro, revisão, edição, exclusão, exportação | nenhum vazamento entre contextos | pronta em desenvolvimento; falta avaliar as sugestões com um modelo real |
| 1.4 Heartbeat | Coletores de VPS e tarefas, notificações, aprovações, parada geral | 14 critérios do MVP cumpridos na VPS | pronta em desenvolvimento; falta conferir os critérios em um servidor real |
| 1.6 Resumo do dia | Agenda própria e F01 básico | critério de aceite do F01 | pronta em desenvolvimento |
| 2.1 Arquivos | Leitura isolada, busca por palavras e significado, fontes no chat | nenhum vazamento entre contextos e exclusão completa | pronta em desenvolvimento; falta avaliar as respostas com um provedor real |
| 2.2 Automações | Gatilhos, condições e ações, com modelos desligados | nenhuma execução repetida após queda ou reinício | pronta em desenvolvimento; falta avaliar o rascunho por texto com um provedor real |
| 2.3 Ferramentas e Skills | Consultas e propostas no chat; Skills com versões, testes e executor isolado | tentativas de injeção bloqueadas | pronta em desenvolvimento; falta avaliar o uso das ferramentas com um provedor real |
| 2.4 Planejamento e pesquisa | F09, F03 e F02 | critérios de aceite de cada uma | pronta em desenvolvimento; falta uma pesquisa real, com chave da Tavily e de IA |
| 3.1 Telegram | Avisos, aprovações, conversa e parada geral pelo celular | conta única, sem repetição e com desconexão | pronta em desenvolvimento; falta um bot real |
| 3.2 GitHub | Issues, revisões e testes por contexto; propostas de issue e comentário | nenhum envio sem aprovação ou em dobro, e desconexão completa | pronta em desenvolvimento; falta uma conta real |
| 3.3 Google Agenda | Calendários por contexto na agenda, no resumo e nos avisos; propostas de compromisso | nenhum compromisso sem aprovação ou em dobro, e desconexão completa | pronta em desenvolvimento; falta uma conta real |
| 3.4 Notion | Páginas e bases por contexto na busca e no chat; propostas de página | nenhuma página sem aprovação ou em dobro, e desconexão completa | pronta em desenvolvimento; falta uma conta real |
| 3.5 Servidores MCP | Lista de servidores e ferramentas liberadas, uso no chat | nada sem liberação, definição trocada pausa, sem uso em dobro | pronta em desenvolvimento; falta um serviço real |
| 3.6 Modo Reunião | Preparação, transcrição importada, ata com trechos, revisão e tarefas | pendência sem dono fica sem dono, item aponta o trecho, nada enviado | pronta em desenvolvimento; falta um modelo real |
| 3.7 Modo Desenvolvedor | Cópia do projeto, plano, correção, testes antes e depois, ramo e pull request | falha reproduzida e corrigida, motivo do que não rodou, nenhum envio sem autorização | pronta em desenvolvimento; faltam um modelo e um token reais |
| 3. Integrações | F01 com fontes reais; Outlook e Teams após autorização; ERP da empresa | cada conector com teste e desconexão | |
| 4.1 Base do aplicativo | Entrada, resumo, avisos, tarefas, aprovações, parada geral e uso sem rede | nada em dobro nem sobrescrito, nada aprovado sem rede, saída apaga o aparelho | pronta em desenvolvimento; entrou em um Android real em 25/12/2026; faltam o uso sem rede e o encerramento pela web |
| 4.2 Chat no aplicativo | Conversas, resposta em tempo real, anexos e rascunhos | pergunta nunca em dobro, rascunho só sai quando o dono envia, queda não perde a resposta | pronta em desenvolvimento; o chat respondeu em um Android real em 25/12/2026; faltam resposta aos poucos, anexos e rascunhos |
| 4.3 Notificações no celular | Aviso com o aplicativo fechado, pelo Firebase do dono | tela bloqueada sem assunto, sessão encerrada não recebe, aviso não se acumula | instalador compilado e testado em emulador; faltam aparelho e projeto do Firebase reais |
| 4.4 Modo Voz (F07) | Ditado com transcrição no próprio servidor, resposta falada e opções para pedido ambíguo | opções de horário aguardam confirmação; texto funciona sem microfone | pronto no painel; falta o aplicativo |
| 4. Aplicativo | Flutter com chat, voz (F07), push e aprovações | aprovação remota em aparelho real | |
| 5. Multiagentes | Developer, Infra e Secretary; F03 ampliado e F08 | ganho comprovado sobre o agente único | |
| 6. Evolução | Auto Skills (F04), demais provedores e conectores | definida pelo uso | |


## Critérios do MVP

Situação em 23/12/2026, verificada fora da VPS. O MVP só será declarado pronto quando todos passarem nela.

| Nº | Critério | Verificação |
| --- | --- | --- |
| 1 | Segundo fator e encerramento de sessão à distância | teste automático |
| 2 | Resposta em tempo real, com interrupção | teste automático |
| 3 | Conversa continua após perder a conexão | teste automático |
| 4 | Segundo provedor assume e a troca é registrada | teste automático, com provedor simulado |
| 5 | Modelo muda pelo painel | teste automático |
| 6 | Teto bloqueia novas chamadas e avisa | teste automático |
| 7 | Preferência usada em outra conversa, com origem | teste automático, com provedor simulado |
| 8 | Memórias: editar, excluir, exportar, importar | teste automático |
| 9 | Nenhum vazamento entre contextos | teste automático, com o usuário da aplicação |
| 10 | Disco acima do limite gera um único alerta | teste automático e medição real na instalação completa |
| 11 | Silêncio respeitado, com entrega agrupada | teste automático |
| 12 | Ação só após aprovação e uma única vez | teste automático e queda forçada do worker na instalação completa |
| 13 | Parada geral em até 5 segundos | teste automático e medição na instalação completa, com ação em curso |
| 14 | Restauração em ambiente limpo pelo BACKUP.md | roteiro executado na integração contínua |
