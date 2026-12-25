from django.apps import AppConfig


class AgendaConfig(AppConfig):
    name = "apps.agenda"

    def ready(self):
        from apps.agenda.services import CREATE, RESCHEDULE, create, reschedule
        from apps.policy.tools import Tool, register

        register(
            Tool(
                key=CREATE,
                label="Criar compromissos",
                description="Cria o compromisso descrito no pedido. Pode ser excluído à mão.",
                run=create,
            )
        )
        register(
            Tool(
                key=RESCHEDULE,
                label="Remarcar compromissos",
                description="Muda o horário de um compromisso escrito no Dephus.",
                run=reschedule,
            )
        )
