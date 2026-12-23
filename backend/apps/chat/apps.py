from django.apps import AppConfig


class ChatConfig(AppConfig):
    name = "apps.chat"

    def ready(self):
        from apps.chat.retention import CLEAN, clean
        from apps.policy.tools import Tool, register

        register(
            Tool(
                key=CLEAN,
                label="Excluir conversas antigas",
                description="Apaga de vez as conversas sem uso além do prazo de retenção.",
                run=clean,
                destructive=True,
            )
        )
