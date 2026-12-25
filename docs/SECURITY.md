# Segurança

## Controles em vigor

- **Acesso:** conta única criada no terminal, senha mínima de 14 caracteres com Argon2, segundo fator obrigatório, limite de tentativas.
- **Cadastro do segundo fator:** exige a senha de novo. A confirmação de uma sessão não promove outra.
- **Ações sensíveis:** mudar regra de contexto pede o código novamente se a última confirmação tiver mais de cinco minutos.
- **Dados:** isolamento no banco (ver [DATABASE](DATABASE.md)). IA externa nasce bloqueada em todos os contextos. Profissional exige a referência da autorização formal.
- **IA:** o gateway é o único caminho até um provedor e confere a regra do contexto a cada tentativa, inclusive na troca de modelo. As chaves são cifradas e nunca voltam pela API. Cada etapa de uma resposta confere a regra de novo.
- **Ferramentas no chat:** desligadas até o dono ligar em cada contexto, com segundo fator. Consultas leem só o contexto da conversa, também no banco. O que altera algo vira proposta e sempre espera aprovação, mesmo com autorização permanente. A parada geral e a chave valem no meio de uma resposta.
- **Skills:** scripts rodam em WebAssembly, em um serviço sem internet, banco ou segredos, com limites de cálculo, memória e tempo. Recebem só a entrada e os dados das permissões. Versão sem todos os testes aprovados não pode ser ativada, e ativar pede o segundo fator. Um pacote importado passa pelo mesmo caminho e nunca chega ligado.
- **Memória:** só o que o dono confirma é usado, e apenas no contexto em que nasceu. A auditoria registra o identificador da memória, nunca o texto.
- **Arquivos:** abertos em um serviço sem internet, sem banco e sem segredos, em processo descartável com limites. O nome e o texto nunca vão para a auditoria ou os logs. O texto de um arquivo chega ao modelo como dado. O download sai sempre como anexo.
- **Ações autônomas:** um portão único, em código, decide o que pode rodar. A aprovação vale uma vez, expira em 48 horas e só serve para os argumentos exibidos. Ação destrutiva sempre pede aprovação e segundo fator recente. O modelo de IA não participa.
- **Automações:** nascem desligadas e só usam ações de uma lista fechada, sem comando, código ou endereço externo. Cada uma lê apenas o próprio contexto. Tarefas propostas passam pelo portão. A IA só escreve rascunhos, que não são salvos nem ligados sem o dono.
- **Telegram:** uma única conta, vinculada por código de uso único com 192 bits e dez minutos de validade. O token é cifrado e não volta pela API nem vai para log. Cada contexto escolhe o que envia, e o que exige autorização formal não envia nada. Mensagens novas não têm conteúdo. Aprovar pelo celular nasce desligado. Ver [TELEGRAM](TELEGRAM.md).
- **GitHub:** só aceita token restrito, cifrado, que não volta pela API nem vai para log. Cada repositório pertence a um contexto, e o que exige autorização formal não entra. A escrita nasce desligada, passa sempre por aprovação no painel e mostra se o repositório é público. Desconectar apaga a cópia e o que derivou dela. Ver [GITHUB](GITHUB.md).
- **Google Agenda:** usa a chave de uma conta de serviço, que só alcança os calendários compartilhados com ela. A chave é cifrada, não volta pela API nem vai para log, e os endereços que vêm no arquivo são ignorados. Descrição e convidados não são lidos. Contexto que exige autorização formal não recebe calendário. Criar compromisso passa sempre por aprovação e nunca convida ninguém. Ver [GOOGLE-AGENDA](GOOGLE-AGENDA.md).
- **Voz:** a transcrição é feita no servidor, em um serviço sem internet. O áudio só é guardado se o dono pedir, cifrado e com prazo. O que foi dito nunca vai para log nem para a auditoria. O microfone só é liberado para o próprio endereço do painel.
- **Notificações no celular:** levam só a quantidade de avisos. A chave do Firebase é cifrada, não volta pela API nem vai para log. Cada aparelho está ligado a uma sessão, conferida a cada envio. A permissão pedida ao Google é só a de enviar mensagens. A chave gerada no console do Firebase dá acesso mais amplo ao projeto: use um projeto só para o Dephus e apague o arquivo do computador.
- **Anexos do chat:** só arquivo do mesmo contexto, pronto e com "Usar no chat" marcado. A conferência se repete a cada pergunta: excluir ou desmarcar o arquivo tira o anexo das próximas. Chega ao modelo como dado.
- **Notion:** só aceita o token de uma conexão interna, que alcança apenas as páginas liberadas para ela. O pessoal é recusado. O token é cifrado e não volta pela API nem vai para log. Pessoas, e-mails, telefones e endereços de anexos não são guardados. Contexto que exige autorização formal não recebe página. Criar página passa sempre por aprovação, e o texto enviado não menciona ninguém nem carrega imagem de fora. Ver [NOTION](NOTION.md).
- **Servidores MCP:** cada um pertence a um contexto e só recebe o que foi aprovado. Toda ferramenta nasce desligada e para sozinha se a definição mudar. O que o servidor diz sobre si não libera nada, só pode restringir. Caracteres invisíveis são retirados das descrições, e parâmetros que os tragam impedem o uso. Só https e endereços da internet; servidor da própria rede precisa estar em `DEPHUS_MCP_PRIVATE_HOSTS`. O Dephus não roda servidores MCP por comando e não oferece a eles arquivos, modelo nem perguntas ao dono. Ver [MCP](MCP.md).
- **Reuniões:** a transcrição só entra com a declaração de que há autorização e de que os participantes sabem do registro, e a data fica gravada. Ela é texto de terceiros: uma ordem dita na reunião pode, no máximo, virar um item para revisão. A IA não recebe ferramentas nessa leitura. Nada é criado, guardado ou enviado antes da aprovação da ata e de um pedido para cada coisa. A trilha de auditoria não recebe falas nem itens. Ver [Reuniões](REUNIOES.md).
- **Código:** análise, edição da cópia, envio do ramo e pull request são permissões separadas, e o Dephus não faz merge nem publica. O código copiado vai ao provedor de IA indicado na tela. Arquivos de segredo ficam de fora, e o valor de senha escrita no código vira um marcador (`core/source.py`), mas o filtro só reconhece nomes e formatos conhecidos. O texto da issue e do código é dado: a IA não recebe ferramentas, e o servidor recusa mudanças em CI, ganchos e segredos. Os testes rodam no `runner`, sem rede, segredos ou gravação. A trilha de auditoria não recebe código nem título. Ver [Código](CODIGO.md).
- **Parada geral:** um botão suspende automações, monitoramento, avisos, ações e sugestões de memória. Retomar pede o segundo fator.
- **Plano do ChatGPT:** o login confere assinatura, emissor, destinatário, validade e `nonce`. Os tokens ficam cifrados, nunca voltam pela API nem vão para log ou auditoria. O arquivo de conexão dá acesso ao plano até ser importado e apagado.
- **Aplicativo:** só aceita endereço `https`. O que fica no aparelho é cifrado pelo Android ou pelo iPhone, fora do backup do sistema, e é apagado ao sair ou quando a sessão termina. Contexto que espera autorização formal não fica gravado. Aprovações exigem o servidor respondendo.
- **Navegador:** cookies `HttpOnly` e `SameSite=Lax`, CSRF, política de conteúdo com nonce, proibição de uso em `iframe`.
- **Contêineres:** aplicação e telas sem root; backup com o usuário do dono da pasta. Os três sem capacidades do Linux e com disco somente leitura. Banco sem acesso à internet.
- **Segredos:** arquivos em `secrets/`, entregues só ao serviço que precisa deles. Não ficam em variáveis nem no repositório.

