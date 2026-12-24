# Telegram

Avisos, aprovações, conversa e parada geral pelo celular. Testado só com um Telegram fictício: nenhuma conta ou bot real foi usado até aqui.

## Conectar

Pré-requisito: Dephus rodando, com o serviço `telegram` de pé.

1. No Telegram, abra o [@BotFather](https://t.me/BotFather), envie `/newbot` e siga as perguntas. Crie um bot só para o Dephus. Dois programas não conseguem ler o mesmo bot.
2. No BotFather, envie `/setjoingroups` e desligue a entrada em grupos.
3. No painel, abra **Telegram**, cole o token e confirme o segundo fator.
4. Quando a situação mudar para "Configurado", clique em **Gerar código** e abra o link no celular. O código vale dez minutos e uma vez.
5. Escolha o que cada contexto envia.

Nunca envie o token por chat ou e-mail: quem o tem controla o bot. Se ele vazar, gere outro no BotFather com `/token` e grave o novo no painel.

## O que cada contexto envia

| Permissão | Começa | Efeito |
| --- | --- | --- |
| Avisar | ligada | "Novo aviso do Dephus", sem conteúdo |
| Mostrar o texto | desligada | a mensagem ganha o botão Ver |
| Conversar | desligada | perguntas e respostas passam pelo Telegram |

Contexto que exige autorização formal, como o Profissional, fica bloqueado: nem o aviso sem conteúdo sai. Só muda com a referência da autorização registrada em **Contextos** e, depois, com cada permissão ligada pelo dono na tela Telegram.

O conteúdo nunca vem na mensagem nova. Ele entra por edição, depois do toque em Ver ou quando a resposta fica pronta, e uma edição não gera notificação. Assim nada particular aparece na tela bloqueada.

## Comandos

| Comando | Efeito |
| --- | --- |
| texto livre | pergunta ao Dephus, no contexto escolhido |
| `/resumo` | resumo de hoje, só dos contextos com texto liberado |
| `/pendentes` | ações que aguardam sua decisão |
| `/contexto` | troca o contexto da conversa |
| `/nova` | começa outra conversa |
| `/parar` | parada geral, na hora. Retomar só no painel, com segundo fator |

A mesma conversa aparece no Chat do painel.

## Aprovar pelo celular

Nasce desligado. Recusar funciona sempre. Para aprovar, ligue a opção na tela, com segundo fator. O pedido mostra o que será feito, o impacto e a validade. A aprovação vale para aquela versão exata, uma vez. O que não pode ser desfeito, ou não coube na mensagem, continua só no painel.

## Quando algo falha

| Situação na tela | O que houve | O que fazer |
| --- | --- | --- |
| Com problema | o serviço parou ou o Telegram não responde | espere alguns minutos e veja `docker compose logs telegram` |
| Suspenso | outro sistema usa o mesmo bot | crie um bot próprio, ou desligue o outro e clique em Tentar de novo |
| Desconectado | o Telegram recusou o token, ou você desconectou | grave um token válido |
| Envio "Sem confirmação" | a conexão caiu durante o envio | abra o painel. O Telegram não oferece chave de repetição, então o Dephus não envia de novo |

## Testar sem conta real

Com `DEPHUS_SIMULATED_AI=true`, nada sai para o Telegram, nem com um token real. O comando abaixo faz o papel do celular:

```bash
docker compose exec backend python manage.py telegram_simulado enviar "/start CODIGO"
docker compose exec backend python manage.py telegram_simulado tocar "Ver"
docker compose exec backend python manage.py telegram_simulado mensagens
docker compose exec backend python manage.py telegram_simulado falhar 502
```

## Regras oficiais em que isto se apoia

Consultadas em 24/12/2026: [Bot API](https://core.telegram.org/bots/api), [perguntas frequentes](https://core.telegram.org/bots/faq) e [privacidade](https://telegram.org/privacy).

- A leitura usa `getUpdates` com espera longa, que não funciona se houver um webhook. O Telegram guarda mensagens não lidas por até 24 horas.
- Cerca de uma mensagem por segundo em cada conversa. Acima disso, erro 429 com o tempo de espera, que o Dephus respeita.
- Conversas com bots não têm criptografia de ponta a ponta. Ficam nos servidores do Telegram.

## Ainda não verificado

Comportamento com um bot e um celular reais, inclusive a ausência de notificação nas edições em cada sistema.
