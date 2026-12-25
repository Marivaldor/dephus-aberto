# Histórico

## Em preparação

- Passo a passo para rodar no Windows (`docs/WINDOWS.md`).

## 0.22.1 (25/12/2026)

- OpenCode Go no lugar do OpenCode Zen, com quatro modelos: DeepSeek Flash, GLM 5.3 Flash, GLM 5.3 e Kimi K3.1 Pro. Usa a franquia da assinatura e já aceita as ferramentas do chat.
- O gasto mostrado para o Go é o consumo da franquia pelo preço de tabela, e conta no teto.
- Assinatura inativa e franquia esgotada têm mensagem própria, e o modelo reserva assume.

## 0.22.0 (25/12/2026)

Visual novo na web e no aplicativo, com o avatar do Dephus.

- O Dephus ganhou um personagem, desenhado a partir da letra D da marca. Ele fica no alto das telas principais e mostra o que está acontecendo: pronto, trabalhando, ouvindo, falando, esperando aprovação ou dormindo, com a parada geral ativa.
- Tela **Aparência**, na web e no aplicativo: seis cores, três olhares e quatro acessórios. A escolha vale nos dois e pinta o painel inteiro.
- O início abre com a conversa: escreva, dite ou anexe ali mesmo, e o Dephus segue no chat.
- Menu da web em grupos, e um botão **Menu** no celular. O chat mostra balões e sugestões para começar.
- Ícone novo no Android e no iPhone. As animações param para quem pede menos movimento no aparelho.
- A atualização inclui uma migração do banco, que só cria a tabela do visual.

## 0.21.2 (25/12/2026)

- Segurança: o valor de uma senha ou chave escrita no código, como `SECRET_KEY = "..."` ou `default="..."`, é trocado por um marcador antes de ir à IA. Vale para o chat e para a tela Código, incluindo o texto do problema e as falhas dos testes. Até a 0.21.1, esse valor era enviado.
- Na tela Código, o valor volta ao aplicar a edição, só no arquivo de origem.
- A tela GitHub e a documentação mostram as permissões do token para enviar correções.

## 0.21.1 (25/12/2026)

- O chat abre o projeto, o README e os arquivos dos repositórios em que você ligar **Permitir leitura do código**, na tela GitHub. Nasce desligado e exige Contents, em leitura, no token.
- Arquivo com cara de segredo não é aberto, e texto com cara de chave não segue para a IA.
- O chat passou a dizer o que falta ligar, em vez de negar que a integração existe.
- Correção: com um proxy à frente, entrar pela porta local dava erro 500. Agora a tela mostra o endereço certo.
- Documentação: primeiro uso em um Android real, DNS privado do Android e ajustes do Nginx do host, e instalação em servidor local com domínio e VPN.

## 0.21.0 (25/12/2026)

Entrega 4.4, primeira parte: Modo Voz no painel.

- Ditado no chat, com transcrição no próprio servidor e revisão antes de enviar.
- Resposta falada opcional, que pode ser interrompida.
- Remarcar compromissos pelo chat. Pedido ambíguo mostra opções e espera o toque, também no aplicativo.
- Tela **Voz**, com retenção de áudio desligada por padrão.
- O chat agora informa à IA o dia da semana.
- Correção: o tempo de preparação de uma reunião podia ser sugerido entre 23h45 e 0h15.

## 0.20.0 (em desenvolvimento)

Entrega 4.3: notificações no celular.

- Aviso no Android com o aplicativo fechado, pelo projeto do Firebase do dono. Mostra só a quantidade.
- Tela **Celular** no painel, com situação, aparelhos e aviso de teste.
- Encerrar a sessão do aplicativo tira o aparelho da lista.
- O instalador foi compilado no GitHub e passou no emulador em 25/12/2026. Falta testar em aparelho e projeto do Firebase reais.

## 0.19.0 (25/12/2026)

Entrega 4.2: chat e anexos no aplicativo.

