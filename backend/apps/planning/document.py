"""Formato de um plano. É conferido ao gravar, venha do dono ou de um rascunho da IA."""

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

MAX_ITEMS = 200

Text = Annotated[str, StringConstraints(strip_whitespace=True)]
Key = Annotated[str, StringConstraints(pattern=r"^[a-z0-9-]{1,40}$")]
Title = Annotated[Text, Field(min_length=1, max_length=200)]


class Invalid(Exception):
    """O texto é mostrado ao dono."""


class _Part(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Stage(_Part):
    id: Key
    title: Title
    deliverable: Annotated[Text, Field(max_length=500)] = ""


class Item(_Part):
    id: Key
    stage: Key
    title: Title
    responsible: Annotated[Text, Field(max_length=120)] = ""
    hours: Annotated[float, Field(ge=0.5, le=400)] | None = None
    start: date | None = None
    due: date | None = None
    priority: Literal["alta", "media", "baixa"] = "media"
    after: Annotated[list[Key], Field(max_length=20)] = []
    criterion: Annotated[Text, Field(max_length=500)] = ""


class Risk(_Part):
    title: Title
    response: Annotated[Text, Field(max_length=500)] = ""


class Document(_Part):
    goal: Annotated[Text, Field(max_length=2000)] = ""
    criteria: Annotated[list[Title], Field(max_length=20)] = []
    capacity: Annotated[float, Field(ge=0.5, le=12)] = 4  # horas por dia útil
    stages: Annotated[list[Stage], Field(min_length=1, max_length=30)]
    items: Annotated[list[Item], Field(max_length=MAX_ITEMS)] = []
    risks: Annotated[list[Risk], Field(max_length=30)] = []

    def dump(self) -> dict:
        return self.model_dump(mode="json")


_WHERE = {"stages": "Etapa", "items": "Atividade", "risks": "Risco", "criteria": "Critério"}

_PROBLEMS = {
    "missing": "falta preencher.",
    "string_too_short": "não pode ficar vazio.",
    "string_too_long": "o texto é longo demais.",
    "too_long": "há itens demais.",
    "too_short": "precisa de pelo menos um item.",
    "extra_forbidden": "este campo não existe.",
}


def parse(data) -> Document:
    try:
        document = Document.model_validate(data)
    except ValidationError as exc:
        error = exc.errors()[0]
        path = [str(part + 1) if isinstance(part, int) else part for part in error["loc"]]
        if path:
            path[0] = _WHERE.get(path[0], path[0])
        problem = _PROBLEMS.get(error["type"], "o valor não é aceito.")
        raise Invalid(f"{' '.join(path) or 'Plano'}: {problem}") from exc
    stages = {stage.id for stage in document.stages}
    items = {item.id: item for item in document.items}
    if len(stages) != len(document.stages) or len(items) != len(document.items):
        raise Invalid("Há identificadores repetidos no plano.")
    if stages & items.keys():
        raise Invalid("Uma etapa e uma atividade não podem ter o mesmo identificador.")
    for item in document.items:
        if item.stage not in stages:
            raise Invalid(f"A atividade {item.title} está em uma etapa que não existe.")
        if missing := [key for key in item.after if key not in items]:
            raise Invalid(f"A atividade {item.title} depende de {missing[0]}, que não existe.")
        if item.start and item.due and item.start > item.due:
            raise Invalid(f"A atividade {item.title} termina antes de começar.")
    in_order(document)
    return document


def in_order(document: Document) -> list[Item]:
    """Atividades com as dependências sempre antes. Recusa ciclos."""
    waiting, done, ordered = list(document.items), set(), []
    while waiting:
        ready = [item for item in waiting if done.issuperset(item.after)]
        if not ready:
            names = ", ".join(item.title for item in waiting[:3])
            raise Invalid(f"Há uma dependência circular entre: {names}.")
        ordered += ready
        done.update(item.id for item in ready)
        waiting = [item for item in waiting if item.id not in done]
    return ordered
