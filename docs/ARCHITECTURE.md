# Arquitetura

```mermaid
flowchart LR
  U[Navegador] --> N[nginx<br/>127.0.0.1:8080]
  A[Aplicativo<br/>Android e iPhone] --> N
  N -->|/api e /_allauth| B[backend<br/>Django + Gunicorn]
  N -->|demais caminhos| W[web<br/>Next.js]
  B --> P[(PostgreSQL 18)]
  B --> R[(Redis)]
  R --> Q[worker<br/>Celery]
  Q --> P
  Q --> I[Provedores de IA]
  Q --> H[GitHub]
  Q --> G[Google Agenda]
  Q --> O[Notion]
  Q --> M[Servidores MCP]
  Q --> T[Tavily<br/>busca na internet]
  B --> V[voice<br/>transcrição do ditado]
  B --> L[reader<br/>arquivos e modelo de busca]
  Q --> L
  Q --> S[runner<br/>Skills e testes]
  G[telegram<br/>leitura e envio] --> P
  G --> R
  G --> X[Telegram]
  M[migrate<br/>roda e termina] --> P
  K[backup<br/>diário] --> P
```

- `nginx` é a única porta publicada, e somente em `127.0.0.1`. API e telas ficam na mesma origem, sem CORS.
- PostgreSQL, Redis, `migrate` e `backup` estão na rede `data`, que não tem saída para a internet.
- O Redis guarda cache, contadores de tentativas, a fila e os eventos do chat. Se reiniciar, só a resposta em andamento se perde.
- `voice` transcreve o ditado em um processo descartável. Fica em uma rede própria, só com o `backend`. Se parar, o chat por texto segue normal.
- `reader` abre arquivos de terceiros. Fica em uma rede própria, sem internet, sem banco e sem segredos. Se parar, os envios esperam e a busca continua por palavras.
- `runner` roda scripts de Skills e testes de projetos em WebAssembly. Só o `worker` o alcança, por uma rede própria, sem internet, banco ou segredos. Se parar, as Skills com script falham e as correções de código esperam.
- Só o `worker` chama provedores de IA, o serviço de busca, o GitHub, o Google Agenda, o Notion e os servidores MCP. Ele não recebe conexões e não alcança as telas.
- `telegram` busca as mensagens no Telegram e envia as respostas. Não recebe conexões. Se parar, o painel segue normal. Usou cerca de 115 MB nos testes; o limite é 256 MB.

## Módulos do backend

| Módulo | Responsabilidade |
| --- | --- |
| `core` | isolamento por linha, permissões da API, cifragem, saúde, logs em JSON |
| `audit` | trilha de auditoria |
| `contexts` | contextos e suas regras |
| `ai` | catálogo de modelos, chaves, tetos e o gateway |
| `notifications` | avisos, silêncio, agrupamento e limite |
| `policy` | portão de ações, aprovações e parada geral |
| `memory` | memórias, sugestões, exportação e importação |
| `knowledge` | arquivos, cópias de textos externos, trechos e busca |
| `todo` | tarefas |
| `voice` | ditado, preferências de voz e retenção de áudio |
| `agenda` | compromissos escritos pelo dono e copiados de calendários externos |
| `github` | conta, repositórios por contexto, cópia local e envios aprovados |
| `gcalendar` | Google Agenda: conta de serviço, leitura dos calendários e envios aprovados |
| `notion` | Notion: conexão interna, leitura das páginas e envios aprovados |
| `mcp` | servidores MCP: leitura das ferramentas, liberação e usos aprovados |
| `planning` | planos, versões, previsão de atraso e blocos de trabalho |
| `skills` | Skills: formato, versões, testes, ativação e execução |
| `research` | pesquisas: buscas aprovadas, leitura, relatório e exportação |
| `meetings` | reuniões: preparação, transcrição importada, ata com trechos e o que fazer com ela |
| `coding` | correção de código: cópia, plano, testes, alterações e pedidos de envio |
| `chat` | conversas, geração, ferramentas do modelo e eventos em tempo real |
| `erp` | contrato de leitura do ERP da empresa e conector fictício |
| `heartbeat` | coletores, sinais e decisões |
| `briefing` | resumo do dia, só leitura |
| `telegram` | conta vinculada, permissões por contexto, leitura e envio de mensagens |
| `push` | notificações no celular, pelo Firebase |
| `automations` | automações do dono: gatilhos, condições, ações e histórico |
| `operations` | central de operação: lê os outros módulos e repassa comandos |
| `accounts` | dono, login, segundo fator, eventos de autenticação |

