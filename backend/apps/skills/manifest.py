"""Lê e confere o SKILL.md: cabeçalho YAML com os campos abaixo e instruções em Markdown.

`name` e `description` seguem o formato aberto de Agent Skills (https://agentskills.io).
`inputs`, `outputs` e `permissions` são do Dephus.
"""

import json
import re
from datetime import date
from functools import lru_cache
from typing import Annotated, Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, create_model, model_validator

MAX_DOCUMENT = 40_000
MAX_SCRIPT = 60_000
MAX_TESTS = 20
FIELD_NAME = r"^[a-z][a-z0-9_]{0,39}$"

PERMISSIONS = {
    "tarefas": "Ler as tarefas em aberto deste contexto",
    "agenda": "Ler os compromissos dos próximos 60 dias deste contexto",
}
_TYPES = {
    "text": Annotated[str, Field(max_length=20_000)],
    "number": Annotated[float, Field(allow_inf_nan=False)],
    "integer": int,
    "boolean": bool,
    "date": Annotated[date, Field(strict=False)],
    "list": Annotated[list[Any], Field(max_length=1000)],
}


class Invalid(Exception):
    """O motivo é mostrado ao dono."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class FieldSpec(_Strict):
    type: Literal["text", "number", "integer", "boolean", "date", "list"]
    description: str = Field(default="", max_length=300)
    required: bool = True
    options: list[str] | None = Field(default=None, min_length=1, max_length=30)

    @model_validator(mode="after")
    def _options_are_text(self):
        if self.options and self.type != "text":
            raise ValueError("options só vale para o tipo text.")
        return self

    def annotation(self):
        return Literal[tuple(self.options)] if self.options else _TYPES[self.type]


FieldName = Annotated[str, Field(pattern=FIELD_NAME)]


class Manifest(_Strict):
    name: str = Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=40)
    description: str = Field(min_length=10, max_length=1024)
    inputs: dict[FieldName, FieldSpec] = Field(default={}, max_length=20)
    outputs: dict[FieldName, FieldSpec] = Field(default={}, max_length=20)
    permissions: list[Literal["tarefas", "agenda"]] = Field(default=[], max_length=2)
    dependencies: list[str] = Field(default=[])
    # Campos do formato aberto, aceitos e sem efeito aqui.
    license: str = Field(default="", max_length=500)
    compatibility: str = Field(default="", max_length=500)
    metadata: dict[str, Any] = Field(default={}, max_length=20)

    @model_validator(mode="after")
    def _no_dependencies(self):
        if self.dependencies:
            raise ValueError(
                "dependências externas não são aceitas: o script usa só a biblioteca padrão."
            )
        return self


class TestCase(_Strict):
    name: str = Field(min_length=1, max_length=120)
    input: dict[str, Any] = {}
    data: dict[Literal["tarefas", "agenda"], list[dict[str, Any]]] = {}
    expect: dict[str, Any]


class _SafeLoader(yaml.SafeLoader):
    """Sem âncoras: poucas linhas delas viram gigabytes ao serem expandidas."""

    def compose_node(self, parent, index):
        if self.check_event(yaml.AliasEvent):
            raise Invalid("O cabeçalho do SKILL.md não pode usar âncoras do YAML.")
        return super().compose_node(parent, index)


def explain(exc: ValidationError) -> str:
    lines = []
    for error in exc.errors()[:5]:
        place = ".".join(str(part) for part in error["loc"])
        message = error["msg"].removeprefix("Value error, ")
        lines.append(f"{place}: {message}" if place else message)
    return "; ".join(lines)


@lru_cache(maxsize=64)
def parse(document: str) -> tuple[Manifest, str]:
    """Devolve o cabeçalho conferido e as instruções."""
    if len(document) > MAX_DOCUMENT:
        raise Invalid(f"O SKILL.md passa de {MAX_DOCUMENT} caracteres.")
    found = re.fullmatch(r"\s*---\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n(.*))?", document, re.DOTALL)
    if not found:
        raise Invalid("O SKILL.md precisa começar com um cabeçalho entre duas linhas ---.")
    try:
        header = yaml.load(found[1], Loader=_SafeLoader)  # noqa: S506 (deriva do SafeLoader)
        # Datas do YAML e afins não têm forma em JSON: recusa em vez de adivinhar.
        json.dumps(header, allow_nan=False)
    except yaml.YAMLError as exc:
        line = getattr(getattr(exc, "problem_mark", None), "line", 0) + 2
        raise Invalid(f"O cabeçalho do SKILL.md tem um erro perto da linha {line}.") from exc
    except (TypeError, ValueError, RecursionError) as exc:
        raise Invalid("O cabeçalho do SKILL.md tem um valor que não é aceito.") from exc
    try:
        manifest = Manifest.model_validate(header)
    except ValidationError as exc:
        raise Invalid(f"Cabeçalho do SKILL.md: {explain(exc)}") from exc
    return manifest, (found[2] or "").strip()


def parse_tests(tests, manifest: Manifest) -> list[dict]:
    if not isinstance(tests, list) or len(tests) > MAX_TESTS:
        raise Invalid(f"Os testes são uma lista com até {MAX_TESTS} casos.")
    cases = []
    for number, test in enumerate(tests, 1):
        try:
            case = TestCase.model_validate(test)
        except ValidationError as exc:
            raise Invalid(f"Teste {number}: {explain(exc)}") from exc
        extra = set(case.data) - set(manifest.permissions)
        if extra:
            raise Invalid(f"Teste {number}: a permissão {extra.pop()} não está no SKILL.md.")
        cases.append(case.model_dump())
    return cases


def _model(fields: dict[str, FieldSpec], name: str) -> type[BaseModel]:
    # Nome interno neutro: um campo chamado "copy" ou "json" não colide com o pydantic.
    definitions = {
        f"field_{number}": (
            spec.annotation() if spec.required else spec.annotation() | None,
            Field(
                default=... if spec.required else None,
                alias=key,
                description=spec.description or None,
            ),
        )
        for number, (key, spec) in enumerate(fields.items())
    }
    return create_model(name, __config__=ConfigDict(extra="forbid", strict=True), **definitions)


def input_schema(manifest: Manifest) -> dict:
    schema = _model(manifest.inputs, "Entrada").model_json_schema(by_alias=True)
    return {"properties": {}, **schema}


def check(fields: dict[str, FieldSpec], values: Any, name: str) -> dict:
    """Confere tipos e campos. Datas voltam como texto AAAA-MM-DD."""
    try:
        return _model(fields, name).model_validate(values).model_dump(mode="json", by_alias=True)
    except ValidationError as exc:
        raise Invalid(f"{name}: {explain(exc)}") from exc
