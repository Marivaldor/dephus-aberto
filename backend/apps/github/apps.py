from django.apps import AppConfig


class GithubConfig(AppConfig):
    name = "apps.github"

    def ready(self):
        from apps.github.code import PULL, PUSH, queue_branch, queue_pull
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
        register(
            Tool(
                key=PUSH,
                label="Enviar um ramo ao GitHub",
                description="Cria um ramo novo com as alterações mostradas. O principal não muda. "
                "As automações do repositório podem rodar o código do ramo.",
                run=queue_branch,
                external=True,
            )
        )
        register(
            Tool(
                key=PULL,
                label="Abrir pull request no GitHub",
                description="Abre o pull request mostrado. Quem segue o repositório é avisado. "
                "O merge continua sendo feito por você, no GitHub.",
                run=queue_pull,
                external=True,
            )
        )