Um módulo só importa os que estão acima dele nesta tabela, `chat` e `erp` não se conhecem, nem `automations`, `telegram` e `push`, nem `gcalendar`, `notion` e `mcp`, nem `skills`, `research` e `meetings`, nem `memory`, `knowledge`, `todo`, `agenda` e `github`. O `import-linter` impede o contrário.

## Caminho de uma requisição

1. O Django valida a sessão (cookie `HttpOnly`) e o token CSRF.
2. `SecondFactorRequired` recusa a sessão que não confirmou o segundo fator.
3. `ScopedAPIView` informa ao PostgreSQL quem é o usuário, dentro da transação.
4. As políticas do banco filtram as linhas. Uma consulta sem filtro no código continua limitada.
5. Se a ação for sensível, `RecentSecondFactor` exige confirmação nos últimos cinco minutos e o evento entra na auditoria na mesma transação.

## Caminho de uma mensagem do chat

1. A API grava a pergunta e uma resposta vazia, e agenda a geração após confirmar a transação.
2. O `worker` abre a conversa enxergando só o contexto dela.
3. O gateway confere, nesta ordem: IA externa liberada no contexto, chave gravada, custo máximo dentro dos tetos. Só então chama o provedor.
4. Cada trecho vai para um Redis Stream. O navegador o recebe por Server-Sent Events.
5. Se a conexão cair, o navegador informa o último evento recebido e continua dali. A geração não depende do navegador aberto.
6. Se o modelo principal falhar, o texto parcial é descartado, o reserva recomeça e a troca entra na auditoria. A regra do contexto é conferida de novo.
7. O custo reservado é trocado pelo informado. Em resposta interrompida, o custo é estimado por excesso.

## Caminho de uma memória

1. Ao terminar uma resposta, o `worker` pede ao gateway até três sugestões sobre a mensagem do dono. É uma chamada separada, com custo próprio (`memoria / sugestao`), e pode ser desligada por contexto.
2. A resposta do modelo é validada item a item. Repetidas, já excluídas ou com sinal de senha e chave são descartadas.
3. A sugestão espera a revisão do dono. Se contradiz uma memória ativa, ele escolhe substituir ou manter as duas. A substituída fica guardada, com data.
4. A cada pergunta, `recall` escolhe até 30 memórias ativas e válidas do contexto: preferências primeiro, depois as mais próximas do assunto pela busca textual do PostgreSQL. A busca por significado ainda não foi ligada às memórias.
5. Elas entram no pedido como dados e ficam registradas na resposta, com a origem à vista na tela.

O banco é a fonte única. O Markdown exportado contém dados pessoais e não deve ir para o Git.

## Caminho de um arquivo

1. A API confere tipo, tamanho, repetição, espaço e a autorização do contexto. O original fica no PostgreSQL, sob o mesmo isolamento e o mesmo backup dos outros dados.
2. O `worker` manda o conteúdo ao `reader`, que o abre em um processo descartável, com limite de tempo, processador e memória. Volta só texto.
3. O texto é dividido em trechos de cerca de 1.000 caracteres, por página e título, e já pode ser buscado por palavras.
4. O `reader` calcula um vetor por trecho com o modelo `multilingual-e5-small` (licença MIT). A ordem dos resultados soma as duas buscas.
5. No chat, vão ao modelo de IA até 6 trechos, e só os que têm metade das palavras da pergunta ou significado próximo. Eles entram como dados, entre marcas sorteadas a cada pergunta, e ficam registrados na resposta.
6. Um arquivo anexado à pergunta vai inteiro, quando pequeno. De um grande vão os trechos mais próximos da pergunta e o começo. O limite é de 24 KB para os 5 anexos mais recentes da conversa, e o modelo é avisado quando algo ficou de fora.
7. Se `worker` ou `reader` cair, a varredura de cada minuto retoma de onde parou.

