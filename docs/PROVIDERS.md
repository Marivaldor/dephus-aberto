# Provedores de IA

Conferido nas páginas oficiais em 23/12/2026, e o Gemini em 24/12/2026. Preços e regras mudam: confira de novo antes de alterar `apps/ai/catalog.py`.

## Assinaturas de chat

| Assinatura | Serve para o Dephus? | Motivo |
| --- | --- | --- |
| Claude Pro | Não | A Anthropic destina o login da assinatura ao Claude Code e aos aplicativos dela. Quem desenvolve um produto deve usar chave de API. [Fonte](https://code.claude.com/docs/en/legal-and-compliance) |
| ChatGPT / Codex | Sim, como modelo do chat, com condições | O login oficial da OpenAI atende aplicativos de código aberto, inclusive em servidor próprio. Veja "Plano do ChatGPT". [Fonte](https://developers.openai.com/siwc/token-sharing-open-source) |
| OpenCode Go | Não por enquanto | O plano foi feito para agentes de código. O Hermes está na lista de clientes validados, um chat pessoal próprio não. Pode seguir no Hermes. [Fonte](https://opencode.ai/docs/go/) |

Exceção no OpenCode Go: a página diz que qualquer cliente, inclusive um provedor de memória, pode usar a chave do Go nos modelos de embeddings (busca por significado) e de decisão. Saem a preço de tabela, sem o desconto do plano: Qwen3 Embedding 8B a US$ 0,01 e text-embedding-3-small a US$ 0,02 por milhão de tokens. A tabela de privacidade não informa a retenção desses modelos. Não foi preciso: desde a 2.1, o modelo de busca roda no próprio servidor.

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
| OpenCode Zen | não | a documentação não confirma o funcionamento para os modelos do catálogo. O chat responde sem ferramentas |

Testado só com o modelo simulado e, no caso da DeepSeek e do Gemini, com um servidor local que imita o protocolo. Com conta real, só o Gemini 3.5 Flash-Lite foi usado, pelo dono, em 25/12/2026: respondeu e usou as ferramentas do GitHub. No mesmo dia, o Gemini Helium também, que virou o principal. Pelo painel, 6 chamadas do Helium custaram US$ 0,0329, e 37 do Flash-Lite, US$ 0,0175. As perguntas não eram iguais, então os números não servem de comparação exata. Falta conferir os demais.

## O que o Dephus aceita

Além do plano do ChatGPT, todos cobram por uso, com saldo separado das assinaturas. Dólares por milhão de tokens.

| Provedor | Modelo | Entrada | Saída |
| --- | --- | --- | --- |
| Google Gemini | veja a seção acima | 0,30 a 3,00 | 2,50 a 15,00 |
| [DeepSeek](https://api-docs.deepseek.com/quick_start/pricing) | DeepSeek Flash | 0,30 | 1,20 |
| DeepSeek | DeepSeek V4 Pro | 1,32 | 3,96 |
| [OpenCode Zen](https://opencode.ai/docs/zen) | DeepSeek Flash | 0,30 | 1,20 |
| OpenCode Zen | GLM 5.3 Flash | 0,15 | 0,50 |
| [OpenAI API](https://openrouter.ai/openai/gpt-6-luna) | GPT-6 Luna | 0,10 | 0,50 |
| Claude API | Claude Haiku 5.5 | 0,10 | 0,50 |
| Claude API | Claude Opus 5.6 | 4,00 | 20,00 |

- DeepSeek: preço de pico. Fora do pico custa a metade.
- OpenCode Zen: preço de tabela. Havia desconto na data da consulta. Cada recarga tem taxa de 4,6% mais US$ 0,31.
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

Fora o uso do Gemini 3.5 Flash-Lite e do Helium pelo dono, nenhuma chamada real foi feita à IA ou à busca, nem login real no ChatGPT. O fluxo do ChatGPT foi testado com um servidor local que segue a documentação. O protocolo do Gemini, do DeepSeek e do OpenCode Zen foi testado com um servidor local. OpenAI API e Claude API usam os clientes oficiais, sem teste de ponta a ponta.
