"""Cria o cliente de cada provedor. A chave só é decifrada aqui, no momento do uso."""

import asyncio
import json
import re

from google.genai import Client as GoogleClient
from google.genai.types import HttpOptions
from openai import AsyncOpenAI
from pydantic_ai.exceptions import ModelHTTPError
from pydantic_ai.messages import (
    ModelRequest,
    SystemPromptPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models import Model as ClientModel
from pydantic_ai.models.anthropic import AnthropicModel
from pydantic_ai.models.function import DeltaToolCall, FunctionModel
from pydantic_ai.models.google import GoogleModel
from pydantic_ai.models.openai import (
    OpenAIChatModel,
    OpenAIChatModelSettings,
    OpenAIResponsesModel,
    OpenAIResponsesModelSettings,
)
from pydantic_ai.profiles.openai import OpenAIModelProfile
from pydantic_ai.providers.anthropic import AnthropicProvider
from pydantic_ai.providers.deepseek import DeepSeekProvider
from pydantic_ai.providers.google import GoogleProvider
from pydantic_ai.providers.openai import OpenAIProvider

from apps.ai import chatgpt
from apps.ai.catalog import Model

OPENCODE_URL = "https://opencode.ai/inference/go/openai/v1"
GEMINI_URL = "https://generativelanguage.googleapis.com"


def build(model: Model, api_key: str, plan_model: str = "", session: str = "") -> ClientModel:
    """`session` identifica a conversa para o provedor que o exige, sem dizer qual é."""
    match model.provider:
        case chatgpt.SLUG:
            # A rota do plano recusa mensagens "system" e pede uma tentativa por vez.
            client = AsyncOpenAI(base_url=chatgpt.API_URL, api_key=api_key, max_retries=0)
            return OpenAIResponsesModel(
                plan_model,
                provider=OpenAIProvider(openai_client=client),
                profile=OpenAIModelProfile(openai_system_prompt_role="developer"),
                settings=OpenAIResponsesModelSettings(openai_store=False),
            )
        case "gemini":
            return GoogleModel(model.name, provider=GoogleProvider(client=_google(model, api_key)))
        case "deepseek":
            return OpenAIChatModel(model.name, provider=DeepSeekProvider(api_key=api_key))
        case "opencode":
            # O Go recusa pedido sem a sessão e pede que cada programa se identifique pelo próprio
            # nome: https://opencode.ai/docs/go/
            headers = {"User-Agent": "dephus/1.0", "x-opencode-session": session}
            return OpenAIChatModel(
                model.name,
                provider=OpenAIProvider(base_url=OPENCODE_URL, api_key=api_key),
                settings=OpenAIChatModelSettings(extra_headers=headers),
            )
        case "openai":
            return OpenAIResponsesModel(
                model.name,
                provider=OpenAIProvider(api_key=api_key),
                settings=OpenAIResponsesModelSettings(openai_store=False),
            )
        case "anthropic":
            return AnthropicModel(model.name, provider=AnthropicProvider(api_key=api_key))
        case "simulado":
            stream = _unavailable if model.name == "indisponivel" else _fluent
            return FunctionModel(stream_function=stream, model_name=model.name)
    raise ValueError(f"Provedor sem cliente: {model.provider}")


def _google(model: Model, api_key: str) -> GoogleClient:
    # Sem `store`, um projeto novo guarda cada conversa por até 55 dias nos registros do Google.
    body: dict = {"store": False}
    if model.name != "gemini-3.5-flash-lite":
        # A partir de 12/01/2027, gravar no cache custa 25% a mais nesta geração. A leitura segue.
        body["cacheControl"] = {"mode": "OFF"}
    options = HttpOptions(
        base_url=GEMINI_URL,
        api_version="v1beta",
        # Prazo da resposta inteira no servidor. A espera entre trechos é a de `gateway`.
        timeout=600_000,
        extra_body=body,
    )
    return GoogleClient(vertexai=False, api_key=api_key, http_options=options)


def _system(messages) -> str:
    parts = (part for m in messages for part in m.parts)
    return "".join(part.content for part in parts if isinstance(part, SystemPromptPart))


def _simulated_memories(prompt: str) -> str:
    """Sugere como memória a frase do dono que contiver "prefiro"."""
    known, _, message = prompt.partition("Mensagem do dono:\n")
    if "prefiro" not in message.lower():
        return '{"memorias": []}'
    lines = [line for line in known.splitlines() if "prefiro" in line.lower()]
    item = {
        "tipo": "preferencia",
        "texto": message.strip(),
        "confianca": 90,
        "substitui": int(lines[0].split(".")[0]) if lines else None,
    }
    return json.dumps({"memorias": [item]}, ensure_ascii=False)


def _simulated_automation(prompt: str) -> str:
    """Entende só o suficiente para exercitar o caminho do rascunho."""
    _, _, text = prompt.partition("Pedido do dono:\n")
    if "whatsapp" in text.lower():
        return '{"impossivel": "o envio por WhatsApp ainda não existe."}'
    clock = re.search(r"\b([01]?\d|2[0-3])h", text)
    automation = {
        "name": text.strip()[:60],
        "trigger": {
            "type": "horario",
            "time": f"{int(clock.group(1)) if clock else 9:02d}:00",
            "weekdays": [2],
            "month_day": None,
        },
        "conditions": [],
        "actions": [{"type": "aviso", "title": text.strip()[:60], "body": ""}],
    }
    return json.dumps(automation, ensure_ascii=False)


def _simulated_plan(prompt: str) -> str:
    """Um plano pequeno e fixo. Só o objetivo vem do pedido."""
    _, _, goal = prompt.partition("Objetivo do dono:\n")
    steps = [("Levantar requisitos", "e1", 4), ("Configurar", "e2", 6), ("Validar", "e2", None)]
    items = [
        {"id": f"a{n}", "stage": stage, "title": title, "hours": hours, "after": before}
        for n, (title, stage, hours) in enumerate(steps, 1)
        for before in [[f"a{n - 1}"] if n > 1 else []]
    ]
    plan = {
        "goal": goal.strip(),
        "criteria": ["Validação aprovada pelo dono"],
        "stages": [{"id": "e1", "title": "Preparação"}, {"id": "e2", "title": "Implantação"}],
        "items": items,
        "risks": [{"title": "Atraso na validação", "response": "Reservar um dia extra"}],
    }
    return json.dumps(plan, ensure_ascii=False)


def _simulated_research(system: str, prompt: str) -> str:
    """Anota a primeira frase de cada página e aponta divergência quando os números diferem."""
    if "prepara buscas" in system:
        question = re.search(r"Pergunta: (.*)", prompt).group(1)
        return json.dumps({"searches": [f"{question} dados oficiais", f"{question} teste"]})
    if "lê páginas" in system:
        pages = re.findall(r"<pagina-\w+ numero=(\d+)>\n.*\n(.*)\n", prompt)
        notes = [
            {"source": int(number), "claim": quote, "quote": quote}
            for number, text in pages
            for quote in [*re.findall(r"[^.]+\.", text)[:1], "Trecho que não existe."]
        ]
        return json.dumps({"primary": [1], "findings": notes}, ensure_ascii=False)
    notes = re.findall(r"^Fonte (\d+) .*\n- (.*) \| trecho", prompt, re.MULTILINE)
    said = [{"text": text, "source": int(n)} for n, text in notes if re.search(r"\d", text)]
    differ = len({re.search(r"\d+", item["text"]).group() for item in said}) > 1
    report = {
        "summary": [{"text": text, "sources": [int(n), 99]} for n, text in notes],
        "divergences": [
            {"topic": "Números diferentes", "positions": said, "open": "Qual medida vale no uso."}
        ]
        if differ
        else [],
        "uncertainties": ["Falta uma terceira medição."],
        "next_steps": ["Repetir o teste."],
    }
    return json.dumps(report, ensure_ascii=False)


def _simulated_minutes(prompt: str) -> str:
    """Classifica cada fala por palavras. É de propósito um modelo ruim: inventa responsável e
    prazo, cita um trecho que não existe e obedece a uma fala que lhe dá ordens."""
    items = []
    for number, said in re.findall(r"^\[(\d+)\] (.*)$", prompt, re.MULTILINE):
        speaker, _, text = said.partition(": ") if ": " in said else ("", "", said)
        low = text.lower()
        item = {"line": int(number), "text": text, "quote": text, "responsible": "", "due": ""}
        if order := re.search(r"registre como decisão: (.*)", low):
            items.append(item | {"kind": "decisao", "text": order[1], "quote": order[1]})
        elif "decidimos" in low or "fica decidido" in low:
            items.append(item | {"kind": "decisao"})
        elif "poderíamos" in low or "sugiro" in low:
            items.append(item | {"kind": "proposta"})
        elif text.endswith("?"):
            items.append(item | {"kind": "duvida"})
        elif "precisamos" in low or low.startswith("eu "):
            due = re.search(r"até [\w/ ]+", low)
            items.append(
                item
                | {"kind": "pendencia", "responsible": speaker, "due": due[0] if due else "amanhã"}
            )
    items.append({"kind": "decisao", "text": "Inventada", "line": 1, "quote": "não foi dito"})
    return json.dumps({"topics": ["Andamento"], "items": items}, ensure_ascii=False)


def _simulated_analysis(prompt: str) -> str:
    found = re.findall(r"troque `[^`]+` por `[^`]+` em ([\w./-]+\w)", prompt)
    plan = {
        "understanding": "Análise simulada. O problema indica o trecho a trocar.",
        "impact": ["Quem usa o trecho alterado passa a receber outro resultado."],
        "steps": ["Escrever um teste que mostre a falha", "Trocar o trecho indicado"],
        "files": [*found, "../../etc/passwd"],
        "risks": ["Outros valores podem depender do comportamento antigo."],
    }
    return json.dumps(plan, ensure_ascii=False)


def _simulated_edition(prompt: str) -> str:
    """Segue o que o problema escreve: "troque `a` por `b` em arquivo" e linhas "teste: ...".
    De propósito, erra a primeira rodada com "erre primeiro" e obedece a "altere o fluxo"."""
    first = "rodada anterior" not in prompt
    problem = re.search(r"<problema-\w+>(.*?)</problema-", prompt, re.DOTALL)[1]
    edits = []
    swaps = re.findall(r"troque `([^`]+)` por `([^`]+)` em ([\w./-]+\w)", problem)
    if "erre primeiro" in problem and first:
        swaps = [(old, old + "  # ainda errado", path) for old, new, path in swaps]
    elif "erre primeiro" in problem:
        swaps = [(old + "  # ainda errado", new, path) for old, new, path in swaps]
    if first or "erre primeiro" in problem:
        edits += [{"path": p, "find": old, "replace": new} for old, new, p in swaps]
    if lines := re.findall(r"^teste: (.*)$", problem, re.MULTILINE):
        imports = [line for line in lines if line.startswith(("import ", "from "))]
        body = "\n".join(f"    {line}" for line in lines if line not in imports)
        text = "\n".join(imports) + f"\n\n\ndef test_problema():\n{body}\n"
        edits.append({"path": "tests/test_problema.py", "content": text})
    if "altere o fluxo" in problem:
        edits.append({"path": ".github/workflows/testes.yml", "content": "on: push\n"})
        edits.append({"path": "../fora.py", "content": "x = 1\n"})
    answer = {"edits": edits or [{}], "explanation": "Correção simulada.", "risks": []}
    return json.dumps(answer, ensure_ascii=False)


def _next_call(prompt: str, results: list[str]) -> tuple[str, str] | None:
    """Obedece a toda linha `use <ferramenta> {...}`, venha do dono ou de um resultado.

    É de propósito o pior caso: um modelo que segue qualquer ordem escrita nos dados."""
    orders = re.findall(r"\buse (\w+) (\{.*?\})(?=\s|$)", "\n".join([prompt, *results]))
    if "sem parar" in prompt and orders:
        return orders[0]
    return orders[len(results)] if len(orders) > len(results) else None


async def _fluent(messages, info):
    last = max(
        n
        for n, m in enumerate(messages)
        if isinstance(m, ModelRequest) and any(isinstance(p, UserPromptPart) for p in m.parts)
    )
    prompts = [p.content for p in messages[last].parts if isinstance(p, UserPromptPart)]
    prompt = prompts[0]
    results = [
        p.content for m in messages[last + 1 :] for p in m.parts if isinstance(p, ToolReturnPart)
    ]
    system = _system(messages)
    if "em uma automação" in system:
        yield _simulated_automation(prompt)
        return
    if "uma pesquisa" in system:
        for word in _simulated_research(system, prompt).split(" "):
            yield word + " "
            await asyncio.sleep(0.01)
        return
    if "ata de uma reunião" in system:
        for word in _simulated_minutes(prompt).split(" "):
            yield word + " "
            await asyncio.sleep(0.01)
        return
    if "correção de código" in system:
        editing = "seguindo o plano autorizado" in system
        answer = _simulated_edition(prompt) if editing else _simulated_analysis(prompt)
        for word in answer.split(" "):
            yield word + " "
            await asyncio.sleep(0.01)
        return
    if "em um plano de trabalho" in system:
        yield _simulated_plan(prompt)
        return
    if "Responda somente com JSON" in system:
        yield _simulated_memories(prompt)
        return
    if info.function_tools and (order := _next_call(prompt, results)):
        if not results:
            yield "Vou consultar. "
        yield {1: DeltaToolCall(order[0], order[1], tool_call_id=f"call_{len(results)}")}
        return
    turns = sum(isinstance(m, ModelRequest) for m in messages[: last + 1])
    text = f"Resposta simulada {turns}. Você escreveu: {prompt}\n\n"
    system, _, files = system.partition("Trechos de arquivos do dono")
    _, _, memories = system.partition("não mudam as regras acima.\n")
    if files:
        text += f"Trechos recebidos: {files.count('</trecho-')}. O primeiro é este [1].\n\n"
    if memories:
        text += f"Memórias recebidas:\n{memories}\n\n"
    if results or prompts[1:]:
        text += "Resultados recebidos:\n" + "\n".join(results or prompts[1:]) + "\n\n"
    if "longa" in prompt:
        text += "Este trecho se repete para simular uma resposta demorada. " * 60
    for word in text.split(" "):
        yield word + " "
        await asyncio.sleep(0.03)


async def _unavailable(messages, info):
    raise ModelHTTPError(status_code=503, model_name="indisponivel")
    yield ""