A nota de corte foi medida com perguntas fictícias em português que quase não repetem palavras da resposta (`reader/tests/test_model.py`): cerca de 3 em cada 4 perguntas com resposta passam, e 1 em cada 10 sem relação também passa. A resposta certa ficou entre os três primeiros resultados em 28 de 32 casos. São amostras pequenas: convém rever com arquivos reais.

## Monitoramento e ações

```mermaid
flowchart LR
    C["Coletor lê"] --> S{"Piorou ou há item novo?"}
    S -->|não| U["Atualiza o sinal, sem avisar"]
    S -->|sim| D["Pontuação e regras"]
    D --> N["Aviso: agora ou no resumo"]
    D --> P["Portão: prepara a ação"]
    P --> A{"Aprovação ou autorização"}
    A -->|sim| X["Executa uma vez"]
```

1. O agendador roda dentro do `worker` e, a cada 5 minutos, enfileira uma rodada. Uma trava no banco impede duas ao mesmo tempo.
2. Cada coletor só lê. Coletores de contexto enxergam apenas o próprio contexto. Se um falhar, os outros seguem e os sinais dele ficam como estavam.
3. A pontuação combina urgência, impacto, relevância, confiança e o seu retorno sobre avisos anteriores. As regras são fixas e não usam IA. O modelo econômico previsto na arquitetura para casos sem regra não foi necessário nesta entrega.
4. Avisos comuns respeitam silêncio e limite diário. Os retidos chegam juntos no fim do silêncio. Críticos chegam sempre.
5. O portão confere parada geral e nível de autonomia, fixa os argumentos e pede aprovação. Só age sozinho com nível Executor, autorização permanente e ferramenta não destrutiva.
6. A ação e o registro de conclusão são gravados na mesma transação. Se o `worker` cair no meio, o banco desfaz tudo e a varredura reenvia em até dois minutos.
7. A parada geral vale no instante em que é gravada. Uma ação em curso confere de novo antes de concluir e se desfaz.

## Resumo do dia

1. O agendador confere a cada minuto se o horário do dono já passou no fuso de São Paulo. Se o servidor estava desligado, o resumo sai quando ele voltar, no mesmo dia.
2. Cada fonte é lida em separado. A que falhar aparece como indisponível e as outras seguem. Sem a agenda, o resumo não afirma que há horário livre.
3. As regras são fixas, sem IA. Relação entre compromisso, tarefa e decisão usa palavras em comum dentro do mesmo contexto, e a tela diz isso.
4. Um conflito entre dois contextos gera um item em cada um, sem o nome do compromisso do outro.
5. Itens, marca de envio e aviso são gravados na mesma transação, com trava por dia. Repetir a execução atualiza o mesmo resumo e não avisa de novo.
6. A geração automática respeita parada geral, silêncio e limite de avisos. A pedido do dono, funciona sempre, porque só lê.

## Automações

1. Uma automação tem um gatilho, até cinco condições e até três ações, sempre de listas fechadas (`definition.py`). O formato é conferido ao gravar e de novo a cada execução. Não há campo para comando, código ou endereço.
2. O agendador confere a cada minuto as que estão ligadas. Cada uma roda em sua própria transação, com trava: uma com defeito não segura as outras.
3. Todo disparo tem uma chave: o horário, a decisão do monitoramento ou o compromisso com sua hora. O banco aceita uma só execução por chave.
4. Os efeitos e o registro da execução são confirmados juntos. Se o `worker` cair no meio, nada fica pela metade, e a varredura seguinte refaz.
5. Um erro desfaz os efeitos e agenda nova tentativa em 1, 5 e 15 minutos. Depois disso, a execução é dada como falha e o dono recebe um aviso.
6. Se o servidor esteve parado, só o último horário vencido é executado, e com até 6 horas de atraso. Além disso, ele aparece como perdido.
7. Cada leitura enxerga só o contexto da automação, também no banco. Propor tarefa passa pelo portão: sugestão no nível Assistente, aprovação no Copiloto e execução direta só no Executor com autorização permanente.
8. A simulação usa o mesmo código de leitura da execução e para antes de gravar.
9. No texto livre, a IA devolve um rascunho que passa pela mesma conferência e só preenche o editor.

