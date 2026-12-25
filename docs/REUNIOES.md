# Reuniões

Antes da reunião, o Dephus junta o que já existe sobre o assunto. Depois, organiza a ata a partir de uma transcrição que você importa. Testado só com transcrições fictícias e IA simulada: a qualidade com um modelo real ainda não foi medida.

## Preparar

1. Abra **Reuniões**, escolha o contexto e um compromisso da agenda, ou escreva assunto, dia e hora.
2. Veja o que ficou pendente, o que já foi decidido, as dúvidas em aberto, os arquivos e as reuniões anteriores.
3. Inclua na pauta as sugestões que fizerem sentido, ou escreva a sua.

A ligação é por palavras em comum com o assunto, dentro do mesmo contexto e sem IA. Um assunto genérico, como "Reunião semanal", só encontra as reuniões de mesmo nome. "Implantação do AlfaPonto" encontra muito mais.

Quando uma reunião das próximas 24 horas tem pendência ligada a ela, o monitoramento avisa uma vez e propõe um horário livre de 30 minutos para preparar.

## Importar a transcrição

- Cole o texto ou envie um arquivo .vtt, .srt, .txt ou .md, de até 2 MB e 400 mil letras.
- Formatos de fala reconhecidos: `Ana: texto`, `[00:12] Ana: texto`, `Ana (00:12): texto` e o nome com a hora em uma linha própria. Sem nomes, o texto entra do mesmo modo, mas a ata não terá como saber quem assumiu o quê.
- É preciso declarar que você tem autorização e que os participantes sabem do registro. O Dephus guarda a data da declaração, mas não tem como conferi-la.
- **Áudio e vídeo ainda não.** O Modo Voz transcreve ditados de até dois minutos, não reuniões. Arquivos .docx e .pdf também não são aceitos aqui: copie o texto.

Contexto que exige autorização formal, como o Profissional, não aceita reuniões sem a referência registrada.

## Organizar a ata

A tela diz para qual provedor as falas vão e pede um limite de gasto, de US$ 0,50 por padrão. Se o contexto não permite IA externa, escreva os itens você mesmo: o resto funciona igual.

| Tipo | Quando |
| --- | --- |
| Decisão | houve acordo explícito |
| Proposta discutida | a ideia apareceu, sem acordo claro |
| Pendência | algo precisa ser feito |
| Dúvida em aberto | a pergunta ficou sem resposta |

O servidor confere cada item antes de aceitar:

- O trecho citado precisa existir nas falas indicadas. Se não existir, o item é descartado.
- O responsável precisa ter sido citado no trecho, ou ser quem falou e assumiu. "Precisamos validar a biometria" fica sem responsável.
- O prazo precisa ter sido dito. "Até sexta" vira data a partir do dia da reunião. "Sexta que vem" é ambíguo: a ata mostra as palavras e deixa a data em aberto.

Isso garante a origem, não a interpretação. O modelo pode trocar o tipo de um item ou deixar algo de fora, por isso a revisão existe.

## Revisar e usar

Altere, tire ou escreva itens. O trecho de origem nunca muda. Ao aprovar, nada mais acontece sozinho. Cada opção é um pedido seu:

| Opção | Efeito |
| --- | --- |
| Criar tarefas | só das pendências marcadas, no mesmo contexto |
| Guardar decisões | viram memórias confirmadas, que o chat pode usar |
| Guardar em Arquivos | a ata entra na busca e no chat |
| Página no Notion | vai para Aprovações com o texto exato. Exige uma entrada com escrita permitida |
| Baixar em Markdown | arquivo para você compartilhar por fora |

Reabrir a ata permite corrigir. As tarefas e memórias já criadas ficam como estão, e a cópia em Arquivos é atualizada na próxima aprovação.

## Quando a leitura para

| Situação | O que fazer |
| --- | --- |
| "A IA leu N de M falas" | a ata está incompleta. Use **Continuar a ata**, com outro limite se for o caso. O que você já revisou fica |
| Interrompida pela parada geral | libere a operação e continue |
| Processo caiu | nada: a leitura volta sozinha do último lote gravado, em alguns minutos |

## Apagar

**Apagar transcrição** remove as falas. Os trechos citados na ata ficam. **Excluir reunião** remove a transcrição, a ata e a cópia em Arquivos. Tarefas, memórias e páginas do Notion que você criou ficam. O que já foi enviado ao provedor de IA segue as regras dele.

As transcrições não são apagadas sozinhas. Se não precisar mais delas, apague depois de aprovar a ata.

## Testar sem IA real

Com `DEPHUS_SIMULATED_AI=true`, importe um texto como este:

```text
Ana: Fica decidido que o piloto começa pela matriz.
Bruno: Precisamos validar a biometria.
Bruno: Sugiro trocar o relógio de ponto.
Carla: Eu envio o relatório até sexta.
Ana: Quem aprova o orçamento?
```

O simulador reconhece essas formas de falar. Serve para conferir o fluxo, não a qualidade da ata.

## A confirmar com um modelo real

- Se ele separa bem decisão de proposta em conversas longas e com interrupções.
- Quanto custa uma hora de reunião. O limite de gasto vale desde já.
- Se as exportações do Teams, do Meet e do Zoom que você usa são lidas sem ajuste.