- Aplicativo: conversas por contexto, resposta em tempo real que continua depois de uma queda, parar, excluir e aprovar propostas dentro da conversa.
- Anexar arquivo à pergunta, no aplicativo e na web. O conteúdo vai ao modelo mesmo que não se pareça com a pergunta e vale para o resto da conversa.
- Rascunhos cifrados no aparelho. Nada é enviado sozinho quando a rede volta.
- Pergunta com confirmação perdida pode ser enviada de novo sem se repetir, no aplicativo e na web.
- No aplicativo, links das respostas mostram o endereço, e imagens não são carregadas.
- Corrigido: tarefa à espera da rede em um contexto sem autorização formal ficava gravada no aparelho.
- Teste de navegador: responde ao segundo fator em qualquer ponto do roteiro. Antes falhava quando a confirmação de cinco minutos vencia em um passo sem essa espera.

## 0.18.1 (24/12/2026)

Google Gemini como provedor de IA.

- Três modelos novos: Gemini Helium, Gemini 3.5 Flash-Lite e Gemini 4 Neon. Valem para o chat, as ferramentas e as demais tarefas de IA. DeepSeek e os outros continuam disponíveis.
- Ao gravar a chave, a tela avisa que o nível gratuito do Google usa as conversas para melhorar os produtos dele.
- Cada pedido vai com o registro de conversas desligado e com raciocínio baixo, que é cobrado como saída.
- Reserva, teto mensal e bloqueio por contexto valem como antes.

## 0.18.0 (24/12/2026)

Entrega 4.1: base do aplicativo para Android e iPhone.

- Aplicativo em Flutter: entrada com senha e segundo fator, resumo do dia, avisos, tarefas, aprovações e parada geral.
- Sem rede, o que já foi lido continua na tela, com a hora da cópia. Tarefas criadas ou concluídas esperam a conexão e chegam uma única vez.
- Tarefa que mudou em outro lugar não é sobrescrita: o aplicativo mostra o conflito.
- Aprovar, recusar e retomar exigem o servidor respondendo.
- Os dados ficam cifrados no aparelho e são apagados ao sair ou quando a sessão é encerrada pela web. Contexto sem autorização formal não fica gravado.
- API: o aplicativo entra pela mesma sessão da web, com o cabeçalho `X-Session-Token`. Tarefas aceitam `client_id` e `seen`.
- O instalador Android sai da integração contínua a cada envio.
- Corrigido: em telas que se atualizam sozinhas, uma leitura antiga e lenta podia mostrar por instantes o valor anterior a uma alteração.

## 0.17.0 (24/12/2026)

Entrega 3.7: Modo Desenvolvedor.

- Tela Código: escolher um repositório e uma issue, ou enviar um .zip, e receber um plano com impacto, passos e riscos.
- Com a sua autorização, a IA corrige uma cópia. Os testes rodam sem e com a correção, em área isolada, e a tela mostra o que mudou em cada um.
- O que não pôde rodar aparece com o motivo. Sem um teste que mostre a falha, a correção não é dada como provada.
- Diferenças na tela e em arquivo, que o Git aplica e desfaz.
- Envio de ramo novo e de pull request, com permissão própria por repositório e uma aprovação para cada. Merge e publicação ficam de fora.
- A tela de aprovações mostra as diferenças inteiras de um envio de código.
- Corrigido: depois de "Atualizar agora", as telas do GitHub, do Notion e dos calendários podiam continuar com os dados anteriores.

## 0.16.0 (24/12/2026)

Entrega 3.6: Modo Reunião.

- Tela Reuniões: preparar a partir da agenda, com pendências, decisões, dúvidas, arquivos e reuniões anteriores do mesmo assunto, e sugestões de pauta.
- Transcrição importada em texto, .vtt ou .srt, com declaração de autorização. Áudio ainda não.
- A IA organiza a ata em decisões, propostas discutidas, pendências e dúvidas, cada uma com o trecho de origem. Responsável e prazo só entram se foram ditos.
- Revisão antes de qualquer efeito. Depois da aprovação: criar tarefas, guardar decisões, guardar em Arquivos, propor página no Notion ou baixar.
- Limite de gasto por reunião. Leitura interrompida vira ata parcial e pode continuar.
- Aviso novo: reunião próxima com pendência, com proposta de horário para preparar.