Todas as ações de hoje alteram apenas o banco. Uma ação externa (e-mail, ERP) exigirá um estado "em execução", chave de idempotência aceita pelo destino e conferência antes de repetir.

## Ferramentas no chat

1. Com a chave "Ferramentas no chat" ligada no contexto, o modelo recebe uma lista fechada: consultar tarefas, consultar agenda, buscar nos arquivos, propor tarefa, propor compromisso e as Skills ligadas. As propostas só entram a partir do nível Copiloto.
2. O modelo escolhe o nome e os argumentos. `apps/chat/tools.py` confere, a cada pedido, a parada geral, a chave do contexto, os argumentos e os limites. O gateway confere a permissão de IA externa e reserva o custo em cada etapa.
3. Uma resposta tem até 6 chamadas ao modelo, 12 ferramentas e 5 propostas. Cada resultado tem até 8 mil caracteres.
4. Uma proposta sempre espera o dono, mesmo com autorização permanente: um texto lido no caminho pode ter influenciado o modelo.
5. Os resultados voltam entre marcas aleatórias, como dado. Isso ajuda, mas não é a proteção: ela está nos itens 2 e 4.
6. Se o modelo principal cair no meio, o reserva recebe os resultados já obtidos, e nenhuma ferramenta roda de novo por causa da troca.
7. Cada uso fica guardado na resposta, com argumentos e resultado, e gera um evento de auditoria sem o conteúdo. Do arquivo, fica só a citação: excluí-lo basta para o texto sumir daqui.

## Skills

1. Uma Skill é um `SKILL.md` com cabeçalho e instruções e, se precisar, um script em Python com testes. O formato está em [SKILLS](SKILLS.md).
2. Salvar ou importar cria uma versão, que nunca muda. Com script, ela só pode ser ativada se passar em todos os testes. Ativar pede o segundo fator e mostra o que o script poderá ler. Voltar atrás é ativar uma versão anterior.
3. O servidor confere a entrada, junta só os dados permitidos do contexto e manda tudo ao `runner`. A saída também é conferida antes de chegar ao modelo.
4. O script roda em um Python compilado para WebAssembly, em um processo novo a cada vez. Não existe pasta, rede, variável de ambiente ou outro processo para ele alcançar. Há limite de cálculo, memória, tempo e tamanho da resposta.
5. Os testes usam só os dados escritos neles. Se o `worker` ou o `runner` cair, a varredura de cada minuto retoma os que ficaram esperando.

O modelo não cria nem altera Skills. Sugerir Skills a partir do uso é a F04, na Fase 6. Uma Skill não alcança servidores MCP.

## Planejamento

1. Um plano é um documento conferido pelo código (`planning/document.py`): etapas, atividades, dependências sem ciclo, riscos e critérios. Cada gravação cria uma versão, que nunca muda.
2. A situação de cada atividade fica fora do documento. Marcar como feita não cria versão. Com tarefa criada, vale a conclusão da tarefa, dos dois lados.
3. O adiamento é uma conta fixa em dias úteis, sem IA (`planning/forecast.py`). Datas e responsáveis em branco continuam em branco, e a tela lista o que pode ser afetado sem data conhecida.
4. Ao aplicar, o servidor refaz a conta e só aceita linhas que estavam na proposta. Se o plano mudou com a tela aberta, responde 409.
5. Os blocos usam os horários livres de todos os contextos, sem expor títulos, e são conferidos de novo ao reservar. Só criam compromissos novos.

## Pesquisas

```mermaid
flowchart LR
  P[Pergunta] --> S[IA sugere buscas] --> A{Dono aprova}
  A --> B[Busca na Tavily] --> L[IA lê e anota trechos] --> R[IA escreve o relatório]
  B -. orçamento ou prazo acabou .-> X[Relatório parcial]
  L -. idem .-> X
```

