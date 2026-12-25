# GitHub

Issues, pull requests e testes dos repositórios escolhidos, no painel, nos avisos, no resumo e no chat. Testado com um GitHub fictício. Com a conta real do dono, em 25/12/2026, foram usadas a conexão e a leitura do código pelo chat. Avisos, resumo, propostas e envios ainda não foram conferidos com conta real.

## Conectar

Pré-requisito: Dephus rodando, com o `worker` de pé.

1. No GitHub, abra a [criação de token restrito](https://github.com/settings/personal-access-tokens/new) (fine-grained).
2. Escolha uma validade, o dono dos repositórios e, em **Only select repositories**, só os que o Dephus vai acompanhar.
3. Dê as permissões da tabela abaixo e gere o token.
4. No painel, abra **GitHub**, cole o token e confirme o segundo fator.
5. Escolha cada repositório e o contexto a que ele pertence.

| Permissão do repositório | Nível | Para quê |
| --- | --- | --- |
| Metadata | leitura | nome e ramo principal. O GitHub marca sozinho |
| Issues | leitura | issues em aberto |
| Pull requests | leitura | revisões pedidas e situação |
| Actions | leitura | resultado dos testes |
| Issues | leitura e escrita | só se quiser que o Dephus crie issues e comente nelas |
| Pull requests | leitura e escrita | só se quiser comentar em pull requests sem dar escrita em Issues, ou abrir pull requests pela tela Código |
| Contents | leitura | só se quiser que o chat analise o código, ou corrigir pela tela Código |
| Contents | leitura e escrita | só se quiser enviar ramos pela tela Código |

Token clássico (`ghp_`) não é aceito, porque dá acesso a todos os repositórios da conta. Uma organização pode exigir aprovação do token: até lá, os repositórios dela não aparecem. Nunca envie o token por chat ou e-mail. Se ele vazar, apague-o em Settings, Developer settings, Personal access tokens, Fine-grained tokens.

## O que é lido e guardado

- A cada cinco minutos: issues e pull requests em aberto e a última execução de cada fluxo do GitHub Actions, no ramo principal e nos pull requests. **Atualizar agora** antecipa.
- Ficam guardados título, número, autor, etiquetas, datas e situação. O texto, os comentários e o código não são lidos para a cópia. O código só é lido quando você pede uma correção em [Código](CODIGO.md) ou pergunta no chat sobre um projeto liberado para isso. O texto de uma issue, só na correção.
- Cada repositório pertence a um só contexto. Contexto que exige autorização formal, como o Profissional, não recebe repositório sem a referência registrada. Se ela for retirada, a leitura para e os itens somem das telas.
- Limites: 20 repositórios, 500 issues e 500 pull requests em aberto por repositório. O que passar disso, ou o que o token não puder ler, aparece como aviso na tela.
- Revisão pedida a um time, e não a você, não é reconhecida.

## Onde aparece

| Lugar | O que mostra |
| --- | --- |
| Monitoramento e avisos | testes com falha, revisão pedida a você, issues atribuídas, pull requests seus parados e problema na conexão |
| Resumo do dia | seção Projetos no GitHub, com aviso se a cópia estiver velha |
| Automações | relatório Projetos no GitHub, duas medidas e o modelo Issues por prioridade |
| Chat | títulos, testes e, se liberado, o código, nos contextos com ferramentas ligadas |

A prioridade vem das etiquetas: `P0`, `P1`, `alta`, `high`, `urgente` e `critical` são alta; `P3`, `P4`, `baixa` e `low`, baixa.

## Analisar projetos no chat

1. No GitHub, o token precisa de **Contents**, em leitura. Dá para editar um token que já existe, sem gerar outro.
2. Em **Contextos**, ligue **Ferramentas no chat** no contexto do repositório.
3. Em **GitHub**, ligue **Permitir leitura do código** no repositório.
4. No chat desse contexto, pergunte, por exemplo: "Analise o projeto dono/nome e aponte os três maiores riscos, com o arquivo de cada um."

O chat vê a lista de arquivos e o README e escolhe o que abrir, sempre no ramo principal. São até 6 arquivos e 24 mil caracteres por consulta, com até 5 rodadas de consulta por resposta. Um projeto grande pede perguntas por parte. O que ele ler vai para o provedor de IA e conta no gasto. Nada do código fica guardado no registro da consulta, só os caminhos pedidos, mas o que a resposta citar fica na conversa.

Não são abertos: arquivos com cara de segredo (`.env`, chaves, credenciais), textos com algo parecido com uma chave, arquivos com mais de 200 mil bytes, atalhos e pastas como `node_modules`. O filtro procura padrões comuns e pode falhar.

Senha ou chave escrita no meio do código, como `SECRET_KEY = "..."`, `default="..."` ou `postgres://usuario:senha@servidor`, chega à IA como um marcador, `OCULTO_...`. A IA vê que existe um segredo ali, e não o valor. Isso vale desde a versão 0.21.2. O que uma conversa anterior já citou continua nela, então troque a chave e comece outra conversa.

## Escrever no GitHub

Nasce desligado em cada repositório. Com **Permitir propostas de escrita** ligado e o contexto no nível Copiloto, o chat prepara uma issue ou um comentário. O pedido mostra o texto exato e se o repositório é público. Nada sai sem a sua aprovação no painel: não há autorização permanente nem aprovação pelo Telegram para isso.

**Permitir envio de código** é outra permissão, também desligada de início. Com ela, a tela [Código](CODIGO.md) prepara um ramo novo e, depois, um pull request, cada um com a sua aprovação. O token precisa de **Contents** e **Pull requests**, em leitura e escrita, e de **Issues**, em leitura, para corrigir a partir de uma issue. Enviar um ramo pode disparar os fluxos do Actions. O Dephus não integra pull request, não altera o ramo principal e não apaga nada.

O GitHub não aceita chave de repetição. Por isso o texto leva uma marca invisível, `<!-- dephus:... -->`, só com um número aleatório. Se a confirmação se perder, o Dephus procura a marca duas vezes, com um e três minutos de espera, e só repete se não a encontrar.

## Quando algo falha

| Situação na tela | O que houve | O que fazer |
| --- | --- | --- |
| Suspenso | o GitHub recusou o token, vencido ou revogado | gere outro e grave na mesma tela. Repositórios e fila são mantidos |
| Com problema | o GitHub não responde ou um repositório falha | espere: há nova tentativa com intervalo crescente |
| "O token não tem acesso a isto" | o repositório saiu do token, foi apagado ou mudou de dono | ajuste o token. A cópia local já foi apagada |
| Envio "Conferindo se chegou" | a confirmação se perdeu | nada: o Dephus procura antes de repetir |
| Envio "Sem confirmação" | não foi possível conferir | veja no GitHub antes de pedir de novo |

A parada geral interrompe a leitura e cancela o que ainda não saiu.

## Desconectar

O botão apaga o token, a lista, as cópias, os avisos e os itens do resumo com títulos do GitHub, e cancela a fila. Fica o histórico dos envios, sem o texto, por 30 dias. O que já foi publicado continua no GitHub, e o que o chat escreveu continua nas conversas. Apague também o token no GitHub.

## Testar sem conta real

Com `DEPHUS_SIMULATED_AI=true`, nada sai para o GitHub, nem com um token real:

```bash
docker compose exec backend python manage.py github_simulado issue "Corrigir o login"
docker compose exec backend python manage.py github_simulado testes failure
docker compose exec backend python manage.py github_simulado falhar incerto --escrita
docker compose exec backend python manage.py github_simulado ver
```

Falhas disponíveis: `fora` (sem conexão), `ritmo` (limite de uso), `chave` (token recusado), `perdido` (não chegou) e `incerto` (chegou, mas a confirmação se perdeu).

## Fontes

Endereços, campos e códigos conferidos em 24/12/2026, na versão `2026-03-10` da API: [descrição oficial](https://github.com/github/rest-api-description), [issues](https://docs.github.com/en/rest/issues/issues), [comentários](https://docs.github.com/en/rest/issues/comments), [pull requests](https://docs.github.com/en/rest/pulls/pulls), [execuções do Actions](https://docs.github.com/en/rest/actions/workflow-runs) e [limites de uso](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api).
