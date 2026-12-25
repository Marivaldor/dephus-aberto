# Modo Voz

Dite uma mensagem no chat do painel, revise o texto e envie. As respostas podem ser lidas em voz alta. As opções ficam em **Voz**, no menu.

## Usar

1. No chat, clique no microfone e autorize o navegador. Funciona por https ou em `localhost`.
2. Fale por até dois minutos. A tela mostra **Ouvindo**, o nível do som e o tempo.
3. Clique em **Concluir**. O texto entra no campo de mensagem. **Descartar** joga o áudio fora.
4. Confira nomes, datas e valores. Nada é enviado sem o seu toque em **Enviar**.

Com o microfone negado ou o serviço parado, o chat por texto continua igual.

## Para onde vai a sua voz

| Etapa | Onde acontece |
| --- | --- |
| Transcrição | no seu servidor, no serviço `voice`, que não tem internet, banco nem segredos |
| Texto revisado | segue a regra do contexto, como qualquer mensagem escrita |
| Leitura em voz alta | no navegador, com uma voz instalada no aparelho |
| Voz on-line do navegador | só se você permitir. O texto lido vai para a empresa do navegador. Nunca em contexto sem autorização formal |

**Retenção.** Por padrão, o áudio não é guardado. Você pode guardar por 1, 7 ou 30 dias, para conferir transcrições. O áudio guardado fica cifrado, entra no backup e é apagado ao fim do prazo. Diminuir o prazo apaga na hora. Contexto sem autorização formal nunca guarda áudio.

## Pedido ambíguo

"Remarque a reunião com a Clara para amanhã de tarde" não diz o horário. O Dephus mostra até seis opções livres e espera o seu toque. Quem decide se falta algo é o servidor, não a IA:

- horário que você não disse na mensagem é ignorado, mesmo que a IA informe um;
- "às 3" pode ser 3h ou 15h, então as duas aparecem;
- um nome que serve para dois compromissos mostra os dois.

Se o pedido for claro, aparece uma proposta comum, com **Aprovar** e **Recusar**. Exige as ferramentas do chat ligadas e o nível Copiloto no contexto. Tocar em uma opção confirma. Se o compromisso mudou nesse meio-tempo, nada é alterado.

A fala nunca aprova uma ação. Ação sem volta continua pedindo o código do autenticador.

## Medições

Modelo: Whisper small, licença MIT, compactado para int8. Teste em 24/12/2026, com 2 núcleos e 16 frases reais em português do conjunto público FLEURS (195 segundos de áudio).

| Modelo | Palavras erradas | Tempo por segundo de fala | Pico de memória |
| --- | --- | --- | --- |
| small, o escolhido | 6,2% | 0,20 s | 832 MB |
| base | 13,3% | 0,09 s | 390 MB |

Trocas como "dez" por "10" contam como erro. A amostra é pequena e de leitura em voz alta. Fala espontânea, ruído e nomes próprios devem errar mais. O serviço parado usa cerca de 27 MB, porque o modelo só é carregado durante cada ditado.

## Limites

- Só no painel web. No aplicativo, as opções de horário já aparecem, mas o microfone e a leitura ainda não.
- Só remarca compromisso escrito no Dephus. O que veio do Google Agenda precisa ser mudado lá.
- Não há conversa contínua: cada fala começa com um toque.
- Testado no Chrome, com uma voz sintética no lugar do microfone. Falta testar com a sua voz, em Safari, Firefox e celular.
