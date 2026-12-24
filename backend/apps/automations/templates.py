"""Modelos prontos. Escolher um só preenche o editor: nada é criado nem ligado."""

WEEKLY = {"type": "horario", "month_day": None}


def _template(key, label, description, context, **definition):
    return {
        "key": key,
        "label": label,
        "description": description,
        "context": context,
        "definition": {"name": label, "conditions": [], **definition},
        "link": "",
        "blocked": "",
    }


def _elsewhere(key, label, description, link="", blocked=""):
    return {
        "key": key,
        "label": label,
        "description": description,
        "context": "",
        "definition": None,
        "link": link,
        "blocked": blocked,
    }


TEMPLATES = [
    _elsewhere(
        "resumo-do-dia",
        "Resumo do dia e conflitos de agenda",
        "Todos os dias às 07:30. Reúne todos os contextos e já tem lugar próprio.",
        link="/monitoramento#resumo",
    ),
    _template(
        "semana",
        "Pendências da semana",
        "Segunda às 08:00: tarefas atrasadas, com prazo e sem prazo.",
        "profissional",
        trigger={**WEEKLY, "weekdays": [0], "time": "08:00"},
        actions=[{"type": "relatorio", "report": "semana"}],
    ),
    _template(
        "fechamento",
        "Painel semanal de TI",
        "Sexta às 16:00: entregas, decisões, bloqueios e aprovações.",
        "profissional",
        trigger={**WEEKLY, "weekdays": [4], "time": "16:00"},
        actions=[{"type": "relatorio", "report": "fechamento"}],
    ),
    _template(
        "paradas",
        "Demanda sem atualização",
        "Quando uma tarefa para por cinco dias: mostra a última atividade e sugere uma revisão.",
        "profissional",
        trigger={"type": "situacao", "collector": "tarefas-paradas"},
        actions=[
            {"type": "relatorio", "report": "paradas"},
            {"type": "tarefa", "title": "Revisar demandas paradas", "notes": "", "due_in_days": 1},
        ],
    ),
    _template(
        "disco",
        "Disco do servidor cheio",
        "Acima do limite do Monitoramento, de 85%: monta um diagnóstico, sem apagar nada.",
        "infraestrutura",
        trigger={"type": "situacao", "collector": "disco"},
        actions=[{"type": "relatorio", "report": "servidor"}],
    ),
    _template(
        "lembrete",
        "Lembrete de compromisso",
        "30 minutos antes de cada compromisso confirmado.",
        "pessoal",
        trigger={"type": "compromisso", "minutes": 30},
        actions=[{"type": "aviso", "title": "Compromisso em breve", "body": ""}],
    ),
    _template(
        "issues",
        "Issues por prioridade",
        "Segunda às 08:00: issues dos repositórios do contexto, revisões e testes com falha.",
        "desenvolvimento",
        trigger={**WEEKLY, "weekdays": [0], "time": "08:00"},
        actions=[{"type": "relatorio", "report": "github"}],
    ),
    _elsewhere(
        "nota-fiscal",
        "Nova nota fiscal da Empresa",
        "Extrai os dados, confere duplicidade e prepara um rascunho.",
        blocked="Depende do acesso de escrita ao ERP, previsto para a Fase 3.",
    ),
    _elsewhere(
        "arte-pendente",
        "Entrega próxima com arte pendente",
        "Mostra o pedido, o prazo e a ação, sem contatar o cliente.",
        blocked="Depende do acesso ao ERP, previsto para a Fase 3.",
    ),
]
