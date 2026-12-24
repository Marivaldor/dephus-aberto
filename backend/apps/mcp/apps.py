from django.apps import AppConfig


class McpConfig(AppConfig):
    name = "apps.mcp"

    def ready(self):
        from apps.mcp.services import USE, queue_call
        from apps.policy.tools import Tool, register

        register(
            Tool(
                key=USE,
                label="Usar ferramentas de servidores MCP",
                description="Envia ao servidor exatamente os dados mostrados no pedido. O que "
                "acontece depois depende dele.",
                run=queue_call,
                external=True,
            )
        )
