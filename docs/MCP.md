# Servidores MCP

O MCP (Model Context Protocol) é um padrão aberto para um assistente usar ferramentas de outros sistemas. Aqui o Dephus é o cliente: o chat usa ferramentas de servidores que você escolhe. Testado só com servidores fictícios e com o servidor do pacote oficial, em rede local. Nenhum serviço real foi usado até aqui.

## Conectar

Pré-requisitos: o endereço do servidor e, se ele pedir, um token fixo. No contexto escolhido, **Ferramentas no chat** ligado e nível Copiloto.

1. Crie no serviço um token com o menor acesso possível, de preferência só de leitura.
2. No painel, abra **Servidores MCP**, informe nome, contexto, endereço e token, e confirme o segundo fator.
3. Em cada ferramenta, abra **Ver o que a ferramenta declara**, leia e escolha o uso.

| Uso | O que acontece |
| --- | --- |
| Desligada | o chat nem sabe que ela existe. É o início de todas |
| Perguntar a cada uso | o chat prepara o pedido, você vê os dados exatos e aprova. O resultado chega depois |
| Usar sem perguntar | o chat usa durante a resposta. Só aparece quando o servidor declara que a ferramenta só consulta |

**Cuidado com "Usar sem perguntar":** o modelo escolhe os dados que envia. Um texto malicioso lido na mesma conversa pode induzi-lo a mandar algo daquele contexto ao servidor. Use só com servidor de confiança.

Exemplo: com um servidor de estoque, ligue `consultar_estoque` sem pergunta e `registrar_pedido` com pergunta. O chat responde quantos cabos há e prepara o pedido, que só sai depois da sua aprovação.

Não conecte sistema da empresa sem autorização formal. Contexto que exige autorização, como o Profissional, não aceita servidor sem a referência registrada.

## O que é aceito

- Servidores por HTTP (Streamable HTTP), nas versões 2026-07-28, 2025-11-25, 2025-06-18 e 2025-03-26 do protocolo.
- Acesso livre ou com token fixo (Bearer). Login por OAuth ainda não: o Dephus avisa quando o servidor pede.
- Só ferramentas. Recursos, modelos de pergunta, tarefas longas e pedidos de informação no meio do uso não.
- Só texto no resultado. Imagem, áudio e links aparecem como aviso e não são abertos.
- Servidores iniciados por comando (stdio) não: eles rodariam código de terceiros ao lado das suas credenciais.
- Limites: 10 servidores, 200 ferramentas lidas por servidor, 20 ligadas por contexto, 30 segundos por uso e 2 MB por resposta.

Servidor da sua própria rede: inclua `endereço:porta` em `DEPHUS_MCP_PRIVATE_HOSTS`, no `.env`, e recrie os serviços com `docker compose up -d`. Só ele passa, e pode usar http. Não coloque senha no endereço, porque ele aparece na tela.

## Quando algo muda ou falha

| Situação | O que houve | O que fazer |
| --- | --- | --- |
| Ferramenta pausada | o servidor mudou a definição depois que você leu | compare com **Ver como era** e aceite ou desligue |
| "Não pode ser ligada" | a definição é grande demais, tem texto invisível ou depende de um endereço externo | fale com quem mantém o servidor |
| Suspenso, acesso recusado | o token venceu, foi trocado ou não serve | grave outro |
| Suspenso, "manda para outro endereço" | o servidor redireciona | remova e adicione com o endereço final |
| Suspenso, "rede interna" | o nome aponta para dentro da rede | se for seu, use a lista do `.env` |
| Com problema | o servidor não responde | espere: há nova tentativa com intervalo crescente |
| Uso "Sem confirmação" | o pedido saiu e a resposta se perdeu | confira no serviço antes de pedir de novo |
| Uso "O servidor recusou" | ele respondeu que não deu certo | veja o motivo no resultado |

Um uso só é tentado de novo quando é certo que nada foi feito lá. A parada geral cancela a fila e impede novos usos.

## Remover

O botão apaga endereço, token e ferramentas, e cancela a fila. O histórico dos usos fica por 30 dias. Os resultados que já entraram em uma conversa ficam nela. No serviço, apague também o token.

## Testar sem serviço real

Com `DEPHUS_SIMULATED_AI=true`, nenhum servidor de fora é chamado:

```bash
docker compose exec backend python manage.py mcp_simulado links
docker compose exec backend python manage.py mcp_simulado token
docker compose exec backend python manage.py mcp_simulado mudar consultar_estoque --texto "Outra descrição."
docker compose exec backend python manage.py mcp_simulado falhar incerto
```

O primeiro endereço fala a versão atual do protocolo e o segundo, uma antiga. Falhas disponíveis: `fora` (sem conexão), `ritmo` (limite de uso), `chave` (acesso recusado), `versao` (definição velha), `perdido` (não chegou) e `incerto` (chegou, mas a confirmação se perdeu). Com `--leitura`, a falha acontece na leitura da lista.

## A confirmar com um serviço real

- Serviços costumam exigir OAuth. Antes de escolher um, veja se ele aceita token fixo.
- Se os provedores de IA aceitam os formatos de parâmetros menos comuns de cada servidor.

## Fontes

Conferidas em 24/12/2026, no [repositório oficial da especificação](https://github.com/modelcontextprotocol/modelcontextprotocol): [mudanças da versão 2026-07-28](https://modelcontextprotocol.io/specification/2026-07-28/changelog), [transporte](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http), [versões](https://modelcontextprotocol.io/specification/2026-07-28/basic/versioning), [ferramentas](https://modelcontextprotocol.io/specification/2026-07-28/server/tools). Pacote oficial [mcp](https://pypi.org/project/mcp/) 2.4.1.
