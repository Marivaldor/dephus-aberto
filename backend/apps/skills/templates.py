"""Pontos de partida para o editor. Todos os dados dos testes são fictícios."""

_MARGIN = """---
name: preco-de-venda
description: >-
  Calcula o preço de venda a partir do custo, da margem desejada e das taxas. Use quando o
  dono perguntar por quanto vender um produto.
inputs:
  custo: {type: number, description: Custo do produto em reais}
  margem: {type: number, description: Margem sobre a venda em por cento}
  taxas: {type: number, description: Taxas sobre a venda em por cento, required: false}
outputs:
  preco: {type: number}
  lucro: {type: number}
permissions: []
---
Preço = custo dividido por (1 - margem - taxas). O lucro já desconta as taxas.
"""
_MARGIN_SCRIPT = """from decimal import ROUND_HALF_UP, Decimal


def run(entrada, dados):
    custo = Decimal(str(entrada["custo"]))
    margem = Decimal(str(entrada["margem"])) / 100
    taxas = Decimal(str(entrada["taxas"] or 0)) / 100
    if custo < 0 or margem + taxas >= 1:
        raise ValueError("margem e taxas precisam somar menos de 100%")
    centavos = Decimal("0.01")
    preco = (custo / (1 - margem - taxas)).quantize(centavos, ROUND_HALF_UP)
    lucro = (preco * (1 - taxas) - custo).quantize(centavos, ROUND_HALF_UP)
    return {"preco": float(preco), "lucro": float(lucro)}
"""
_LOAD = """---
name: carga-da-semana
description: >-
  Mostra quantas tarefas vencem em cada um dos próximos 7 dias e quais já atrasaram. Use
  quando o dono quiser planejar a semana.
inputs:
  hoje: {type: date, description: Data de referência}
outputs:
  atrasadas: {type: list}
  por_dia: {type: list}
permissions: [tarefas]
---
Conta as tarefas em aberto por dia de prazo.
"""
_LOAD_SCRIPT = """from collections import Counter
from datetime import date, timedelta


def run(entrada, dados):
    hoje = date.fromisoformat(entrada["hoje"])
    com_prazo = [t for t in dados["tarefas"] if t["prazo"]]
    contagem = Counter(t["prazo"] for t in com_prazo)
    dias = [(hoje + timedelta(days=n)).isoformat() for n in range(7)]
    return {
        "atrasadas": [t["titulo"] for t in com_prazo if t["prazo"] < dias[0]],
        "por_dia": [{"dia": dia, "tarefas": contagem[dia]} for dia in dias if contagem[dia]],
    }
"""
_MINUTES = """---
name: ata-de-reuniao
description: >-
  Organiza anotações soltas de uma reunião em uma ata. Use quando o dono colar anotações e
  pedir uma ata.
---
Monte a ata com estas partes, nesta ordem:

1. Assunto, data e participantes citados.
2. Decisões, uma por linha.
3. Pendências, com responsável e prazo. Escreva "a definir" quando a anotação não disser.
4. Dúvidas em aberto.

Use só o que está nas anotações. Não complete nomes, datas ou valores por conta própria.
"""

TEMPLATES = [
    {
        "name": "Preço de venda",
        "about": "Cálculo com script, sem acesso a dados.",
        "document": _MARGIN,
        "script": _MARGIN_SCRIPT,
        "tests": [
            {
                "name": "Margem de 30% e taxas de 10%",
                "input": {"custo": 60, "margem": 30, "taxas": 10},
                "data": {},
                "expect": {"preco": 100, "lucro": 30},
            },
            {
                "name": "Sem taxas",
                "input": {"custo": 50, "margem": 50},
                "data": {},
                "expect": {"preco": 100, "lucro": 50},
            },
        ],
    },
    {
        "name": "Carga da semana",
        "about": "Script que lê as tarefas em aberto do contexto.",
        "document": _LOAD,
        "script": _LOAD_SCRIPT,
        "tests": [
            {
                "name": "Uma atrasada e duas no mesmo dia",
                "input": {"hoje": "2026-03-02"},
                "data": {
                    "tarefas": [
                        {"titulo": "Conferir estoque", "prazo": "2026-02-27"},
                        {"titulo": "Enviar relatório", "prazo": "2026-03-04"},
                        {"titulo": "Revisar contrato", "prazo": "2026-03-04"},
                        {"titulo": "Sem data", "prazo": None},
                    ]
                },
                "expect": {
                    "atrasadas": ["Conferir estoque"],
                    "por_dia": [{"dia": "2026-03-04", "tarefas": 2}],
                },
            }
        ],
    },
    {
        "name": "Ata de reunião",
        "about": "Só instruções, sem script.",
        "document": _MINUTES,
        "script": "",
        "tests": [],
    },
]
