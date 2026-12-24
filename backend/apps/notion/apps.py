from django.apps import AppConfig


class NotionConfig(AppConfig):
    name = "apps.notion"

    def ready(self):
        from apps.notion.services import CREATE, queue_page
        from apps.policy.tools import Tool, register

        register(
            Tool(
                key=CREATE,
                label="Criar páginas no Notion",
                description="Cria a página mostrada no pedido. Quem tem acesso ao destino pode "
                "vê-la.",
                run=queue_page,
                external=True,
            )
        )
