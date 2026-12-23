# Segurança

## Controles em vigor

- **Acesso:** conta única criada no terminal, senha mínima de 14 caracteres com Argon2, segundo fator obrigatório, limite de tentativas.
- **Cadastro do segundo fator:** exige a senha de novo. A confirmação de uma sessão não promove outra.
- **Ações sensíveis:** mudar regra de contexto pede o código novamente se a última confirmação tiver mais de cinco minutos.
- **Dados:** isolamento no banco (ver [DATABASE](DATABASE.md)). IA externa nasce bloqueada em todos os contextos. Profissional exige a referência da autorização formal.
- **IA:** o gateway é o único caminho até um provedor e confere a regra do contexto a cada tentativa, inclusive na troca de modelo. As chaves são cifradas e nunca voltam pela API. O modelo não tem ferramentas, então um texto malicioso colado no chat não executa nada.
- **Memória:** só o que o dono confirma é usado, e apenas no contexto em que nasceu. A auditoria registra o identificador da memória, nunca o texto.
- **Ações autônomas:** um portão único, em código, decide o que pode rodar. A aprovação vale uma vez, expira em 48 horas e só serve para os argumentos exibidos. Ação destrutiva sempre pede aprovação e segundo fator recente. O modelo de IA não participa.
- **Parada geral:** um botão suspende monitoramento, avisos, ações e sugestões de memória. Retomar pede o segundo fator.
- **Plano do ChatGPT:** o login confere assinatura, emissor, destinatário, validade e `nonce`. Os tokens ficam cifrados, nunca voltam pela API nem vão para log ou auditoria. O arquivo de conexão dá acesso ao plano até ser importado e apagado.
- **Navegador:** cookies `HttpOnly` e `SameSite=Lax`, CSRF, política de conteúdo com nonce, proibição de uso em `iframe`.
- **Contêineres:** aplicação e telas sem root; backup com o usuário do dono da pasta. Os três sem capacidades do Linux e com disco somente leitura. Banco sem acesso à internet.
- **Segredos:** arquivos em `secrets/`, entregues só ao serviço que precisa deles. Não ficam em variáveis nem no repositório.

## Limites conhecidos

- Quem tem root na VPS lê tudo, inclusive a chave que cifra o TOTP. O isolamento não protege contra esse caso.
- Os arquivos em `secrets/` são legíveis dentro de uma pasta com permissão 700. Quem pertence ao grupo `docker` equivale a root.
- O campo de autorização do contexto Profissional registra o que o dono informa. O sistema não confere se o documento existe.
- A troca de senha feita pelo terminal não aparece na auditoria.
- O texto de contextos liberados vai para o provedor escolhido e segue as regras de retenção dele.
- A sugestão de memórias envia de novo a mensagem do dono e as memórias ativas ao provedor escolhido. O filtro de senhas e chaves procura padrões comuns e pode falhar: não escreva segredos no chat.
- Excluir uma memória não apaga o que foi dito nas conversas. Dentro da mesma conversa, o histórico continua sendo enviado ao modelo. Para remover tudo, exclua também a conversa. Backups antigos guardam o dado até vencerem.
- O teto usa os preços do catálogo. Se um provedor aumentar o preço, o catálogo precisa ser atualizado. Defina também um limite na conta do provedor.
- Se o `worker` cair no meio de uma chamada, a reserva máxima dela continua contando no mês.
- Com a parada geral ativa, nem aviso crítico é gerado. A tela mostra uma faixa enquanto ela durar.
- Os avisos só aparecem no painel aberto. Ainda não há Telegram nem notificação no celular.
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