## 0.15.0 (24/12/2026)

Entrega 3.5: servidores MCP.

- Tela Servidores MCP: adicionar servidores por contexto, ler o que cada ferramenta declara e escolher entre desligada, perguntar a cada uso e usar sem perguntar.
- O chat usa as ferramentas ligadas. As que podem alterar algo sempre pedem aprovação, com os dados exatos na tela.
- Ferramenta que muda depois de liberada é pausada, com aviso e comparação.
- Uso sem confirmação não se repete. O resultado aparece na tela, na Operação e no chat, quando pedido.
- Endereços da rede interna são recusados, salvo os listados em `DEPHUS_MCP_PRIVATE_HOSTS`.
- Servidores fictícios para testes, e conferência com o servidor do pacote oficial.

## 0.14.0 (24/12/2026)

Entrega 3.4: Notion.

- Tela Notion: conectar com uma conexão interna, escolher páginas ou bases de entrada e o contexto de cada uma e acompanhar os envios.
- O texto das páginas e os campos das bases entram na busca de Arquivos e nas respostas do chat, com a fonte. Mudanças, remoções e perda de acesso chegam em até meia hora.
- Cada entrada pode ficar fora do chat e continuar na busca.
- O chat propõe páginas no Notion. Todo envio pede aprovação no painel, e confirmação perdida não gera página em dobro.
- Aviso novo: problema na conexão.
- Notion fictício para testes.
- Corrigido: o agendador podia parar sozinho e deixar o `worker` de pé, sem nenhuma tarefa periódica e sem aviso. A agenda saiu do arquivo que causou a falha, e o `worker` agora reinicia se o agendador morrer.

## 0.13.0 (24/12/2026)

Entrega 3.3: Google Agenda.

- Tela Calendários externos: conectar com uma conta de serviço, escolher os calendários e o contexto de cada um e acompanhar os envios.
- Os compromissos do Google aparecem na agenda, no resumo do dia, nas automações, no planejamento, nas Skills e no chat. Mudanças e cancelamentos chegam em até cinco minutos.
- Dia inteiro e "não ocupa o horário" são respeitados nos conflitos e nos horários livres. O mesmo convite em dois calendários não conta como conflito.
- Avisos novos: conflitos nas próximas horas em um contexto e problema na conexão.
- O chat propõe compromissos no Google, sem convidados. Todo envio pede aprovação no painel, e confirmação perdida não gera compromisso em dobro.
- Google Agenda fictício para testes.

## 0.12.0 (24/12/2026)

Entrega 3.2: GitHub.

- Tela GitHub: conectar com um token restrito, escolher os repositórios e o contexto de cada um, ver issues, pull requests e testes, e acompanhar os envios.
- Leitura a cada cinco minutos, dentro dos limites do GitHub. Falta de permissão, corte e cópia velha aparecem na tela.
- Avisos de testes com falha, revisão pedida, issues atribuídas, pull requests parados e problema na conexão. Resumo do dia com os projetos.
- Automações: relatório Projetos no GitHub, duas medidas e o modelo Issues por prioridade, antes indisponível.
- O chat consulta os repositórios do contexto e propõe issues e comentários. Todo envio pede aprovação no painel, sem exceção.
- Confirmação perdida não gera envio em dobro: o Dephus procura o que enviou antes de repetir.
- Ações que saem do Dephus passam a ter um aviso próprio e nunca aceitam autorização permanente.
- GitHub fictício para testes.

## 0.11.0 (24/12/2026)

Entrega 3.1: Telegram.

