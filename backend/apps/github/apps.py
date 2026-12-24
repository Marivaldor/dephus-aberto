from django.apps import AppConfig


class GithubConfig(AppConfig):
    name = "apps.github"

    def ready(self):
        from apps.github.services import COMMENT, CREATE_ISSUE, queue_comment, queue_issue
        from apps.policy.tools import Tool, register

        register(
            Tool(
                key=CREATE_ISSUE,
                label="Criar issues no GitHub",
                description="Cria a issue mostrada no pedido. Quem segue o repositório é avisado.",
                run=queue_issue,
                external=True,
            )
        )
        register(
            Tool(
                key=COMMENT,
                label="Comentar no GitHub",
                description="Publica o comentário mostrado no pedido. Quem participa é avisado.",
                run=queue_comment,
                external=True,
            )
        )
