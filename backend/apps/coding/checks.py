"""Roda os testes da cópia no serviço `runner` e compara os resultados. O que não pôde rodar é
dito, nunca contado como aprovado."""

from apps.coding.project import is_test
from apps.skills import runner

BAD = ("falhou", "erro")
MAX_TESTS = 60


def run(files: dict[str, str]) -> dict:
    """{"note", "rows"}: `note` diz por que nada rodou, ou o que ficou de fora."""
    tests = sorted(path for path in files if is_test(path))
    if not tests:
        kinds = "Só há suporte a testes em Python, em arquivos test_*.py ou *_test.py."
        return {"note": f"Nenhum teste encontrado. {kinds}", "rows": []}
    result = runner.test(files, tests[:MAX_TESTS])
    if not result["ok"]:
        return {"note": f"Os testes não terminaram. {result.get('error', '')}"[:300], "rows": []}
    rows = [
        {key: str(row.get(key, ""))[:limit] for key, limit in _LIMITS}
        for row in result["output"]
        if isinstance(row, dict)
    ]
    left = len(tests) - MAX_TESTS
    return {"note": f"{left} arquivos de teste ficaram de fora." if left > 0 else "", "rows": rows}


_LIMITS = (("name", 200), ("outcome", 10), ("detail", 1500))


def failing(result: dict | None) -> list[dict]:
    return [row for row in (result or {}).get("rows", []) if row["outcome"] in BAD]


def verdict(before: dict | None, after: dict | None) -> dict:
    """Compara os mesmos testes sem e com a correção."""
    if before is None or after is None:
        return {"kind": "", "text": "", "fixed": [], "broken": []}
    old = {row["name"]: row["outcome"] for row in before["rows"]}
    new = {row["name"]: row["outcome"] for row in after["rows"]}
    fixed = [n for n, outcome in new.items() if outcome == "passou" and old.get(n) in BAD]
    failed = [n for n, outcome in new.items() if outcome in BAD]
    broken = [n for n in failed if old.get(n) == "passou"]
    broken += [n for n, outcome in old.items() if outcome == "passou" and n not in new]
    ran = any(outcome in ("passou", *BAD) for outcome in new.values())
    if not ran:
        kind, text = "sem_teste", "Nenhum teste pôde rodar. A correção não foi conferida."
    elif broken:
        kind, text = "quebrou", "A correção quebrou testes que passavam."
    elif failed:
        kind, text = "falha", "Ainda há testes falhando."
    elif fixed:
        kind, text = "corrigida", "A falha foi reproduzida e deixou de acontecer."
    else:
        kind, text = "sem_prova", "Os testes passam, mas nenhum deles mostrava a falha antes."
    return {"kind": kind, "text": text, "fixed": fixed, "broken": broken}
