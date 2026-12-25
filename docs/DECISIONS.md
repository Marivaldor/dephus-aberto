# Decisões

| Data | Decisão | Motivo |
| --- | --- | --- |
| 23/12/2026 | Núcleo próprio; Hermes Agent só como executor isolado e opcional | manter memória, permissões e auditoria sob controle próprio |
| 23/12/2026 | Monólito modular em Django | uma pessoa mantém; menos peças para operar |
| 23/12/2026 | Isolamento de contextos no PostgreSQL, não só no código | um filtro esquecido não vaza dado entre contextos |
| 23/12/2026 | Conta única, criada no terminal | não há motivo para cadastro público |
| 23/12/2026 | Sem Django admin | contornaria o segundo fator e o isolamento |
| 23/12/2026 | Sessão por cookie, mesma origem | dispensa guardar token no navegador e configurar CORS |
| 23/12/2026 | Celery entra na 1.2; Channels não | a resposta só vai do servidor para a tela, e Server-Sent Events já retomam sozinhos após queda. Channels volta à pauta se a voz exigir tráfego nos dois sentidos |
| 23/12/2026 | Teto inicial de US$ 20 por mês, com limites por agente e tarefa | controle de custo |
| 23/12/2026 | Acesso inicial por VPN, com HTTPS; publicação depois | nenhum serviço interno exposto |
| 23/12/2026 | Backup com OpenSSL (CMS) e chave pública | já vem na imagem do PostgreSQL; a VPS não lê os próprios backups |
| 23/12/2026 | Pydantic AI em um gateway próprio, sem LiteLLM (entrega 1.2) | menos um serviço e controle direto de custo e bloqueio |
| 23/12/2026 | Memória sugerida só vale após confirmação do dono; busca textual no PostgreSQL antes de vetores (entrega 1.3) | evita fato errado virando verdade; nenhum serviço ou custo a mais |
| 23/12/2026 | Decisões do monitoramento por regras fixas, sem IA (entrega 1.4) | previsível, sem custo e fácil de explicar |
| 23/12/2026 | Agendador dentro do `worker`, em vez de serviço separado | poupa cerca de 200 MB; a contrapartida é manter uma só instância do `worker` |
| 23/12/2026 | Ações desta fase só alteram o banco | a mesma transação garante execução única |
| 23/12/2026 | A parada geral suspende também o monitoramento | regra simples de entender: nada autônomo acontece |
| 23/12/2026 | ChatGPT por login oficial como reserva, só com o código aberto | é a condição da OpenAI para uso sem pedido de acesso |
| 23/12/2026 | Teto atingido também aciona o reserva | um reserva sem custo em dólares, como o plano, mantém o chat funcionando |
| 23/12/2026 | Código aberto com licença AGPL-3.0 | mantém abertas também as versões modificadas |
| 23/12/2026 | PWA primeiro, Flutter na Fase 4; Telegram antes de WhatsApp | utilidade mais cedo, com menos custo |
| 23/12/2026 | Contextos novos nascem no nível 1, Assistente | o plano pede começar no nível 1; ações preparadas exigem subir para Copiloto |
| 23/12/2026 | Agenda própria antes de calendários externos | o resumo do dia funciona e é testado sem conectar contas reais |
| 23/12/2026 | Resumo do dia por regras fixas, sem IA | sem custo, previsível e válido também em contextos sem IA liberada |
| 23/12/2026 | Só o resumo de hoje fica guardado | é um retrato de dados que já existem; menos cópias de informação pessoal |
| 24/12/2026 | Modelo de busca local (`multilingual-e5-small`), e não por API | arquivos não saem do servidor para serem indexados, sem custo por uso, e vale também em contextos sem IA externa. Custa cerca de 300 MB de memória |
| 24/12/2026 | Serviço `reader` separado | abrir arquivo de terceiros é a parte mais arriscada: fica sem internet, banco e segredos |
| 24/12/2026 | Originais no PostgreSQL, e não em pasta ou S3 | isolamento, exclusão e backup em um só lugar. Rever se passar de alguns GB |
| 24/12/2026 | Comparação exata de vetores, sem índice HNSW | o volume é pequeno, e o índice aproximado pode perder resultados quando o isolamento esconde linhas |
| 24/12/2026 | Descontar a média de frases comuns dos vetores | sem isso, o modelo dá notas quase iguais a trechos certos e errados |
| 24/12/2026 | Automações com gatilhos, condições e ações de listas fechadas, em JSON conferido pelo código | cobre os modelos previstos sem abrir espaço para comando ou código livre |
| 24/12/2026 | Efeitos e registro da execução na mesma transação, com chave única por fato | garante execução única sem fila própria. Vale enquanto as ações só alterarem o banco |
| 24/12/2026 | Só o último horário perdido é executado, com até 6 horas de atraso | evita uma rajada de execuções antigas quando o servidor volta |
| 24/12/2026 | Resumo do dia e alerta de disco continuam onde estavam, e as automações se ligam a eles | um só lugar decide cada aviso, sem duplicar |
| 24/12/2026 | Editor em formulário (Quando, Se, Então), e não em diagrama | funciona no celular e basta para fluxos de um caminho. Rever se surgirem ramificações |
| 24/12/2026 | Scripts de Skills em Python compilado para WebAssembly (Wasmtime), e não em contêiner por execução | contêiner por execução exigiria dar ao Dephus o acesso ao Docker, que equivale a root. Aqui o script nasce sem nenhuma permissão. O custo: só a biblioteca padrão e cálculo mais lento |
| 24/12/2026 | Python 3.12.0 da VMware Labs, fixado por SHA-256 | é o único pacote completo em um só arquivo, em canal público e sem extensões de rede. Rever quando houver compilação oficial |
| 24/12/2026 | Proposta feita pelo modelo sempre espera aprovação, mesmo com autorização permanente | os argumentos podem vir de um texto malicioso. A autorização permanente vale para regras fixas |
| 24/12/2026 | Ferramentas no chat desligadas por padrão, por contexto | tarefas e agenda passam a ir ao provedor de IA. É uma escolha do dono |
| 24/12/2026 | Com ferramentas, a DeepSeek responde sem o modo de raciocínio | a API exige devolver o raciocínio de toda a conversa, que o Dephus não guarda. Rever se a qualidade cair |
| 25/12/2026 | OpenCode Go no lugar do OpenCode Zen, com ferramentas | pedido do dono. O plano é voltado a agentes de código: o Dephus se identifica pelo próprio nome e depende de um reserva se for limitado |
| 24/12/2026 | Tavily como serviço de busca | busca e devolve o texto das páginas, com cota grátis. O servidor não precisa abrir endereços externos, o que elimina uma classe de ataque |
| 24/12/2026 | O dono aprova o texto de cada busca, e o modelo não cria outras depois | é a única barreira que não depende do modelo para impedir a saída de dados privados. O custo: uma pesquisa não se aprofunda sozinha |
| 24/12/2026 | Pesquisa em passos curtos, um por tarefa da fila | uma queda perde no máximo uma chamada, e pausa e cancelamento têm resposta rápida |
| 24/12/2026 | Previsão de atraso e blocos de trabalho sem IA | a conta precisa ser conferível e igual a cada vez |
| 24/12/2026 | A central de operação lê as tabelas de origem, sem tabela própria | uma cópia do estado poderia divergir entre telas |
| 24/12/2026 | Atualização da Operação e das pesquisas por consulta periódica | basta para um usuário. Rever com multiagentes na Fase 5 |
| 24/12/2026 | PDF pela impressão do navegador | dispensa um gerador de PDF no servidor |
| 24/12/2026 | Skill sem dependências externas | instalar pacotes traria código de terceiros e internet para o executor |
| 24/12/2026 | Telegram por leitura contínua, e não por webhook | o webhook exigiria uma porta aberta na internet, e o acesso é só por VPN |
| 24/12/2026 | Leitura do Telegram em serviço próprio | no `worker`, a espera ocuparia uma das duas vagas da fila. Custa cerca de 115 MB |
| 24/12/2026 | Mensagem nova sem conteúdo, com texto só por edição | o texto não aparece na tela bloqueada. O custo é um toque a mais |
| 24/12/2026 | Bot com webhook ou leitor ativo é recusado, sem desligar o outro | pode atender outro sistema, que precisa continuar funcionando |
| 24/12/2026 | Aprovar pelo Telegram nasce desligado | o celular desbloqueado não tem segundo fator |
| 24/12/2026 | GitHub por token restrito, e não por aplicativo OAuth | dá acesso só aos repositórios escolhidos, com prazo, sem endereço público de retorno |
| 24/12/2026 | Leitura periódica do GitHub, e não por webhook | o webhook exigiria uma porta aberta na internet. O custo é um atraso de até cinco minutos |
| 24/12/2026 | Cópia local só com títulos | reduz o que pode vazar. O texto fica no GitHub, a um clique |
| 24/12/2026 | Testes lidos pelo Actions, e não pela API de Checks | a documentação informa que o token restrito não alcança Checks. Outros serviços de teste ficam de fora |
| 24/12/2026 | Repetir um envio só depois de duas buscas pela marca | o GitHub não oferece chave de repetição |
| 24/12/2026 | Ação externa nunca tem autorização permanente | o que é publicado não volta atrás |
| 24/12/2026 | Google Agenda antes de Outlook | o Outlook corporativo depende de autorização da empresa. O Google atende ao contexto pessoal |
| 24/12/2026 | Conta de serviço, e não login com a conta Google | alcança só os calendários compartilhados com ela, sem endereço público de retorno. O login daria acesso a todos. O custo é uma chave que não vence sozinha |
| 24/12/2026 | Compromissos externos na mesma tabela da agenda | tudo o que já lia a agenda passa a vê-los. Editar continua só na origem |
| 24/12/2026 | Só criar no Google, sem mudar nem cancelar | é o que tem repetição segura e menor dano. O resto pode vir depois do uso real |
| 24/12/2026 | Conflito entre contextos só no resumo do dia | o monitoramento lê um contexto de cada vez, também no banco |
| 24/12/2026 | Conexão interna do Notion, e não token pessoal ou login | alcança só as páginas liberadas. O token pessoal age como o dono e alcança tudo |
| 24/12/2026 | Páginas do Notion guardadas como arquivos | busca, citações, limite de espaço e uso no chat já existiam. Outra fonte de textos pode usar o mesmo caminho |
| 24/12/2026 | Texto do Notion pela leitura em Markdown | uma chamada traz a página inteira. Montar bloco a bloco pediria muitas, e o limite é de 180 por minuto nos planos menores |
| 24/12/2026 | Versão 2026-03-11 da API do Notion | é a indicada como atual na referência. O formato do Markdown já é o da seguinte, então a mudança será pequena |
| 24/12/2026 | Só criar páginas, sem mudar nem apagar | é o que causa menor dano. O resto pode vir depois do uso real |
| 24/12/2026 | Agenda do `worker` na memória, com vigia | em um teste de queda, o arquivo da agenda falhou (`locking protocol`) e tudo o que é periódico parou com o serviço ainda saudável. O arquivo já se perdia a cada troca do serviço |
| 24/12/2026 | Cliente MCP próprio, com o pacote oficial só nos testes | o oficial traz servidor web e outras dependências. Só ferramentas por HTTP são necessárias, e o servidor oficial confere o cliente a cada teste |
| 24/12/2026 | Só servidores MCP por HTTP | os iniciados por comando rodariam código de terceiros ao lado das credenciais do `worker` |
| 24/12/2026 | Perguntar a cada uso como padrão no MCP | todo uso envia dados para fora. "Usar sem perguntar" é escolha do dono, por ferramenta, e só para consulta |
| 24/12/2026 | Uso de MCP sem confirmação não se repete | o protocolo não descreve uma chave contra repetição nem um modo de perguntar se o pedido chegou |
| 24/12/2026 | Token fixo no MCP, sem OAuth por enquanto | OAuth pede um endereço de retorno e cadastro em cada serviço. Entra quando houver um servidor real que o exija |
| 24/12/2026 | Item da ata só entra com trecho conferido pelo servidor | o modelo pode inventar. Sem trecho igual nas falas, o item é descartado |
| 24/12/2026 | Prazo falado vira data por regra, não pela IA | cálculo de data por modelo erra. "Sexta que vem" é ambíguo e fica sem data |
| 24/12/2026 | Preparação da reunião sem IA e sem cópia guardada | não custa nada, não manda dados para fora e respeita exclusões na hora |
| 24/12/2026 | Só transcrição em texto; áudio fica para a F07 | transcrever voz pede um modelo próprio, que o Modo Voz também vai usar |
| 24/12/2026 | Aprovar a ata não cria nada | tarefas, memórias, Arquivos e Notion são pedidos separados, para o dono escolher item a item |
| 24/12/2026 | Corrigir código em uma cópia no banco, nunca no original | preserva o trabalho local e permite comparar e desfazer sempre |
| 24/12/2026 | Testes de projeto em WebAssembly, só com a biblioteca padrão | rodar com dependências pediria rede e contêineres com mais acesso. O que não roda aparece como não conferido |
| 24/12/2026 | Resultado da correção calculado por comparação, não pela IA | só é "corrigida" se um teste falhava antes e passa depois, sem piorar outro |
| 24/12/2026 | Envio de código é permissão própria, com um ramo novo por versão | quem deixa comentar não deixa, com isso, enviar código. Um ramo enviado nunca é reescrito |
| 24/12/2026 | Merge e publicação fora do Dephus | são os passos de maior risco, e o GitHub já os faz com as proteções do repositório |
| 24/12/2026 | O aplicativo usa a sessão da web, com o código em um cabeçalho | uma só regra de segundo fator, uma só lista de sessões e um só lugar para encerrar |
| 24/12/2026 | Sem rede, só tarefas entram na fila; aprovações nunca | uma aprovação atrasada pode valer para algo que já mudou |
| 24/12/2026 | Cópia no aparelho em armazenamento cifrado do sistema, sem banco local | o volume é pequeno, e sair apaga tudo de uma vez. Rever se o chat sem rede crescer |
| 24/12/2026 | Instalador Android fora da loja, feito pela integração contínua | uso pessoal, sem conta paga. No iPhone a conta de desenvolvedor da Apple é obrigatória |
| 24/12/2026 | Gemini como modelo principal, no lugar da DeepSeek, por escolha do dono | Helium sugerido, e Flash-Lite como opção barata. A DeepSeek segue no catálogo. Rever o custo depois de um mês de uso |
| 24/12/2026 | Pedidos ao Gemini com registro desligado, sem gravação no cache e com raciocínio baixo | privacidade e custo previsível. O começo do prompt muda a cada pergunta, então o cache pouco ajudaria. Rever se a qualidade cair |
| 25/12/2026 | Rascunho do chat só sai quando o dono toca em Enviar, mesmo com a rede de volta | cada pergunta gasta dinheiro e pode gerar propostas. O assunto pode ter mudado |
| 25/12/2026 | Anexo é um arquivo comum do contexto, ligado à pergunta | reaproveita leitura isolada, limite de espaço, exclusão e citações. O custo: ele também entra na busca do contexto |
| 25/12/2026 | Exibição própria do Markdown no aplicativo, sobre o pacote `markdown` | o pacote de tela do Flutter foi encerrado, e assim nenhuma imagem é carregada nem link esconde o destino |
| 25/12/2026 | Notificação pelo Firebase, com o projeto do próprio dono, informado pelo servidor ao aplicativo | gratuito e sem outro aplicativo no celular. O instalador continua igual para todos. O custo: o Google sabe que um aviso chegou e quando. Escolhido pelo dono |
| 25/12/2026 | A notificação leva só a quantidade | não expõe o assunto na tela bloqueada nem ao Google |
| 25/12/2026 | Destino pelo código de instalação (`fid`), e não pelo `token` | o Firebase descontinuou o `token` |
| 25/12/2026 | Instalador e emulador em um fluxo separado, que só roda quando `app/` muda ou a pedido | são a parte mais demorada, e em repositório privado gastam a cota do GitHub, que bloqueou as execuções por pagamento ou limite de gasto |
| 25/12/2026 | Transcrição no próprio servidor, com Whisper small | o áudio não sai, não tem custo por uso, e errou menos da metade do que o modelo base. Medições em VOZ.md |
| 25/12/2026 | Um processo por ditado, que termina em seguida | o modelo carrega em um segundo. Parado, o serviço usa 27 MB em vez de cerca de 800 MB |
| 25/12/2026 | Leitura pela voz do navegador, só as instaladas por padrão | sem custo. As vozes on-line mandam o texto para fora, então dependem do dono |
| 25/12/2026 | O servidor decide se um pedido de remarcação é ambíguo | o modelo de IA tende a preencher o que falta. Só vale o horário que o dono escreveu |
| 25/12/2026 | Leitura do código pelo chat é uma permissão por repositório, e o código não é copiado | acompanhar títulos não autoriza mandar o código à IA. Ler na hora traz a versão atual e não cria outra cópia. O custo: algumas chamadas ao GitHub por pergunta |
| 25/12/2026 | Senha escrita no código vira marcador, em vez de tirar o arquivo inteiro | é justamente o arquivo que o dono quer corrigir. A IA aponta o problema sem ver o valor, e o servidor o devolve só no arquivo de origem |
| 25/12/2026 | Personagem próprio, feito da letra D deitada, no alto das telas | o dono pediu algo parecido com o Muse, da Meta. A ideia do avatar que mostra o que faz foi aproveitada, sem copiar marca nem personagem |
| 25/12/2026 | Avatar desenhado em código nos dois lados, sem imagem nem biblioteca de animação | leve, funciona sem rede e muda de cor na hora. O custo: `avatar.tsx` e `avatar.dart` precisam mudar juntos |
| 25/12/2026 | O visual fica no servidor, por dono, e não por contexto | é uma preferência só, igual na web e no celular |

## Diferenças em relação ao plano original

| Preferência | Hoje | Motivo e quando rever |
| --- | --- | --- |
| Channels e WebSockets | Server-Sent Events | o chat só precisa do servidor para a tela. Rever na voz (F07) |
| Agendador em processo separado | dentro do `worker`, que tem uma só instância | poupa cerca de 200 MB. Separar quando houver um segundo `worker` |
| Busca por significado nas memórias | só busca textual | a base ficou pronta na 2.1. Ligar quando houver volume que justifique |
| MCP dentro das Skills | Skills só leem tarefas e agenda do contexto | uma Skill não alcança servidores MCP: quem usa ferramenta externa é o chat, com o portão |
| shadcn/ui | componentes próprios em Tailwind | poucas peças. Rever quando a tela pedir componentes complexos |
