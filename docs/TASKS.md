# Tarefas

## Próximas
- [ ] Primeiro teste com provedor real, com teto baixo
- [x] Retenção por contexto: o Dephus propõe a exclusão e espera aprovação
- [x] Entrega 1.3: memória com registro, revisão, edição, exclusão, exportação e importação
- [ ] Avaliar a qualidade das sugestões de memória com um modelo real
- [x] Entrega 1.4: monitoramento, avisos, aprovações e parada geral
- [x] Entrega 1.6: resumo do dia (F01 básico), com agenda própria
- [x] Entrega 2.1: arquivos no contexto e busca por significado (RAG), com fontes à vista
- [x] Entrega 2.2: automações editáveis, com modelos que nascem desligados
- [x] Entrega 2.3: ferramentas no chat e Skills, com executor isolado
- [ ] Entrega 2.4: F09 Planejamento, F03 Mission Control e F02 Deep Research

## Funcionalidades

| Código | Nome | Fase | Situação |
| --- | --- | --- | --- |
| F01 | Daily Briefing | 1 e 3 | básico pronto em desenvolvimento; calendários e projetos reais na Fase 3 |
| F02 | Deep Research | 2 | não iniciado |
| F03 | Mission Control | 2 e 5 | não iniciado; monitoramento e aprovações já dão a base |
| F04 | Auto Skills | 6 | não iniciado |
| F05 | Modo Reunião | 3 | não iniciado |
| F06 | Modo Desenvolvedor | 3 | não iniciado |
| F07 | Modo Voz | 4 | não iniciado |
| F08 | Mapa de Conhecimento | 5 | não iniciado |
| F09 | Modo Planejamento | 2 | não iniciado |

Aceite do F01 básico, coberto por `backend/tests/test_briefing.py` e pelo teste de navegador:

- [x] Duas reuniões sobrepostas aparecem como conflito
- [x] Tarefa sem responsável continua visível como pendência
- [x] Fonte indisponível aparece como lacuna
- [x] Nenhum compromisso é criado
- [x] Repetir a execução atualiza o mesmo resumo do dia

## Melhorias
- [ ] Avaliar as ferramentas do chat e as Skills com um modelo real
- [ ] Experimentar uma Skill com dados próprios antes de ativar
- [ ] Usar Skills em automações
- [ ] Automações com dados do ERP, do GitHub e dos chamados, quando os conectores existirem (Fase 3)
- [ ] Avaliar os rascunhos de automação com um modelo real
- [ ] Enviar relatórios de automações por Telegram ou e-mail (Fase 3)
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
