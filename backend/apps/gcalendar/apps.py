from django.apps import AppConfig


class GoogleCalendarConfig(AppConfig):
    name = "apps.gcalendar"

    def ready(self):
        from apps.gcalendar.services import CREATE, queue_event
        from apps.policy.tools import Tool, register

        register(
            Tool(
                key=CREATE,
                label="Criar compromissos no Google Agenda",
                description="Cria o compromisso mostrado no pedido, sem convidados. Quem tem "
                "acesso ao calendário pode vê-lo.",
                run=queue_event,
                external=True,
            )
        )