- Tela Telegram: conectar um bot próprio, vincular uma única conta com código de uso único, escolher o que cada contexto envia e ver os últimos envios.
- Avisos chegam sem conteúdo. O texto aparece ao tocar em Ver, e só nos contextos liberados. Silêncio, limite e agrupamento são os do painel.
- Recusar ações pelo celular. Aprovar é opcional, nasce desligado e não vale para o que não pode ser desfeito.
- Conversa por mensagem no contexto escolhido, com a mesma conversa visível no painel.
- `/parar` aciona a parada geral. Retomar continua no painel, com segundo fator.
- Contas desconhecidas, grupos e robôs não recebem resposta. Contexto sem autorização formal não envia nem aviso.
- Serviço `telegram`, que busca as mensagens sem abrir porta. Telegram fictício para testes.

## 0.10.0 (24/12/2026)

Entrega 2.4: planejamento, pesquisas e central de operação.

- Tela Planejamento: objetivo, etapas, atividades, dependências, riscos e critérios, em lista, quadro e linha do tempo. A IA pode preparar o rascunho, e o que não foi dito fica em aberto.
- Adiar uma etapa ou atividade mostra as afetadas e a nova previsão. Só o que ficar marcado é aplicado, e a versão anterior é guardada.
- O plano cria tarefas e reserva horários livres na agenda, sempre com confirmação. Compromissos existentes nunca mudam.
- Tela Pesquisas: a IA sugere as buscas, o dono aprova cada texto, e só eles saem para a internet. Orçamento e prazo por pesquisa, com pausa, retomada e cancelamento.
- O relatório traz fontes, trechos conferidos na página, divergências, incertezas e lacunas. Sai em Markdown ou PDF, pela impressão do navegador. Se o orçamento ou o prazo acabar, o que foi encontrado é salvo como relatório parcial.
- Tela Operação: respostas, pesquisas, automações, ações, testes de Skills e leitura de arquivos em um só lugar, com filtros, custos, histórico e comandos. Diferencia cancelamento pedido, cancelamento confirmado e o que já tinha sido feito.
- Tavily entra como serviço de busca, com chave própria em IA e custos.

## 0.9.0 (24/12/2026)

Entrega 2.3: ferramentas no chat e Skills.

- O chat pode consultar tarefas, agenda e arquivos do contexto e propor tarefas e compromissos. Nasce desligado: a chave fica em Contextos e pede o segundo fator.
- Toda proposta feita pelo modelo espera sua aprovação, na própria conversa ou em Aprovações, mesmo com autorização permanente.
- Cada resposta mostra as ferramentas usadas, com o que foi pedido e o que foi lido.
- Tela Skills: criar, importar, exportar, testar, ativar, desligar, voltar a uma versão anterior e excluir. Três modelos prontos.
- Scripts de Skills rodam em um serviço próprio (`runner`), em WebAssembly, sem internet, arquivos, banco ou segredos, com limites de tempo e memória.
- Limites por resposta: 6 etapas, 12 ferramentas e 5 propostas. O teto de gasto e a permissão de IA externa são conferidos em cada etapa.

## 0.8.0 (24/12/2026)

Entrega 2.2: automações.

- Tela Automações: um gatilho, condições e até três ações, com editor, simulação sem efeitos, histórico, pausa e exclusão.
- Gatilhos: horário de Brasília (dias da semana ou dia do mês), situação do Monitoramento e antes de um compromisso.
- Ações: montar um relatório, avisar no painel ou propor uma tarefa, que segue o nível de autonomia do contexto.
- Modelos prontos para usar. Os que dependem de GitHub, chamados ou do ERP aparecem como ainda não disponíveis.
- Toda automação nasce desligada. Cada fato dispara uma única execução, mesmo com reinício do servidor. Uma falha é desfeita e tentada de novo em 1, 5 e 15 minutos.
- Descrição em texto livre: a IA preenche o editor e o dono confere antes de salvar.

## 0.7.0 (24/12/2026)

Entrega 2.1: arquivos e busca por significado.

- Tela Arquivos, por contexto: PDF, Word (.docx), Markdown, texto e CSV, até 10 MB cada e 500 MB no total.
- Busca por palavras e pelo significado, com nome do arquivo, página e o motivo de cada resultado.
- O chat recebe só os trechos ligados à pergunta e mostra quais foram enviados, com link para o trecho.
- Cada arquivo pode ficar fora do chat. Contexto corporativo só aceita arquivos com a autorização formal registrada.
- A leitura e o modelo de busca rodam em um serviço próprio (`reader`), sem internet, sem banco e sem segredos. Nenhum arquivo vai a terceiros para ser indexado.
- Excluir um arquivo apaga também os trechos, os vetores e as citações nas conversas.

