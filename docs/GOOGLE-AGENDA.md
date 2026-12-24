# Google Agenda

Compromissos dos calendários escolhidos, na agenda do Dephus e em tudo o que a usa. Testado só com um Google fictício: nenhuma conta ou calendário real foi usado até aqui.

## Conectar

Pré-requisito: Dephus rodando, com o `worker` de pé, e o relógio do servidor certo.

1. No [Google Cloud](https://console.cloud.google.com/projectcreate), crie um projeto e ative a [Google Calendar API](https://console.cloud.google.com/apis/library/calendar-json.googleapis.com).
2. Em [contas de serviço](https://console.cloud.google.com/iam-admin/serviceaccounts), crie uma. Não dê nenhum papel no projeto: ela não precisa.
3. Na conta criada, em Chaves, gere uma do tipo JSON. O arquivo é baixado uma única vez.
4. No painel, abra **Agenda**, **calendários externos**, envie o arquivo e confirme o segundo fator. Depois apague o arquivo do computador.
5. No [Google Agenda](https://calendar.google.com/calendar/r/settings), abra as configurações de cada calendário e compartilhe-o com o endereço da conta de serviço mostrado no painel.
6. Copie o ID da agenda, em Integrar agenda, cole no painel e escolha o contexto.

| Permissão no compartilhamento | O que o Dephus consegue |
| --- | --- |
| Ver só livre ou ocupado | horários, sem títulos. Não confirmado com uma conta real |
| Ver todos os detalhes | ler os compromissos. É o recomendado |
| Fazer alterações nos eventos | ler e criar compromissos aprovados por você |

Uma conta de serviço é uma identidade separada da sua. Ela só alcança o que você compartilhar, e deixar de compartilhar corta o acesso na hora. Contas de empresa podem proibir o compartilhamento para fora: nesse caso, não tente contornar. Se a chave vazar, apague-a no Google Cloud.

## O que é lido e guardado

- A cada cinco minutos, de ontem até dois meses à frente. **Atualizar agora** antecipa.
- Ficam guardados título, horário, local, situação, um código e o endereço do compromisso. Descrição, convidados e anexos não são pedidos ao Google.
- Compromisso recusado por você, aniversário e local de trabalho não entram. Convite sem resposta aparece como a confirmar.
- Compromisso sem título visível, por ser privado ou por falta de permissão, aparece como Ocupado.
- Cada repetição de uma série vira um compromisso. Dia inteiro vale no fuso de Brasília.
- Cada calendário pertence a um só contexto. Contexto que exige autorização formal, como o Profissional, não recebe calendário sem a referência registrada. Se ela for retirada, a leitura para e os compromissos somem das telas.
- Limites: 20 calendários e 2.000 compromissos por calendário na janela. O que passar aparece como aviso na tela.

## Onde aparece

| Lugar | O que muda |
| --- | --- |
| Agenda | compromissos com o nome do calendário e o atalho para o Google. Editar e excluir, só lá |
| Resumo do dia | reuniões, conflitos e horários livres. Avisa se a cópia estiver velha |
| Monitoramento e avisos | conflitos nas próximas 24 horas, dentro de cada contexto, e problema na conexão |
| Automações, planejamento e Skills | contam como qualquer compromisso. Lembretes ignoram os de dia inteiro |
| Chat | Consultar agenda, nos contextos com ferramentas ligadas |

## Criar no Google

Nasce desligado em cada calendário. Com **Permitir propostas de compromisso** ligado e o contexto no nível Copiloto, o chat prepara um compromisso com título, horário e local. O pedido mostra o calendário e o que já ocupa o horário. Nada sai sem a sua aprovação no painel: não há autorização permanente nem aprovação pelo Telegram para isso. Quem tem acesso ao calendário vê o que foi criado.

O Dephus não convida pessoas, não muda e não cancela nada no Google.

O código do compromisso é escolhido antes do envio. Se a confirmação se perder, o Dephus o procura por esse código depois de um minuto, e uma repetição usa o mesmo.

## Quando algo falha

| Situação na tela | O que houve | O que fazer |
| --- | --- | --- |
| Suspenso, chave recusada | a chave foi apagada, ou o relógio do servidor está errado | confira o relógio ou envie outra chave. Calendários e fila são mantidos |
| Suspenso, "Ative a Google Calendar API" | a API está desligada no projeto | ative, espere alguns minutos e use Tentar de novo |
| "O Google não dá este acesso" | o calendário não foi compartilhado, ou o ID está errado | confira os dois. A cópia local já foi apagada |
| Com problema | o Google não responde | espere: há nova tentativa com intervalo crescente |
| Envio "Conferindo se chegou" | a confirmação se perdeu | nada: o Dephus procura antes de repetir |
| Envio "Sem confirmação" | não foi possível conferir | veja no Google antes de pedir de novo |

A parada geral interrompe a leitura e cancela o que ainda não saiu.

## Desconectar

O botão apaga a chave, os calendários, os compromissos copiados e os avisos e itens do resumo que vieram da agenda, e cancela a fila. Os compromissos escritos no Dephus ficam. O histórico dos envios fica por 30 dias. No Google, apague também a chave e desfaça o compartilhamento.

## Testar sem conta real

Com `DEPHUS_SIMULATED_AI=true`, nada sai para o Google, nem com uma chave real:

```bash
docker compose exec -T backend python manage.py google_agenda_simulado chave > chave-ficticia.json
docker compose exec backend python manage.py google_agenda_simulado criar "Consulta" --dias 2 --hora 9
docker compose exec backend python manage.py google_agenda_simulado cancelar evento1
docker compose exec backend python manage.py google_agenda_simulado falhar incerto --escrita
docker compose exec backend python manage.py google_agenda_simulado ver
```

Calendários fictícios: `dono@exemplo.com`, com escrita, e `equipe-ficticia@group.calendar.google.com`, só leitura. Falhas disponíveis: `fora` (sem conexão), `ritmo` (limite de uso), `chave` (acesso recusado), `desligada` (API desativada), `perdido` (não chegou) e `incerto` (chegou, mas a confirmação se perdeu).

## A confirmar com uma conta real

- A documentação do Google não descreve o compartilhamento de um calendário pessoal com uma conta de serviço. A API indica que funciona, pois só cita restrição para convidados.
- O que a leitura parcial devolve quando uma série inteira é remarcada. A leitura completa de hora em hora corrige qualquer diferença.
- Os códigos de erro da API desativada, que não estão no guia de erros.

## Fontes

Endereços, campos e códigos conferidos em 24/12/2026: [descrição oficial da API](https://www.googleapis.com/discovery/v1/apis/calendar/v3/rest), revisão 20261216, [sincronização](https://developers.google.com/workspace/calendar/api/guides/sync), [erros](https://developers.google.com/workspace/calendar/api/guides/errors), [limites de uso](https://developers.google.com/workspace/calendar/api/guides/quotas), [compartilhamento](https://developers.google.com/workspace/calendar/api/concepts/sharing) e [conta de serviço](https://developers.google.com/identity/protocols/oauth2/service-account).
