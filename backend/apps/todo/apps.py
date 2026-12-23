from django.apps import AppConfig


class TodoConfig(AppConfig):
    name = "apps.todo"

    def ready(self):
        from apps.policy.tools import Tool, register
        from apps.todo.services import RESCHEDULE, reschedule

        register(
            Tool(
                key=RESCHEDULE,
                label="Reagendar tarefas atrasadas",
                description="Muda o prazo das tarefas listadas. Pode ser desfeito à mão.",
                run=reschedule,
            )
        )
