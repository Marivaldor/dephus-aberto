"""Formato de uma automação. Lista fechada: nada aqui aceita comando, código ou endereço."""

from datetime import time
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    field_validator,
    model_validator,
)

from apps.automations.measures import MEASURES
from apps.automations.reports import REPORTS
from apps.heartbeat.collectors import COLLECTORS

SYSTEM_CONTEXT = "infraestrutura"
WEEKDAYS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]


class Invalid(Exception):
    """Definição recusada. O texto é mostrado ao dono."""


def _text(maximum: int, minimum: int = 1):
    return Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=minimum, max_length=maximum)
    ]


class _Part(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Schedule(_Part):
    """Dias da semana (0 é segunda) ou um dia do mês, no fuso de Brasília."""

    type: Literal["horario"]
    time: Annotated[str, StringConstraints(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")]
    weekdays: list[Annotated[int, Field(ge=0, le=6)]] = []
    month_day: Annotated[int, Field(ge=1, le=31)] | None = None

    @field_validator("weekdays")
    @classmethod
    def _unique(cls, value):
        return sorted(set(value))

    @model_validator(mode="after")
    def _one_kind(self):
        if bool(self.weekdays) == bool(self.month_day):
            raise ValueError("escolha os dias da semana ou um dia do mês")
        return self

    @property
    def clock(self) -> time:
        return time.fromisoformat(self.time)

    def describe(self) -> str:
        if self.month_day:
            last = ", ou no último dia dos meses mais curtos" if self.month_day > 28 else ""
            return f"Todo dia {self.month_day} do mês às {self.time}{last}"
        if len(self.weekdays) == 7:
            return f"Todos os dias às {self.time}"
        if self.weekdays == [0, 1, 2, 3, 4]:
            return f"De segunda a sexta às {self.time}"
        names = [WEEKDAYS[day] for day in self.weekdays]
        days = ", ".join(names[:-1]) + (" e " if names[1:] else "") + names[-1]
        return f"Toda semana, {days}, às {self.time}"


class Situation(_Part):
    """Uma situação que o monitoramento abriu ou que piorou."""

    type: Literal["situacao"]
    collector: str

    @field_validator("collector")
    @classmethod
    def _known(cls, value):
        if value not in COLLECTORS:
            raise ValueError("situação desconhecida")
        return value

    def describe(self) -> str:
        return f"Quando o monitoramento apontar: {COLLECTORS[self.collector].label}"


class Upcoming(_Part):
    type: Literal["compromisso"]
    minutes: Annotated[int, Field(ge=5, le=1440)]

    def describe(self) -> str:
        return f"{self.minutes} minutos antes de cada compromisso confirmado"


class Condition(_Part):
    measure: str
    operator: Literal["minimo", "maximo"]
    value: Annotated[int, Field(ge=0, le=100000)]

    @field_validator("measure")
    @classmethod
    def _known(cls, value):
        if value not in MEASURES:
            raise ValueError("medida desconhecida")
        return value

    def holds(self, current: int) -> bool:
        return current >= self.value if self.operator == "minimo" else current <= self.value


class ReportAction(_Part):
    type: Literal["relatorio"]
    report: str

    @field_validator("report")
    @classmethod
    def _known(cls, value):
        if value not in REPORTS:
            raise ValueError("relatório desconhecido")
        return value


class NoticeAction(_Part):
    type: Literal["aviso"]
    title: _text(200)
    body: _text(1000, 0) = ""


class TaskAction(_Part):
    type: Literal["tarefa"]
    title: _text(200)
    notes: _text(2000, 0) = ""
    due_in_days: Annotated[int, Field(ge=0, le=365)] | None = None


Trigger = Annotated[Schedule | Situation | Upcoming, Field(discriminator="type")]
Action = Annotated[ReportAction | NoticeAction | TaskAction, Field(discriminator="type")]


class Definition(_Part):
    name: _text(120)
    trigger: Trigger
    conditions: Annotated[list[Condition], Field(max_length=5)] = []
    actions: Annotated[list[Action], Field(min_length=1, max_length=3)]


FIELDS = {
    "name": "nome",
    "trigger": "gatilho",
    "conditions": "condições",
    "actions": "ações",
    "time": "horário",
    "minutes": "minutos",
    "month_day": "dia do mês",
    "title": "título",
    "due_in_days": "prazo da tarefa",
    "value": "valor da condição",
}


def parse(data, context_slug: str) -> Definition:
    try:
        found = Definition.model_validate(data)
    except ValidationError as exc:
        first = exc.errors()[0]
        names = [FIELDS[part] for part in first["loc"] if part in FIELDS]
        where = ", ".join(dict.fromkeys(names)) or "formato"
        reason = str(first["ctx"]["error"]) if first["type"] == "value_error" else "valor inválido"
        raise Invalid(f"Confira {where}: {reason}.") from exc
    if context_slug != SYSTEM_CONTEXT:
        trigger = found.trigger
        if isinstance(trigger, Situation) and COLLECTORS[trigger.collector].system:
            raise Invalid("Situações do servidor só existem no contexto Infraestrutura.")
        reports = [a.report for a in found.actions if isinstance(a, ReportAction)]
        if any(REPORTS[key].system for key in reports):
            raise Invalid("O diagnóstico do servidor só existe no contexto Infraestrutura.")
    return found


def of(automation) -> Definition:
    fields = ("name", "trigger", "conditions", "actions")
    return parse({f: getattr(automation, f) for f in fields}, automation.context.slug)
