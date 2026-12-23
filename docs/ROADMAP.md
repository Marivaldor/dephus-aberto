# Roadmap

| Fase | Entrega | Condição para avançar | Situação |
| --- | --- | --- | --- |
| 0. Preparação | Repositório, integração contínua, diagnóstico da VPS | testes a cada envio | repositório e integração contínua prontos; diagnóstico por servidor |
| 1.1 Fundação | Login com segundo fator, contextos, auditoria, backup | restauração em ambiente limpo | pronta em desenvolvimento |
| 1.2 Chat | Conversas com streaming, provedores, custos e limites | troca automática de provedor testada | pronta em desenvolvimento; falta validar com um provedor real |
| 1.3 Memória | Registro, revisão, edição, exclusão, exportação | nenhum vazamento entre contextos | pronta em desenvolvimento; falta avaliar as sugestões com um modelo real |
| 1.4 Heartbeat | Coletores de VPS e tarefas, notificações, aprovações, parada geral | 14 critérios do MVP cumpridos na VPS | pronta em desenvolvimento; falta conferir os critérios em um servidor real |
| 2. Inteligência | Busca vetorial, RAG, Skills, executor isolado, automações, Telegram, resumo diário | tentativas de injeção bloqueadas | próxima |
| 3. Integrações | GitHub, Notion e MCP; Outlook e Teams após autorização; ERP da empresa | cada conector com teste e desconexão | |
| 4. Aplicativo | Flutter com chat, voz, push e aprovações | aprovação remota em aparelho real | |
| 5. Multiagentes | Developer, Infra e Secretary | ganho comprovado sobre o agente único | |
| 6. Evolução | Padrões de uso, Auto Skills, Modo Reunião, Mapa de Conhecimento | definida pelo uso | |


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