1. Depois da aprovação, nenhum texto novo sai para o serviço de busca: o modelo não tem como criar buscas. Uma página com ordens escondidas não consegue mandar nada para fora.
2. A Tavily busca e devolve o texto das páginas. O Dephus nunca abre um endereço externo.
3. Um trecho só entra se existir, palavra por palavra, no texto da página. O relatório só pode citar fontes que tenham trecho aceito.
4. O trabalho anda em passos curtos, e cada um grava antes do seguinte. Um passo tem um dono por vez, com sinal renovado. Se o `worker` cair, a varredura retoma em cerca de dois minutos e repete no máximo a chamada que estava em curso.
5. Cada chamada reserva o custo antes, dentro do orçamento da pesquisa e do teto do mês. Sem saldo, a pesquisa termina com o que já tem e lista as lacunas.
6. Pausar e cancelar primeiro viram um pedido. Só o processo que faz o trabalho confirma, e informa o que já tinha sido feito. A parada geral pausa todas.

## Central de operação

A central não guarda nada: lê as tabelas de cada módulo na hora (`operations/readers.py`), então mostra o mesmo em qualquer aparelho. A tela relê a cada 4 segundos. Os comandos chamam o serviço do módulo de origem, com as mesmas regras. Só aparece o comando que cabe na situação atual.

O `worker` envia um sinal por minuto. Sem sinal por três minutos, a tela avisa.

## Telegram

Um processo próprio repete quatro passos: envia o que está na fila, atualiza as mensagens que esperam desfecho, aguarda até 8 segundos por novidades e trata cada uma.

1. **Entrada.** A posição de leitura avança na mesma transação do efeito. Uma mensagem repetida é ignorada, e uma com defeito é pulada. As respostas ao Telegram saem só depois de confirmada a transação.
2. **Conta.** Só a conta vinculada, em conversa privada, é atendida. O resto é contado e descartado, sem guardar o texto.
3. **Avisos.** O módulo leva ao Telegram o que o painel já entregou. Silêncio, limite e agrupamento são decididos em `notifications`, em um só lugar.
4. **Envio.** O estado "enviando" é gravado antes da chamada. Queda ou resposta incerta vira "sem confirmação" e não se repete. A exceção é o "Pensando...", que não tem conteúdo nem efeito.
5. **Aprovação.** O envio guarda a impressão digital da versão mostrada, e o portão confere de novo ao aprovar.
6. **Troca ou desconexão.** Cada transação confere se o token em uso ainda é o gravado. Se mudou, o que chegou é descartado.

## Notificações no celular

O `worker` faz uma rodada por minuto, com uma trava. Nenhuma chamada acontece dentro de uma transação.

1. **O que envia.** O que `notifications` entregou na última hora, não foi lido e ainda não tocou o celular. Vários avisos viram uma notificação só.
2. **Repetição.** O aviso é marcado depois que o Firebase aceita. Uma queda no meio pode repetir o envio, que então ocupa o lugar do anterior na tela.
3. **Aparelho.** O aplicativo busca no servidor a identificação do projeto, pede a permissão e registra o código da instalação. O código é atualizado a cada abertura e apagado quando o Firebase informa que não vale mais.
4. **Falhas.** Pausa pedida pelo Google é respeitada. Chave recusada suspende os envios até o dono gravar outra.
5. **Android.** A identificação do projeto, que não é segredo, fica nas preferências do aplicativo. Assim o Android mostra a notificação sem abrir o aplicativo.

## GitHub

O `worker` faz uma rodada por minuto, e a tela pode antecipá-la. Uma trava impede duas rodadas ao mesmo tempo. Nenhuma chamada acontece dentro de uma transação.

