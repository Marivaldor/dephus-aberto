from apps.contexts.models import Context
from apps.core.db import data_scope

DEFAULT_CONTEXTS = [
    {"slug": "pessoal", "name": "Pessoal"},
    {
        "slug": "profissional",
        "name": "Profissional",
        "requires_authorization": True,
    },
    {"slug": "empresa", "name": "Empresa"},
    {"slug": "desenvolvimento", "name": "Desenvolvimento"},
    {"slug": "infraestrutura", "name": "Infraestrutura"},
]


def create_default_contexts(user) -> None:
    """Todo contexto nasce com IA externa bloqueada. O dono libera um a um."""
    with data_scope(user.pk):
        for position, data in enumerate(DEFAULT_CONTEXTS):
            Context.objects.get_or_create(
                owner=user, slug=data["slug"], defaults={**data, "position": position}
            )
