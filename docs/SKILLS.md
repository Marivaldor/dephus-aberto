# Skills

Uma Skill ensina o chat a fazer algo do seu jeito: seguir um roteiro ou fazer um cálculo exato. Ela pertence a um contexto e só é usada com a chave "Ferramentas no chat" ligada nele.

## SKILL.md

O arquivo começa com um cabeçalho entre duas linhas `---`. `name` e `description` seguem o [formato aberto de Agent Skills](https://agentskills.io). Os demais campos são do Dephus.

```markdown
---
name: carga-da-semana
description: Mostra quantas tarefas vencem por dia. Use quando o dono quiser planejar a semana.
inputs:
  hoje: {type: date, description: Data de referência}
outputs:
  por_dia: {type: list}
permissions: [tarefas]
---
Instruções em Markdown.
```

| Campo | Regra |
| --- | --- |
| `name` | letras minúsculas, números e hífen, até 40 caracteres. Salvar com um nome que já existe cria uma versão nova dele |
| `description` | o que faz e quando usar. É por ela que o modelo decide |
| `inputs`, `outputs` | nome do campo e `type`: `text`, `number`, `integer`, `boolean`, `date` ou `list`. Aceitam `description`, `required: false` e, para texto, `options: [a, b]` |
| `permissions` | `tarefas` (em aberto) e `agenda` (próximos 60 dias), só leitura e só do contexto |
| `dependencies` | vazio: o script usa apenas a biblioteca padrão do Python 3.12 |

Sem script, a Skill entrega as instruções ao modelo. Nesse caso, não use `outputs`, `permissions` ou testes.

## Script

```python
def run(entrada, dados):
    return {"por_dia": []}
```

- `entrada` traz os campos de `inputs`. Os opcionais ausentes chegam como `None`, e as datas como texto `AAAA-MM-DD`.
- `dados["tarefas"]`: lista com `titulo`, `notas`, `responsavel` e `prazo`.
- `dados["agenda"]`: lista com `titulo`, `inicio`, `fim`, `local` e `confirmado`.
- O retorno precisa ter exatamente os campos de `outputs`.
- Limites: cerca de 5 segundos de cálculo, 128 MB de memória, 20 segundos por execução e 256 KB de resposta.
- Não há internet, arquivos, outros processos nem variáveis de ambiente.
- Para recusar uma entrada, use `raise ValueError("motivo")`. O motivo chega ao modelo.

## Testes

Uma Skill com script precisa de pelo menos um teste e só pode ser ativada se todos passarem. São até 20 testes e 90 segundos no total. Use dados fictícios.

```json
[
  {
    "name": "Uma tarefa na quarta",
    "input": {"hoje": "2026-03-02"},
    "data": {"tarefas": [{"titulo": "Enviar relatório", "prazo": "2026-03-04"}]},
    "expect": {"por_dia": [{"dia": "2026-03-04", "tarefas": 1}]}
  }
]
```

## Pacote

O botão Exportar baixa um `.zip` com `SKILL.md`, `scripts/main.py` e `tests/cases.json`. Importar aceita só esses três arquivos, até 512 KB. Uma Skill importada chega desligada: leia o conteúdo antes de ativar.