1. **Conta.** O token é conferido, e a lista de repositórios é guardada para a escolha. Outra conta não herda os repositórios da anterior.
2. **Envios.** Aprovar grava o envio em uma fila, na mesma transação da aprovação. "Enviando" é gravado antes da chamada. Sem confirmação, a marca do envio é procurada no GitHub antes de qualquer repetição.
3. **Leitura.** Cada repositório tem intervalo e espera próprios. Uma parte sem permissão vira lacuna declarada e não derruba as outras. A leitura é parcial, por data, com uma completa por dia. Nada é gravado se a resposta vier fora do formato.
4. **Identidade.** O repositório é reconhecido pelo número, conferido antes de ler e de escrever. Se o nome passar a outro, nada é lido nem enviado.
5. **Remoção.** Tirar um repositório apaga a cópia, e `heartbeat` e `briefing` apagam o que derivaram dela.

Os outros módulos leem só a cópia local, por `github.services`. O código é a exceção: `coding` e o chat o leem na hora, por `github.code`, a pedido do dono, fora de transação e sem guardar no `github`. O que pode ser aberto é decidido em `core/source.py`, igual para os dois.

## Google Agenda

Segue o desenho do GitHub: uma rodada por minuto no `worker`, com trava, sem chamada dentro de transação e com fila para o que foi aprovado. O que muda:

1. **Conta.** O `worker` assina um pedido com a chave da conta de serviço e recebe um acesso de até uma hora, usado só naquela rodada e nunca gravado. Pede leitura; a permissão de escrita só é pedida quando há algo aprovado para criar.
2. **Leitura.** Uma janela de ontem até dois meses à frente, inteira uma vez por hora e só as mudanças nos intervalos. O Google expande as séries em compromissos separados. A descrição e os convidados nem são pedidos.
3. **Onde fica.** Os compromissos entram na tabela da `agenda`, ligados ao calendário de origem. Resumo, avisos, automações, planejamento, Skills e chat já liam a agenda e passam a vê-los sem saber de onde vieram. Outro provedor pode usar o mesmo caminho.
4. **Envios.** O código do compromisso no Google é escolhido pelo Dephus antes do envio. Sem confirmação, ele é procurado por esse código, e uma repetição usa o mesmo.

## Servidores MCP

O Dephus é só cliente: usa ferramentas de fora e não oferece as suas. O cliente (`mcp/client.py`) é próprio e pequeno, sem a biblioteca oficial em produção. Ela entra nos testes, como servidor.

1. **Descoberta.** Uma vez por hora o `worker` combina a versão do protocolo e lê a lista de ferramentas. Fala a versão 2026-07-28, sem sessão, e as três anteriores, com sessão.
2. **Liberação.** Toda ferramenta nasce desligada. O dono lê a definição e liga. O que ele leu vira uma impressão digital: se a definição mudar, a ferramenta para até nova leitura.
3. **Uso com pergunta.** É o padrão. O pedido passa pelo portão, com os dados exatos, e vai para a fila. "Executando" é gravado antes da chamada.
4. **Uso sem pergunta.** Só para ferramenta que o servidor declara de consulta, e só se o dono escolher. Roda durante a resposta do chat, fora de transação.
5. **Sem repetição.** O protocolo não tem como perguntar se um pedido chegou. Se a confirmação se perder, o uso termina "Sem confirmação". Só há nova tentativa quando é certo que nada foi feito.
6. **Endereço.** O nome é resolvido uma vez, todos os endereços são conferidos e a conexão vai para o endereço conferido. Redirecionamento não é seguido.

## Reuniões

1. **Preparação.** É calculada ao abrir a tela, por regras e sem IA: reuniões, decisões, pendências, dúvidas, arquivos e itens do GitHub ligados por palavras em comum com o assunto, no mesmo contexto. Nada é guardado, então uma exclusão some dali na hora.
2. **Transcrição.** O texto importado vira uma lista numerada de falas. Exige a declaração de autorização.
3. **Leitura pela IA.** O `worker` manda as falas em lotes de até cerca de 12 mil letras, com seis falas repetidas entre um lote e outro. Cada lote é gravado antes do seguinte. Se o processo cair, uma varredura retoma do último lote gravado.
4. **Conferência.** O servidor só aceita um item se o trecho citado existir nas falas indicadas. O responsável precisa ter sido citado ali ou ter assumido ao falar. O prazo é calculado pelo servidor (`meetings/deadlines.py`), e o que for ambíguo fica sem data.
5. **Revisão.** O dono altera o que quiser e aprova a versão que leu. Se ela mudou em outra janela, a aprovação é recusada.
6. **Depois da aprovação.** Tarefas, memórias, Arquivos e Notion são pedidos separados. O Notion passa pelo portão, com o texto exato.

