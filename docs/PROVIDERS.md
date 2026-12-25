# Provedores de IA

Conferido nas páginas oficiais em 23/12/2026, e o Gemini em 24/12/2026. Preços e regras mudam: confira de novo antes de alterar `apps/ai/catalog.py`.

## Assinaturas de chat

| Assinatura | Serve para o Dephus? | Motivo |
| --- | --- | --- |
| Claude Pro | Não | A Anthropic destina o login da assinatura ao Claude Code e aos aplicativos dela. Quem desenvolve um produto deve usar chave de API. [Fonte](https://code.claude.com/docs/en/legal-and-compliance) |
| ChatGPT / Codex | Sim, como modelo do chat, com condições | O login oficial da OpenAI atende aplicativos de código aberto, inclusive em servidor próprio. Veja "Plano do ChatGPT". [Fonte](https://developers.openai.com/siwc/token-sharing-open-source) |
| OpenCode Go | Sim, a pedido do dono, com uma ressalva | O plano foi feito para agentes de código. A documentação não proíbe um programa próprio e diz como ele deve se identificar, mas o tráfego é monitorado. Veja "OpenCode Go". [Fonte](https://opencode.ai/docs/go/) |


## OpenCode Go

Substituiu o OpenCode Zen em 25/12/2026, a pedido do dono. Usa a franquia da assinatura, e não saldo por uso.

**O que a documentação diz**

- O Go é "designed for OpenCode and other coding agents that produce similar types of requests", e o tráfego é monitorado contra abuso. O Dephus não está entre os clientes validados. Não há proibição expressa a um programa próprio, mas o OpenCode pode limitar o uso. Por isso, tenha um modelo reserva de outro provedor. ([fonte](https://opencode.ai/docs/go/))
- Todo pedido leva `x-opencode-session`, igual na conversa inteira. Sem ele, o pedido é recusado. O Dephus manda um código embaralhado, que não revela a conversa.
- O programa deve se identificar pelo próprio nome. O Dephus manda `dephus/1.0` e não se passa por outro cliente.
- Endereço: `https://opencode.ai/inference/go/openai/v1/chat/completions` ([fonte](https://opencode.ai/docs/console/harnesses)).

**Franquia**

- A assinatura custa US$ 10 por mês. A franquia varia por modelo e é dividida entre todos eles: 20% a cada 5 horas e 50% por semana. O que outro programa gastar com a mesma assinatura sai da mesma franquia.
- O Dephus conta as chamadas pelo preço de tabela, dentro do teto mensal. É uma medida de consumo: a assinatura já está paga, então a fatura não sobe por isso.
- Com **Use balance** ligado no OpenCode, o que passar da franquia é cobrado do saldo. Deixe desligado para não haver cobrança extra.
- Acabou a franquia, o modelo reserva responde na mesma hora.

**Privacidade:** a tabela oficial indica retenção de zero dias para os quatro modelos da lista. No DeepSeek, o acordo citado vale até 31/12/2026: confira depois dessa data. Os modelos do Go que treinam com os pedidos ficaram de fora.

**Chave:** é a mesma do console do OpenCode, de quem assina o Go. Quem tinha gravado uma chave do Zen não precisa gravar de novo, se for da mesma conta.

## Google Gemini

É o modelo principal escolhido pelo dono em 24/12/2026. Usa a API do Gemini, com chave própria. A documentação consultada não diz que as assinaturas Google AI Pro e Ultra incluem a API: considere que não.

**Qual modelo**

| Modelo | Para quê | Entrada | Saída, com o raciocínio |
| --- | --- | --- | --- |
| [Gemini Helium](https://aistudio.google.com/docs/models/gemini-helium) | sugerido como principal | 1,50 | 7,50 |
| Gemini 3.5 Flash-Lite | mais barato | 0,30 | 2,50 |
| Gemini 4 Neon | mais capaz e mais caro | 3,00 | 15,00 |

O Helium saiu em dezembro de 2026 pelo mesmo preço do Hydrogen. O 3.8 Flash ficou de fora porque dobra de preço em 01/01/2027 e passa a custar o mesmo que o Helium. [Preços](https://aistudio.google.com/docs/pricing)

**O que o Google faz com os dados**

| | Nível gratuito | Nível pago |
| --- | --- | --- |
| Melhorar os produtos do Google | sim | não |
| Leitura por pessoas | possível. O termo pede para não enviar dado pessoal ou sigiloso | só na apuração de abuso |
| Guarda para detectar abuso | não conferida | [55 dias](https://ai.google.dev/gemini-api/docs/usage-policies) |

Por isso, use só a chave de um projeto com faturamento ativo ([termos](https://ai.google.dev/gemini-api/terms)). O Dephus não tem como saber o nível da chave: a tela avisa, mas a conferência é sua. A recarga mínima é de US$ 5 ([faturamento](https://aistudio.google.com/docs/billing)).

**O que o Dephus envia em cada pedido**

- `store: false`. Sem isso, projetos novos guardam as conversas nos registros do Google AI Studio ([fonte](https://ai.google.dev/gemini-api/docs/logs-policy)). Não muda a guarda de 55 dias acima.
- `cacheControl: OFF` no Helium e no Neon. A partir de 12/01/2027, gravar no cache custará 25% a mais nessa geração ([fonte](https://aistudio.google.com/docs/caching)).
- Raciocínio baixo no Helium e no Neon. O padrão é alto, é cobrado como saída e pode ocupar o espaço da resposta ([fonte](https://aistudio.google.com/docs/thinking)). O Flash-Lite já vem no mínimo.

## Plano do ChatGPT

Desligado por padrão. `DEPHUS_CHATGPT_PLAN=true` liga a opção, que só deve ser usada quando as condições abaixo forem atendidas.

| Regra oficial | Como o Dephus cumpre |
| --- | --- |
| O uso do plano está aberto a "all open-source partners and selected private clients" ([início rápido](https://developers.openai.com/siwc/quickstart)) | ligar só com o código publicado como aberto ou com liberação da OpenAI |
| Chamadas só do computador do dono ou de "a remote runtime only that user controls" ([termos](https://openai.com/policies/sign-in-with-chatgpt-terms/), 3.1) | servidor próprio, com um único dono |
| Tokens guardados em local "under the user's control" (termos, 1), com roteiro oficial para [servidor próprio](https://developers.openai.com/siwc/token-sharing-open-source/self-hosted-vms) | cifrados no banco do próprio servidor |
| Consentimento expresso para uso em segundo plano (termos, 3.1) | o plano só atende ao chat iniciado pelo dono |
| Só planos Plus e Pro ([ajuda](https://help.openai.com/en/articles/20001542-using-your-chatgpt-plan-in-other-apps-and-sites)) | a OpenAI recusa os demais e a tela explica |

Ponto sem resposta clara: os termos pedem armazenamento "local", e o roteiro oficial manda copiar a credencial para a máquina virtual do dono. O Dephus segue o roteiro.

Para conectar: em **IA e custos**, baixe o programa, rode no seu computador o comando exibido e importe o arquivo gerado. A OpenAI só devolve o login para `127.0.0.1`, por isso ele não pode ser feito direto no servidor. Depois da importação, só o servidor renova o acesso. Apague o arquivo.

Limites:

- O plano tem franquia própria, com limite semanal por aplicativo nas configurações do ChatGPT. Não custa dólares no teto do Dephus, então continua disponível quando o teto mensal acaba.
- Os créditos extras do ChatGPT vêm desligados. Se você os ligar lá, o gasto não aparece no Dephus.
- Os tokens trocados não incluem as conversas do ChatGPT.
- Contexto com IA externa bloqueada também não usa o plano.

## Ferramentas no chat, por provedor

| Provedor | Ferramentas | Observação |
| --- | --- | --- |
| DeepSeek | sim | com o modo de raciocínio desligado: ligado, a API exige devolver o raciocínio de toda a conversa ([fonte](https://api-docs.deepseek.com/guides/thinking_mode/)) |
| Google Gemini | sim | a assinatura do raciocínio volta em cada etapa, como a API exige |
| Plano do ChatGPT | sim | funções próprias são aceitas nesta rota ([fonte](https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations)) |
| OpenAI API e Claude API | sim | |
| OpenCode Go | sim | DeepSeek com o raciocínio desligado, pelo motivo acima. No GLM e no Kimi, o raciocínio volta em cada etapa. A documentação não descreve as ferramentas por modelo: falta conferir com conta real |

Testado só com o modelo simulado e, no caso da DeepSeek, do Gemini e do OpenCode Go, com um servidor local que imita o protocolo. Com conta real, só o Gemini 3.5 Flash-Lite foi usado, pelo dono, em 25/12/2026: respondeu e usou as ferramentas do GitHub. No mesmo dia, o Gemini Helium também, que virou o principal. Pelo painel, 6 chamadas do Helium custaram US$ 0,0329, e 37 do Flash-Lite, US$ 0,0175. As perguntas não eram iguais, então os números não servem de comparação exata. Falta conferir os demais.

## O que o Dephus aceita

Além do plano do ChatGPT e do OpenCode Go, todos cobram por uso, com saldo separado das assinaturas. Dólares por milhão de tokens.

| Provedor | Modelo | Entrada | Saída |
| --- | --- | --- | --- |
| Google Gemini | veja a seção acima | 0,30 a 3,00 | 2,50 a 15,00 |
| [DeepSeek](https://api-docs.deepseek.com/quick_start/pricing) | DeepSeek Flash | 0,30 | 1,20 |
| DeepSeek | DeepSeek V4 Pro | 1,32 | 3,96 |
| [OpenCode Go](https://opencode.ai/docs/console/models/) | DeepSeek Flash | 0,30 | 1,20 |
| OpenCode Go | GLM 5.3 Flash | 0,15 | 0,50 |
| OpenCode Go | GLM 5.3 | 1,40 | 4,40 |
| OpenCode Go | Kimi K3.1 Pro | 2,00 | 10,00 |
| [OpenAI API](https://openrouter.ai/openai/gpt-6-luna) | GPT-6 Luna | 0,10 | 0,50 |
| Claude API | Claude Haiku 5.5 | 0,10 | 0,50 |
| Claude API | Claude Opus 5.6 | 4,00 | 20,00 |

- DeepSeek: preço de pico. Fora do pico custa a metade.
- OpenCode Go: preço de tabela do console, que mede a franquia. Para o DeepSeek Flash, outras páginas mostram a metade no Go. Ficou o valor mais alto, para o teto não ser subestimado.
- GPT-6 Luna: preço conferido no OpenRouter, que lista a OpenAI como fornecedora, e não na página da OpenAI.
- Claude: preços da referência da Anthropic de 10/12/2026.

## Busca na internet

As pesquisas usam a [Tavily](https://docs.tavily.com/documentation/api-reference/endpoint/search), com chave própria em IA e custos.

- São 1.000 créditos grátis por mês, sem cartão. Depois, US$ 0,008 por crédito ([fonte](https://docs.tavily.com/documentation/api-credits)). Uma busca simples usa 1 crédito, e a leitura de até 5 páginas indicadas, mais 1.
- O Dephus conta todo crédito como pago, então o gasto mostrado pode ser maior que o real.
- A Tavily recebe o texto das buscas aprovadas, os sites do filtro e os endereços indicados. Não recebe a pergunta nem o escopo.
- A página da Tavily cita retenção zero de dados como vantagem. As condições exatas não foram confirmadas: não aprove buscas com dados pessoais ou internos.
- A alternativa avaliada foi a [Brave](https://api-dashboard.search.brave.com/documentation/pricing). Ela não devolve o texto completo das páginas, e o Dephus teria de abrir endereços externos.

Testado só com páginas fictícias e um servidor local que imita o protocolo.

## Quando o saldo acaba

O Gemini pré-pago e a DeepSeek respondem com o erro 402 quando falta saldo ([Google](https://aistudio.google.com/docs/billing), [DeepSeek](https://api-docs.deepseek.com/quick_start/error_codes/)). O Dephus passa para o modelo reserva na mesma resposta, registra a troca na auditoria e avisa no painel em até 5 minutos. A cada nova mensagem ele tenta de novo o principal, então volta sozinho após a recarga. O mesmo vale quando a chamada passaria do teto.

## Exemplo de custo

Uma troca com 3.000 tokens de entrada e 800 de saída, pelos preços de tabela:

| Modelo | Por troca | Trocas com US$ 20 |
| --- | --- | --- |
| DeepSeek Flash, no pico | US$ 0,0019 | cerca de 10 mil |
| Gemini 3.5 Flash-Lite | US$ 0,0029 | cerca de 6.900 |
| Gemini Helium | US$ 0,0105 | cerca de 1.900 |
| Gemini 4 Neon | US$ 0,0210 | cerca de 950 |

É uma estimativa. O raciocínio do modelo aumenta a saída, e pesquisas, reuniões e código usam bem mais que uma troca.

## Ainda não verificado

Fora o uso do Gemini 3.5 Flash-Lite e do Helium pelo dono, nenhuma chamada real foi feita à IA ou à busca, nem login real no ChatGPT. O fluxo do ChatGPT foi testado com um servidor local que segue a documentação. O protocolo do Gemini, do DeepSeek e do OpenCode Go foi testado com um servidor local. OpenAI API e Claude API usam os clientes oficiais, sem teste de ponta a ponta.