## Limites conhecidos

- **Aplicativo:** não tem bloqueio próprio por digital ou senha, e depende do bloqueio do celular. Se perder o aparelho, encerre a sessão dele em Sessões: a cópia é apagada quando ele voltar a ter rede. Uma tarefa escrita sem rede fica gravada até ser enviada, em qualquer contexto.
- Quem tem root na VPS lê tudo, inclusive a chave que cifra o TOTP. O isolamento não protege contra esse caso.
- Os arquivos em `secrets/` são legíveis dentro de uma pasta com permissão 700. Quem pertence ao grupo `docker` equivale a root.
- O campo de autorização do contexto Profissional registra o que o dono informa. O sistema não confere se o documento existe.
- A troca de senha feita pelo terminal não aparece na auditoria.
- O texto de contextos liberados vai para o provedor escolhido e segue as regras de retenção dele.
- A sugestão de memórias envia de novo a mensagem do dono e as memórias ativas ao provedor escolhido. O filtro de senhas e chaves procura padrões comuns e pode falhar: não escreva segredos no chat.
- Excluir uma memória não apaga o que foi dito nas conversas. Dentro da mesma conversa, o histórico continua sendo enviado ao modelo. Para remover tudo, exclua também a conversa. Backups antigos guardam o dado até vencerem.
- Trechos de arquivos com "Usar no chat" marcado vão para o provedor escolhido quando parecem ligados à pergunta. Às vezes vai um trecho sem relação. A resposta mostra quais foram. Para impedir, desmarque o arquivo.
- As buscas aprovadas saem para a Tavily. A tela pede para conferir nomes e dados internos, mas não os detecta: leia cada texto antes de aprovar.
- A pergunta e o escopo de uma pesquisa, e o texto das páginas, vão para o provedor de IA.
- Uma página pode mentir ou conter ordens para o modelo. Ela não consegue gerar buscas nem ações, mas pode influenciar a síntese. O trecho citado foi conferido na página, e isso não prova que esteja certo.
- A classificação de fonte primária é feita pela IA.
- Excluir um plano não apaga as tarefas e os compromissos criados a partir dele.
- Excluir um arquivo não apaga o que o modelo já escreveu a partir dele nas conversas, nem os backups antigos.
- Um arquivo pode conter ordens para enganar o modelo. Com as ferramentas ligadas, ele também pode levar o modelo a consultar outros dados do mesmo contexto, que vão ao provedor de IA já escolhido, ou a preparar uma proposta enganosa. Leia a proposta antes de aprovar. Só as propostas para o GitHub, o Google Agenda, o Notion e os servidores MCP podem levar algo para fora, e só depois da sua aprovação: confira o texto e quem tem acesso ao destino.
- Com **Permitir leitura do código** ligado, o chat pode abrir qualquer arquivo de texto do ramo principal daquele repositório, e o que ler vai para o provedor de IA. O filtro esconde arquivos de segredo e valores de senhas escritos no código, por nomes e padrões comuns, e pode falhar: não guarde segredo em repositório. Código guardado na tela Arquivos não passa por esse filtro.
- As instruções e a descrição de uma Skill ligada têm peso sobre o modelo. Leia o `SKILL.md` antes de ativar uma Skill feita por outra pessoa.
- Uma Skill com permissão pode devolver os dados que leu, e eles vão ao provedor de IA junto com a resposta.
- O Python das Skills é a versão 3.12.0, compilada pela VMware Labs e conferida por SHA-256. Falhas dela ficam contidas no isolamento, que depende do Wasmtime: mantenha-o atualizado.
- O `runner` atende um pedido por vez. Um script parado segura a fila por até 20 segundos, e os testes de um projeto, por até 60.
- Código testado pode forjar o próprio resultado. Por isso o envio mostra as diferenças inteiras e espera a sua leitura.
- Enviar um ramo pode disparar o GitHub Actions do repositório, com as permissões dele. O envio nasce desligado em cada repositório.
- Páginas digitalizadas sem texto não são lidas. A tela avisa quantas são.
- O `reader` alcança o `backend` pela rede interna, onde todo dado exige a sessão com segundo fator.
- O teto usa os preços do catálogo. Se um provedor aumentar o preço, o catálogo precisa ser atualizado. Defina também um limite na conta do provedor.
- Se o `worker` cair no meio de uma chamada, a reserva máxima dela continua contando no mês.
- Lembretes de compromisso respeitam o silêncio e o limite diário de avisos. Um lembrete retido pode chegar depois da hora: a simulação mostra se isso aconteceria agora.
- O pedido de rascunho em texto livre vai para o provedor de IA escolhido e gera custo. Não exige aprovação além do clique.
- Com a parada geral ativa, nem aviso crítico é gerado. A tela mostra uma faixa enquanto ela durar.
- Conversas com bots do Telegram não têm criptografia de ponta a ponta e ficam nos servidores dele. Desconectar não apaga o que já foi enviado: apague a conversa no aplicativo.
- Quem estiver com o celular desbloqueado lê o que foi aberto, conversa, recusa e aciona a parada. Aprova só se a opção estiver ligada. Use a senha do próprio Telegram.
- Um aviso que não teve confirmação de envio não é repetido. Ele continua no painel.
- Sem o Telegram conectado, os avisos só aparecem no painel aberto.
- Títulos de issues e pull requests são escritos por outras pessoas. No chat, vão ao provedor de IA do contexto e podem tentar enganá-lo.
- Desconectar o GitHub não revoga o token lá, nem apaga o que já foi publicado ou escrito nas conversas. Apague o token no GitHub.
- A chave da conta de serviço do Google não vence sozinha. Quem a obtiver lê os calendários compartilhados até ela ser apagada no Google Cloud. Apague o arquivo baixado depois de conectar.
- Qualquer pessoa pode mandar um convite com um título enganoso. No chat, os títulos vão ao provedor de IA do contexto.
- O Dephus não confere a autorização para usar uma transcrição. A responsabilidade é de quem declara.
- As falas vão inteiras ao provedor de IA do contexto, com nomes e tudo o que foi dito. Se isso não puder acontecer, escreva a ata sem IA.
- A conferência garante que o trecho existe, não que a interpretação está certa. Um modelo pode chamar de decisão o que foi só proposta, ou deixar algo de fora.
- Uma ferramenta MCP em "Usar sem perguntar" recebe dados escolhidos pelo modelo. Um texto malicioso lido na mesma conversa pode induzi-lo a mandar ao servidor algo daquele contexto. Use esse modo só com servidor de confiança e em contexto sem dado sensível. O padrão é perguntar.
- Uma ferramenta MCP pode fazer diferente do que declara. A aprovação mostra o que sai daqui, não o que acontece do outro lado.
- Quem edita uma página do Notion acompanhada escreve no material que o chat consulta. Os trechos vão marcados como dados, mas isso não impede toda tentativa de enganar o modelo.
- Desconectar o Notion não apaga a conexão lá, nem as páginas criadas, nem o que o chat já escreveu com base nelas.
- Desconectar o Google Agenda não apaga a chave nem o compartilhamento lá, nem o que já foi criado ou escrito nas conversas e no histórico das automações.
- O monitoramento roda no próprio servidor: se ele cair inteiro, ninguém avisa. Use também um monitor externo.
- Não há aviso por e-mail de novo acesso. Consulte a tela de auditoria.
- Imagens de terceiros são fixadas por versão principal, não por hash.

## Recuperar o acesso

Exige terminal na VPS.

Senha esquecida (encerra as sessões abertas):

```bash
docker compose exec backend python manage.py changepassword voce@exemplo.com
```

Celular perdido: use um código de recuperação. Sem códigos, remova o segundo fator e cadastre outro no próximo login:

```bash
docker compose exec backend python manage.py reset_second_factor voce@exemplo.com
```

## Trocar a chave de cifragem

`secrets/encryption_keys` aceita várias chaves separadas por vírgula. A primeira cifra e todas decifram. Coloque a nova na frente, reinicie `backend` e mantenha a antiga enquanto houver dado cifrado com ela. Não há comando para recifrar em lote: refazer o cadastro do segundo fator renova o único dado cifrado de hoje.