O monitoramento avisa uma vez quando uma reunião das próximas 24 horas tem pendência ligada a ela, e propõe um horário livre para preparar. O resumo do dia leva à preparação.

## Código

1. **Cópia.** Os arquivos vêm do GitHub, no commit do ramo principal, ou de um .zip. Ficam em `coding_workspace` e nunca mudam. O que a IA propõe fica à parte, então o original e a diferença estão sempre disponíveis.
2. **Análise.** Os testes rodam na cópia intacta. A IA recebe o problema e o código, sem ferramentas, e devolve um plano. O trabalho para e espera o dono.
3. **Edição.** Com a autorização, a IA devolve trocas de texto, conferidas uma a uma pelo servidor (`coding/project.py`). Os mesmos testes rodam sem e com a correção. Se algo falha, o resultado volta à IA, em até três rodadas.
4. **Resultado.** Sai de uma comparação em código (`coding/checks.py`), nunca da opinião da IA.
5. **Envio.** O ramo e o pull request são ferramentas externas do portão, com aprovação sempre. A fila é a mesma de `github`. O ramo é conferido pelo nome e pelo conteúdo, e o pull request pela marca, antes de qualquer repetição.

Cada etapa é gravada antes da seguinte. Se o processo cair, uma varredura a cada minuto retoma a que estava em curso.

O `runner` recebe os arquivos em `POST /test`, grava em uma pasta temporária e a monta só para leitura no Python em WebAssembly. A pasta some ao fim.

## Aplicativo

1. **Entrada.** Senha e código criam uma sessão igual à da web. O código da sessão vai no cabeçalho `X-Session-Token`, e `AppAuthentication` a põe na requisição: permissões, isolamento e auditoria não mudam.
2. **Leitura.** `app/lib/state.dart` guarda a última resposta de cada endereço. Sem rede, a tela mostra a cópia e a hora dela.
3. **Fila.** Criar e concluir tarefa grava primeiro no aparelho e depois envia, em ordem. O `client_id` torna a criação repetível. Na conclusão, o servidor compara `seen` com a versão atual; se a confirmação se perdeu, o aplicativo relê a tarefa antes de falar em conflito.
4. **Saída.** Sessão encerrada, em qualquer lado, apaga cópias e fila.

## Agendador

Roda dentro do `worker`, com a agenda na memória (`config/beat.py`). A cada minuto ele marca que está vivo. Sem essa marca por três minutos, em duas conferências seguidas, o `worker` termina o que está fazendo e encerra, e o Docker sobe os dois de novo.

## Notion

Segue o mesmo desenho: uma rodada por minuto no `worker`, com trava, sem chamada dentro de transação e com fila para o que foi aprovado. O que muda:

1. **Entradas.** O dono escolhe páginas ou bases de entrada, cada uma com um contexto. O que está dentro delas entra junto. A busca do Notion não é usada para listar, porque a documentação avisa que ela não garante trazer tudo.
2. **Leitura.** Uma página por vez, a cada 30 minutos. O texto só é pedido de novo quando a data da última mudança anda. As linhas de uma base são conferidas em lote. A situação de cada página fica no banco, então uma árvore grande atravessa várias rodadas sem recomeçar.
3. **Subpáginas.** Elas vêm como marcas no texto. Antes de aceitar uma, o Dephus confere no Notion quem é a página de cima. Um texto que imite a marca não traz conteúdo de outro lugar para o contexto.
4. **Onde fica.** Cada página vira uma cópia em `knowledge`, sem as etiquetas e os endereços de anexos. Leitura isolada, trechos, vetores, limite de espaço, busca e uso no chat são os mesmos dos arquivos.
5. **Envios.** A página criada termina com uma referência. Sem confirmação, ela é procurada duas vezes no destino antes de qualquer repetição.

## Ainda fora

Hermes Agent, se usado, será um executor isolado e opcional na Fase 2.
