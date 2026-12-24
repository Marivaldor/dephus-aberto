from datetime import datetime

from apps.agenda.models import Event

CREATE = "agenda.criar"


def create(context, arguments) -> str:
    event = Event.objects.create(
        owner_id=context.owner_id,
        context=context,
        title=arguments["titulo"],
        starts_at=datetime.fromisoformat(arguments["inicio"]),
        ends_at=datetime.fromisoformat(arguments["fim"]),
        location=arguments["local"],
    )
    return f"Compromisso criado: {event.title}."
