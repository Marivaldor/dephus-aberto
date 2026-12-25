# Aplicativo

Aplicativo do Dephus para Android e iPhone, em `app/`. Mostra o resumo do dia, avisos, chat, tarefas e aprovações, e tem a parada geral. O microfone ainda não está no aplicativo. Pedido ambíguo mostra as opções também aqui.

## Plataformas testadas

| Plataforma | Situação |
| --- | --- |
| Android 15, em emulador | entra, guarda, reabre sem rede, sincroniza e apaga ao sair, a cada envio de código, com servidor fictício |
| Android, em aparelho real | em 25/12/2026, com a 0.21.0: entrou e o chat respondeu, por Wi-Fi e, pelo ícone nas capturas, por dados móveis, com o Tailscale Serve à frente. Faltam: resposta aparecendo aos poucos, tarefa em modo avião, aviso e encerramento da sessão pela web |
| iPhone | o projeto existe, mas ainda não foi compilado |
| Regras e telas | testadas no computador, com o servidor simulado e com uma instalação de verdade, só com dados fictícios |

## Antes de instalar

O celular precisa alcançar o Dephus por um endereço `https` com certificado reconhecido. `http` é recusado, e um certificado criado por você também não é aceito. Enquanto o Dephus roda só no computador, sem esse endereço, o aplicativo não tem como entrar.

## Instalar no Android

1. No GitHub, abra **Actions**, a última execução de **Aplicativo** e baixe `dephus-android`.
2. Copie o `app-release.apk` para o celular e abra. O Android pede para permitir a instalação por fora da loja.
3. Informe o endereço, o e-mail, a senha e o código do autenticador.

O arquivo serve para Android 7 ou mais novo, em celulares de 64 bits, a grande maioria dos atuais.

**Assinatura.** Sem uma chave sua, cada arquivo sai com uma chave de teste diferente, e atualizar exige remover o aplicativo antes. Para gerar com a sua chave, no seu computador:

```bash
keytool -genkeypair -keystore dephus.keystore -alias dephus -keyalg RSA -keysize 4096 -validity 10000
export DEPHUS_KEYSTORE=/caminho/dephus.keystore DEPHUS_KEYSTORE_PASSWORD=...
flutter build apk --release --target-platform android-arm64
```

Guarde a chave fora do repositório, com cópia. Quem a tiver pode assinar uma versão falsa.

## iPhone

A Apple exige conta de desenvolvedor, paga, para manter um aplicativo próprio instalado. O fluxo **iOS** do GitHub só compila, sem assinar, e roda quando você pedir: em repositório privado ele gasta muito mais minutos que o Android.

## Aparência

Em **Mais**, **Mudar o visual**, você escolhe a cor, os olhos e o acessório do Dephus. A escolha vale também na web e exige conexão para ser alterada. Sem rede, o aplicativo usa a última cópia. O avatar mostra o que está acontecendo:

| Expressão | Significado |
| --- | --- |
| Olhando para você | pronto |
| Pensando | prepara a resposta |
| Mão levantada | espera a sua aprovação |
| Dormindo | a parada geral está ativa |

## Chat e anexos

- A resposta aparece enquanto é escrita. Se a conexão cair, o aplicativo continua do último trecho recebido, e você pode parar a resposta.
- Propostas feitas na conversa podem ser aprovadas ali mesmo, com as mesmas regras da tela Aprovações.
- **Anexar arquivo** aceita PDF, DOCX, MD, TXT e CSV, com até 10 MB e 5 por pergunta. O arquivo é guardado em Arquivos, no contexto da conversa, e a pergunta só sai depois que ele foi lido.
- O anexo vale para o resto da conversa: os 5 mais recentes acompanham cada pergunta. De um arquivo grande vai só uma parte, e o modelo é orientado a avisar.
- **Foto e PDF escaneado não servem ainda.** O leitor do Dephus só extrai texto, sem reconhecer imagem.
- A cópia temporária que o celular cria ao escolher o arquivo é apagada logo depois da leitura.

## Notificações com o aplicativo fechado

Só no Android, em aparelho com Google Play Services. No iPhone faltam a conta de desenvolvedor da Apple e a chave de notificações dela.

1. No painel web, abra **Celular** e siga os passos para criar o seu projeto no Firebase. São dois arquivos: o `google-services.json` do aplicativo e a chave da conta de serviço.
2. No aplicativo, abra **Mais** e ligue **Avisar com o aplicativo fechado**. O Android pede a permissão.
3. No painel, clique em **Enviar aviso de teste**.

- A tela bloqueada mostra só "Você tem 2 avisos novos". O assunto é lido do servidor, com o aplicativo aberto.
- Silêncio, limite diário e agrupamento são os mesmos do painel. A parada geral também suspende estes avisos.
- O envio sai em até um minuto. Avisos lidos no painel antes disso não tocam o celular.
- Contexto que exige autorização formal não gera notificação, nem com a autorização registrada.
- O celular precisa alcançar o servidor para mostrar o assunto. A notificação chega mesmo fora da VPN.
- Sair do aplicativo, ou encerrar a sessão dele pela web, tira o aparelho da lista.

O instalador é o mesmo para todos e não traz projeto nenhum. Nada é registrado no Google antes de você ligar.

## Sem rede

| O que | Sem conexão |
| --- | --- |
| Resumo, avisos, tarefas e aprovações já lidos | aparecem, com a hora da cópia |
| Conversas | as 20 lidas mais recentemente aparecem |
| Escrever uma pergunta | fica como rascunho cifrado. Só é enviada quando você tocar em Enviar |
| Anexar arquivo | não funciona. Precisa do servidor |
| Criar, concluir e reabrir tarefa | entra na fila e é enviado depois, uma única vez |
| Aprovar, recusar e retomar | não funciona. Precisa do servidor |

Se a tarefa mudou em outro lugar, o envio não a sobrescreve. Ela aparece em **Ainda não enviadas**, com o motivo, até você descartar.

Se a rede cair no meio de um envio, o aplicativo avisa que não houve confirmação. Enviar de novo não repete a pergunta. Se você mudar o texto antes, vira outra pergunta.

Um contexto que exige autorização formal e ainda não a tem só aparece com conexão. Nele, rascunhos e tarefas à espera da rede somem ao fechar o aplicativo.

## Segurança

- A sessão aparece em **Sessões**, na web, e pode ser encerrada de lá.
- Sair apaga do aparelho as cópias e o que não foi enviado. Fica só o endereço.
- O aplicativo não tem bloqueio próprio: use o bloqueio do celular.
- Perdeu o aparelho? Encerre a sessão dele em **Sessões**. O servidor recusa tudo na hora, e a cópia é apagada quando o aparelho voltar a ter rede.

## Falhas comuns

| Mensagem | O que fazer |
| --- | --- |
| Confira o endereço. Ele precisa usar https. | use o endereço completo, sem `http://` |
| Sem conexão com o Dephus. | confira a internet, a VPN e o certificado do endereço |
| Sem conexão com o Dephus, em endereço `.ts.net` | o DNS privado do Android, com provedor fixo, impede abrir esses nomes, e o navegador mostra `ERR_NAME_NOT_RESOLVED`. Desative o DNS privado nas configurações de rede |
| Sua sessão terminou. Entre de novo. | a sessão venceu ou foi encerrada pela web |
