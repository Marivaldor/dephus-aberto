# Código

O Dephus copia um projeto, propõe um plano, corrige a cópia e mostra os testes antes e depois. O original não muda. Testado só com projetos fictícios e IA simulada: a qualidade com um modelo real ainda não foi medida, e nenhum código foi enviado ao GitHub de verdade.

## Corrigir um problema

1. Abra **Código** e escolha o contexto.
2. Escolha um repositório ligado em [GitHub](GITHUB.md) e, se quiser, uma issue aberta. Ou envie o projeto em .zip.
3. Descreva o que acontece e o que deveria acontecer. Defina o limite de gasto, de US$ 0,50 por padrão.
4. Leia o plano: como o projeto funciona, impacto, passos, riscos e arquivos.
5. Autorize, com uma orientação se precisar.
6. Leia o resultado e as diferenças. Baixe, peça um ajuste ou envie ao GitHub.

O código vai para o provedor de IA indicado na tela. Contexto que exige autorização formal, como o Profissional, não aceita projetos sem a referência registrada.

## Permissões

Cada passo é separado do seguinte:

| Passo | Quem libera | Onde |
| --- | --- | --- |
| Análise | você, ao pedir | só leitura da cópia |
| Edição | você, no botão **Autorizar** | só na cópia dentro do Dephus |
| Commit e envio de um ramo novo | **Permitir envio de código** ligado no repositório e a sua aprovação, com as diferenças exatas | GitHub |
| Pull request | outra aprovação, depois que o ramo chegou | GitHub |
| Merge e publicação | o Dephus não faz | você, por fora |

No token do GitHub, copiar o projeto pede **Contents** em leitura. Enviar o ramo pede **Contents** em leitura e escrita, e abrir o pull request, **Pull requests** em leitura e escrita. **Workflows** não deve ser necessário, porque o Dephus não altera fluxos. Conferido em 25/12/2026 na lista oficial de permissões do GitHub, e ainda não com um envio real.

O ramo se chama `dephus/<código>-<versão>`. Um ramo já enviado nunca é reescrito: um ajuste gera outro ramo.

**Atenção:** enviar um ramo pode disparar os fluxos do GitHub Actions do repositório, que rodam o código do ramo com as permissões do próprio repositório. Confira isso antes de ligar o envio.

## O que entra na cópia

- Até 300 arquivos de texto, 200 KB por arquivo e 3 MB no total. O .zip pode ter até 10 MB.
- Ficam de fora: `.env`, chaves, arquivos com jeito de segredo, dependências instaladas, imagens e binários. A tela lista cada um e o motivo.
- O filtro de segredos reconhece nomes e formatos conhecidos. Um arquivo com chave de formato conhecido fica de fora.
- Senha ou chave escrita no código, como `SENHA = "..."`, fica na cópia dentro do Dephus, mas vai à IA como um marcador, `OCULTO_...`. Ao aplicar a edição, o valor volta, só no mesmo arquivo. Edição que leva o marcador a outro arquivo é recusada. O filtro reconhece as formas comuns e pode falhar: confira antes de enviar.

## Como os testes rodam

No serviço `runner`, em WebAssembly, sem internet, sem segredos e sem poder gravar no projeto. É Python 3.12 só com a biblioteca padrão. São reconhecidas classes `unittest` e funções `test_*` sem parâmetros.

| Resultado | Significa |
| --- | --- |
| A falha foi reproduzida e deixou de acontecer | um teste falhava antes e passa agora, e nenhum outro piorou |
| Os testes passam, mas nenhum deles mostrava a falha antes | não há prova de que o problema foi corrigido |
| Ainda há testes falhando | a IA tentou até três vezes |
| A correção quebrou testes que passavam | não use sem corrigir |
| Nenhum teste pôde rodar | a tela diz o motivo: pacote que falta, recurso do pytest ou outra linguagem |

Projetos em outra linguagem ou com dependências, como o Django, recebem plano e correção, mas sem testes rodados aqui. Nesse caso, baixe e teste no seu ambiente.

Um teste que passa não garante que a mudança é a certa. O próprio código testado poderia forjar o resultado, e a IA pode escrever um teste fraco. Leia as diferenças.

## Limites da edição

- No máximo 20 arquivos por correção.
- Fluxos de CI, ganchos do Git e arquivos de segredo não podem ser alterados.
- A tela avisa quando a mudança altera testes que já existiam, apaga arquivos ou mexe em dependências. O aviso vem de regras, não da IA.

## Aplicar e desfazer

**Baixar alterações** gera um arquivo no formato do Git. Na pasta do projeto:

```bash
git apply --check correcao-1a2b3c4d5e.patch   # só confere
git apply correcao-1a2b3c4d5e.patch           # aplica
git apply -R correcao-1a2b3c4d5e.patch        # desfaz
```

Se o ramo já foi enviado, desfazer é apagar o ramo no GitHub. Depois do merge, use **Revert** no pull request.

## Quando algo para

| Situação | O que fazer |
| --- | --- |
| Limite de gasto atingido | autorize de novo com outro limite. O que já está na cópia fica para revisão |
| GitHub fora do ar durante a cópia | **Analisar de novo** |
| Processo, banco ou área de testes caiu | nada: o trabalho volta sozinho na etapa em que estava, em alguns minutos |
| Confirmação do envio se perdeu | nada: o Dephus procura o ramo ou o pull request antes de repetir |

São duas correções em andamento por vez e 30 guardadas. **Excluir correção** apaga a cópia e as alterações, mas não o que já foi ao GitHub ou ao provedor de IA. Desconectar o GitHub não apaga as cópias daqui.

## Testar sem IA real

Com `DEPHUS_SIMULATED_AI=true`, conecte o GitHub fictício e escolha a issue #7 de `exemplo/aplicativo`. O simulador só entende frases como estas:

```text
troque `total > 100` por `total >= 100` em loja/frete.py
teste: from loja.frete import frete
teste: assert frete(100) == 0
```

Serve para conferir o fluxo, não a qualidade da correção.

## A confirmar

- Com um modelo real: se o plano é útil em projetos maiores, quantas rodadas costuma precisar e quanto custa.
- Com um token real: o envio do ramo e do pull request em um repositório de teste.

## Fontes

Endereços e permissões conferidos em 24/12/2026: [descrição oficial da API](https://github.com/github/rest-api-description), [árvores](https://docs.github.com/en/rest/git/trees), [commits](https://docs.github.com/en/rest/git/commits), [referências](https://docs.github.com/en/rest/git/refs) e [pull requests](https://docs.github.com/en/rest/pulls/pulls).
