# Notion

Páginas e bases escolhidas, na busca de Arquivos e no chat do Dephus. Testado só com um Notion fictício: nenhuma conta ou página real foi usada até aqui.

## Conectar

Pré-requisito: Dephus rodando, com o `worker` de pé, e ser dono do espaço no Notion.

1. No [portal do Notion](https://app.notion.com/developers/connections), em Developer connections, crie uma conexão com token de API.
2. Em Configuration, deixe só a leitura de conteúdo. Inclua a inserção de conteúdo apenas se quiser que o Dephus crie páginas.
3. No painel, abra **Notion**, cole o token e confirme o segundo fator.
4. No Notion, abra cada página ou base, entre no menu de três pontos, em Conexões, e adicione a conexão. As páginas de dentro vão junto.
5. Copie o link da página, cole no painel e escolha o contexto.

O token de uma conexão interna só alcança as páginas liberadas. O token pessoal é recusado, porque age em seu nome e alcança tudo o que a sua conta alcança. Se o token vazar, use Refresh no portal: o anterior deixa de valer.

Não conecte um espaço da empresa sem autorização formal, mesmo que você seja dono dele no Notion.

## O que é lido e guardado

- A página de entrada e tudo o que está dentro dela, inclusive as linhas das bases. A cada 30 minutos, ou com **Atualizar agora**.
- Ficam guardados título, texto e campos de texto, número, opção, data, caixa de seleção, link e fórmula simples.
- Não são guardados anexos, imagens, pessoas, e-mails, telefones, relações, comentários e transcrições de reunião. O nome de alguém escrito no meio do texto fica, porque faz parte dele.
- Tudo o que está dentro de uma entrada vai para o contexto dela. Para separar uma subpágina, escolha-a como entrada antes da página de cima.
- Contexto que exige autorização formal, como o Profissional, não recebe página sem a referência registrada. Se ela for retirada, a leitura para e o texto some da busca e do chat.
- Limites: 10 páginas de entrada, 500 páginas em cada uma e o espaço total de Arquivos. O que passar aparece como aviso na tela.

## Onde aparece

| Lugar | O que muda |
| --- | --- |
| Arquivos | a busca inclui as páginas, com atalho para o Notion. A lista mostra só os seus arquivos |
| Chat | os trechos ligados à pergunta, com a fonte. Desligue em **Usar no chat** |
| Monitoramento e avisos | problema na conexão |
| Operação | páginas a criar e o resultado |

## Criar no Notion

Nasce desligado em cada entrada. Com **Permitir propostas de página** ligado e o contexto no nível Copiloto, o chat prepara uma página com título e texto, dentro da página de entrada ou como linha da base. O pedido mostra o destino e o texto inteiro. Nada sai sem a sua aprovação no painel. Quem tem acesso ao destino vê a página.

O Dephus não muda e não apaga nada no Notion. Menções viram texto e imagens viram links.

A documentação do Notion não descreve uma chave contra repetição. Por isso, a página criada termina com uma referência, como `dephus-1a2b`. Se a confirmação se perder, o Dephus procura essa referência duas vezes, depois de um e de mais três minutos, antes de enviar de novo. Não a apague nos primeiros minutos.

## Quando algo falha

| Situação na tela | O que houve | O que fazer |
| --- | --- | --- |
| Suspenso, token recusado | o token foi trocado ou a conexão foi apagada | grave outro. Páginas e fila são mantidas |
| Suspenso, "age em nome de uma pessoa" | foi usado um token pessoal | crie uma conexão interna |
| "O Notion não dá este acesso" | a página não foi liberada, foi apagada, ou o link está errado | confira. A cópia local já foi apagada |
| Com problema | o Notion não responde | espere: há nova tentativa com intervalo crescente |
| "Só as primeiras 500 páginas" | a entrada é grande demais | escolha páginas mais específicas |
| Envio "Conferindo se chegou" | a confirmação se perdeu | nada: o Dephus procura antes de repetir |
| Envio "Sem confirmação" | não foi possível conferir | veja no Notion antes de pedir de novo |

A parada geral interrompe a leitura e cancela o que ainda não saiu.

## Desconectar

O botão apaga o token, as páginas de entrada, as cópias, os trechos e as citações, e cancela a fila. Os arquivos que você enviou ficam. O que o chat já escreveu nas respostas também fica: exclua as conversas, se quiser. O histórico dos envios fica por 30 dias. No Notion, apague também a conexão.

## Testar sem conta real

Com `DEPHUS_SIMULATED_AI=true`, nada sai para o Notion, nem com um token real:

```bash
docker compose exec backend python manage.py notion_simulado token
docker compose exec backend python manage.py notion_simulado links
docker compose exec backend python manage.py notion_simulado criar "Garantia" --texto "Vale 12 meses."
docker compose exec backend python manage.py notion_simulado mudar "Garantia" --texto "Vale 24 meses."
docker compose exec backend python manage.py notion_simulado apagar "Garantia"
docker compose exec backend python manage.py notion_simulado falhar incerto --escrita
```

Falhas disponíveis: `fora` (sem conexão), `ritmo` (limite de uso), `chave` (token recusado), `ocupado` (conflito), `negado` (sem permissão), `perdido` (não chegou) e `incerto` (chegou, mas a confirmação se perdeu).

## A confirmar com uma conta real

- O formato exato das marcas de subpágina e de base. O modelo usado vem da documentação do Markdown v2, que ela trata como prévia na versão 2026-03-11 da API.
- Se o campo de título aceita o código `title` em bases com outro nome para ele.
- Se a data da última mudança de uma página anda quando só o texto de um bloco interno muda.

## Fontes

Conferidas em 24/12/2026. Parte das páginas foi lida em cópia de outubro de 2026: [Markdown](https://developers.notion.com/guides/data-apis/working-with-markdown-content), [formato do texto](https://developers.notion.com/guides/data-apis/notion-flavored-markdown), [conexões internas](https://developers.notion.com/guides/connections-and-tokens/internal-connections), [tokens pessoais](https://developers.notion.com/guides/connections-and-tokens/personal-access-tokens), [limites](https://developers.notion.com/reference/request-limits), [códigos de erro](https://developers.notion.com/reference/status-codes), [limites da busca](https://developers.notion.com/reference/search-optimizations-and-limitations), [consulta a bases](https://developers.notion.com/reference/query-a-data-source), [criar página](https://developers.notion.com/reference/post-page) e os tipos do pacote oficial [@notionhq/client](https://www.npmjs.com/package/@notionhq/client) 5.35.2.