## 0.6.0 (23/12/2026)

Entrega 1.6: resumo do dia (F01 básico).

- Agenda própria, com compromissos por contexto, confirmados ou a confirmar.
- Resumo do dia na tela inicial: o que exige ação, compromissos, conflitos, intervalos livres, pendências sem prazo ou responsável, decisões recentes e sugestões de foco.
- Mostra quando cada fonte foi lida e avisa se alguma estiver indisponível ou desatualizada.
- Geração automática opcional, uma vez por dia, com aviso no painel. Nasce desligada, com horário sugerido de 7h30.
- Tarefas ganham responsável.
- Contextos novos nascem no nível de autonomia Assistente. Os existentes não mudam.

## 0.5.0 (23/12/2026)

- Plano do ChatGPT como modelo principal ou reserva do chat, pelo login oficial da OpenAI. Desligado por padrão: veja as condições em `docs/PROVIDERS.md`.
- O modelo reserva também assume quando a chamada passaria do teto de gasto.
- Aviso no painel quando um provedor fica sem saldo ou o plano atinge o limite.

## 0.4.0 (23/12/2026)

Entrega 1.4.

- Monitoramento a cada 5 minutos: disco, memória, gasto de IA, tarefas atrasadas ou paradas e conversas além da retenção.
- Um aviso por situação. Só volta a avisar se ela piorar ou ganhar itens novos.
- Avisos no painel com horário de silêncio, entrega agrupada, limite diário e retorno ("Útil" e "Menos disso").
- Ações preparadas pelo Dephus esperam aprovação, valem uma vez e expiram em 48 horas. Autorização permanente opcional por contexto.
- Botão "Parar tudo", com retomada pelo segundo fator.
- Tela inicial, Tarefas, Aprovações e Monitoramento.
- Prazo de retenção de conversas por contexto, sempre com aprovação antes de excluir.

## 0.3.0 (23/12/2026)

Entrega 1.3.

- Memórias por contexto, com tipo, importância, validade e origem.
- Sugestões a partir do chat, usadas só depois da confirmação do dono. Podem ser desligadas por contexto.
- Contradição vai para revisão. A memória substituída fica guardada, com data.
- Cada resposta mostra as memórias consultadas e de onde vieram.
- Exportação em Markdown e importação com comparação e escolha item a item.
- Memória excluída não volta como sugestão.

## 0.2.0 (23/12/2026)

Entrega 1.2.

- Chat por contexto, com resposta em tempo real, interrupção, retomada após queda e exclusão de conversas.
- Gateway de IA para DeepSeek, OpenCode Zen, OpenAI API e Claude API, com modelo principal e reserva trocados pelo painel.
- Teto mensal de US$ 20 (ajustável), tetos por agente e tarefa, reserva de custo antes da chamada e relatório de gasto.
- Chaves de provedores cifradas, gravadas pelo painel com confirmação do segundo fator.
- Camada de leitura do ERP da empresa, independente de fornecedor, com dados fictícios.
- Serviço `worker` (Celery) em rede separada.

## 0.1.0 (23/12/2026)

Fase 0 e entrega 1.1.

- Login por e-mail e senha, segundo fator (TOTP) obrigatório, códigos de recuperação e controle de sessões.
- Contextos Pessoal, Profissional, Empresa, Desenvolvimento e Infraestrutura, com isolamento por linha no PostgreSQL.
- Nível de autonomia e bloqueio de IA externa por contexto. As mudanças pedem o segundo fator de novo.
- Trilha de auditoria que aceita só inserção.
- Telas de login, contextos, sessões e auditoria.
- Docker Compose com serviços sem privilégios, backup diário cifrado e roteiro de restauração.
- Integração contínua com testes, instalação completa, navegador e restauração.
