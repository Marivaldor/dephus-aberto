"""Leitura periódica, uma página por vez. As chamadas acontecem fora de transação, e cada gravação
confere antes se a conexão e a página ainda são as mesmas."""

import logging
from contextlib import contextmanager
from datetime import timedelta
from time import monotonic

from django.core.cache import cache
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.audit.services import record
from apps.contexts.models import Context
from apps.core.crypto import decrypt
from apps.core.db import data_scope
from apps.knowledge import services as knowledge
from apps.notion import content, outbox
from apps.notion.client import Client, Failure
from apps.notion.models import Connection, Kind, Page, Source, State, Status, Submission
from apps.notion.services import ORIGIN, Gone, drop, drop_submissions, lock, prune
from apps.policy import gate

logger = logging.getLogger(__name__)

EVERY = timedelta(minutes=30)
AGAIN = timedelta(minutes=5)  # depois de uma falha em uma página de dentro
ROUNDING = timedelta(minutes=2)  # o horário da última mudança vem arredondado ao minuto
BUDGET = 45  # segundos por rodada; o que faltar fica para a próxima
LOCK = 300
MAX_PAGES = 500  # por página de entrada
ROW_PAGES = MAX_PAGES // 100
MAX_LEVELS = 8
FULL = f"Só as primeiras {MAX_PAGES} páginas são lidas."


@contextmanager
def _shape():
    try:
        yield
    except (KeyError, TypeError, ValueError, AttributeError, IndexError) as exc:
        raise Failure("incerto", "O Notion devolveu uma resposta inesperada.") from exc


def _trashed(answer: dict) -> bool:
    return any(answer.get(k) for k in ("in_trash", "archived", "is_archived"))


def _moment(answer: dict):
    found = parse_datetime(answer["last_edited_time"])
    if found is None or timezone.is_naive(found):
        raise ValueError("Horário sem fuso.")
    return found


def _url(answer: dict) -> str:
    text = str(answer.get("url") or "")
    home = ("https://www.notion.so/", "https://app.notion.com/", "https://notion.so/")
    return text if text.startswith(home) and len(text) <= 2000 else ""


class _Reading:
    """O que uma visita trouxe de uma página ou base, ainda sem gravar."""

    def __init__(self, api: Client, page: Page):
        self.api, self.page, self.started = api, page, timezone.now()
        self.gone = False
        self.home = ""  # a página em que ela está de fato, se não for a esperada
        self.text: str | None = None  # None: não mudou
        self.rows: dict[str, object] | None = None  # linhas da base e quando mudaram
        self.children: list[content.Child] = []
        self.gap = ""
        self.data_source = ""
        self.kind = page.kind
        with _shape():
            about = self._about()
            if _trashed(about):
                if page.parent_id is None:
                    raise Failure("negado", "A página está na lixeira ou arquivada no Notion.")
                self.gone = True
                return
            self.reference = self._reference(about)
            if self.gone:
                return
            self.url = _url(about)
            self._base(about) if self.kind == Kind.BASE else self._page(about)

    def _about(self) -> dict:
        key = self.page.external_id
        if self.kind == Kind.UNKNOWN:  # o link não diz se é página ou base
            try:
                answer, self.kind = self.api.page(key), Kind.PAGE
                return answer
            except Failure as exc:
                if exc.kind not in ("negado", "recusado"):
                    raise
            answer, self.kind = self.api.database(key), Kind.BASE
            return answer
        return self.api.database(key) if self.kind == Kind.BASE else self.api.page(key)

    def _reference(self, about: dict) -> str:
        """Confere se a página está mesmo dentro da que a citou. Um texto que imita a marca de
        subpágina não pode trazer para este contexto uma página de outro lugar."""
        place = about.get("parent") or {}
        reference = f"{place.get('type')}:{content.key(place.get(place.get('type')))}"
        parent = self.page.parent
        if parent is None or self.page.listed or reference == self.page.checked_parent:
            return reference
        for _ in range(MAX_LEVELS):
            if place.get("type") != "block_id":
                break
            place = self.api.block(content.key(place["block_id"])).get("parent") or {}
        above = content.key(place["page_id"]) if place.get("type") == "page_id" else ""
        if above != parent.external_id:
            self.gone, self.home = True, above
        return reference

    def _page(self, about: dict) -> None:
        page = self.page
        self.title, self.edited = content.title(about) or "Sem título", _moment(about)
        fresh = page.edited_at and page.read_at and self.edited == page.edited_at
        if fresh and page.document_id and self.edited + ROUNDING < page.read_at:
            self.gap = page.gap
            return
        answer = self.api.markdown(page.external_id)
        markdown = answer["markdown"]
        self.children = content.children(markdown)
        self.text = "\n\n".join(
            filter(None, [f"# {self.title}", content.properties(about), content.clean(markdown)])
        )
        if answer.get("truncated"):
            self.gap = "Página grande demais: só uma parte do texto foi lida."

    def _base(self, about: dict) -> None:
        self.title = content.rich(about.get("title"))[:200] or "Sem título"
        self.edited, self.rows = _moment(about), {}
        sources = [content.key(s["id"]) for s in about["data_sources"]]
        self.data_source = sources[0] if len(sources) == 1 else ""
        for source in sources:
            found, cut = self.api.rows(source, ROW_PAGES)
            self.gap = FULL if cut else self.gap
            for row in found:
                if row.get("object") == "page" and not _trashed(row):
                    self.rows[content.key(row["id"])] = _moment(row)

    def save(self, page: Page) -> None:
        source = page.source
        page.kind, page.title, page.url = self.kind, self.title, self.url
        page.checked_parent, page.data_source = self.reference, self.data_source
        page.gap, page.read_at = self.gap, self.started
        page.edited_at = self.edited
        if self.rows is not None:
            self._keep_rows(page)
        elif self.text is not None:
            self._keep_text(page)
            wanted = {c.key: Kind.PAGE if c.kind == "page" else Kind.BASE for c in self.children}
            self._keep_children(page, wanted, listed=False)
        page.next_at = None if page.listed else self.started + EVERY
        page.save()
        if page.parent_id is None:
            source.name, source.failures, source.error = page.title, 0, ""
            source.save()

    def _keep_text(self, page: Page) -> None:
        fields = {
            "origin": ORIGIN,
            "name": self.title,
            "url": self.url,
            "use_in_chat": page.source.use_in_chat,
        }
        try:
            page.document = knowledge.store_copy(
                page.context, page.document, page.external_id, self.text, **fields
            )
        except knowledge.Refused as exc:
            if page.document:  # o texto antigo não vale mais
                page.document.delete()
            page.document, page.edited_at, page.gap = None, None, str(exc)[:200]

    def _keep_rows(self, page: Page) -> None:
        self._keep_children(page, dict.fromkeys(self.rows, Kind.PAGE), listed=True)
        for row in page.children.filter(listed=True, next_at=None):
            edited = self.rows[row.external_id]
            if edited != row.edited_at or edited + ROUNDING >= row.read_at:
                Page.objects.filter(pk=row.pk).update(next_at=self.started)

    def _keep_children(self, page: Page, wanted: dict, listed: bool) -> None:
        drop(page.children.exclude(external_id__in=wanted))
        known = {
            p.external_id: p
            for p in Page.objects.filter(owner_id=page.owner_id, external_id__in=wanted)
        }
        room = MAX_PAGES - page.source.pages.count()
        for key, kind in wanted.items():
            found = known.get(key)
            if found is None and room > 0:
                room -= 1
                Page.objects.create(
                    owner_id=page.owner_id,
                    context_id=page.context_id,
                    source=page.source,
                    parent=page,
                    external_id=key,
                    kind=kind,
                    listed=listed,
                )
            elif found is None:
                page.gap, page.edited_at = FULL, None
            elif found.source_id != page.source_id:
                # Escolhida à parte, ou de mudança para cá: confere de novo na próxima visita.
                page.edited_at = None
            elif found.parent_id != page.pk and found.parent_id:
                # Pode ter mudado de lugar, ou só ser citada em um texto: o Notion decide.
                found.checked_parent, found.next_at = "", self.started
                if listed and not _inside(page, found):
                    found.parent, found.listed = page, True
                found.save()
                page.edited_at = None  # se ela sair do lugar antigo depois disto, volta por aqui


def _inside(page: Page, other: Page) -> bool:
    """`page` está dentro de `other`? Trocar o lugar das duas criaria um círculo."""
    seen = set()
    while page and page.pk not in seen:
        if page.pk == other.pk:
            return True
        seen.add(page.pk)
        page = page.parent
    return False


def _move(page: Page, home: str) -> None:
    """Para dentro da página certa, se ela também é acompanhada. Senão, sai do Dephus."""
    above = Page.objects.filter(source_id=page.source_id, external_id=home, kind=Kind.PAGE).first()
    if above is None or _inside(above, page):
        drop(Page.objects.filter(pk=page.pk))
        return
    page.parent, page.listed, page.checked_parent = above, False, ""
    page.next_at = timezone.now()
    page.save()


def _failed(page: Page, failure: Failure) -> None:
    now, source = timezone.now(), page.source
    if failure.kind in ("chave", "ritmo"):
        return
    if page.parent_id is not None:
        if failure.kind == "negado":  # perdeu o acesso: a cópia não pode continuar aqui
            drop(Page.objects.filter(pk=page.pk))
            return
        page.gap = f"Uma leitura falhou: {failure}"[:200]
        page.edited_at, page.next_at = None, now + AGAIN
        page.save()
        return
    if failure.kind == "negado":
        drop(page.children.all())
        if page.document:
            page.document.delete()
        page.document, page.edited_at, page.checked_parent = None, None, ""
    source.failures, source.error = min(source.failures + 1, 10), str(failure)
    source.save()
    page.next_at = now + timedelta(seconds=min(3600, 60 * 2**source.failures))
    page.save()


def _sync(owner_id, mark, api: Client, page: Page) -> None:
    try:
        reading, failure = _Reading(api, page), None
    except Failure as exc:
        reading, failure = None, exc
    with data_scope(owner_id):
        lock(owner_id, mark)
        rows = Page.objects.select_for_update(of=["self"])
        rows = rows.select_related("source", "context", "document", "parent")
        current = rows.filter(pk=page.pk).first()
        if current is None or current.parent_id != page.parent_id:
            return
        if failure:
            _failed(current, failure)
        elif reading.gone:
            _move(current, reading.home)
        else:
            reading.save(current)
        now = timezone.now()
        waiting = Page.objects.filter(source_id=page.source_id, next_at__lte=now).exists()
        if not waiting:
            Source.objects.filter(pk=page.source_id, error="").update(synced_at=now)
    if failure and failure.kind in ("chave", "ritmo", "fora"):
        raise failure


def _next(owner_id, mark) -> Page | None:
    with data_scope(owner_id):
        lock(owner_id, mark)
        if gate.is_stopped(owner_id):
            return None
        blocked = [c.pk for c in Context.objects.filter(owner_id=owner_id) if c.is_blocked]
        due = Page.objects.filter(owner_id=owner_id, next_at__lte=timezone.now())
        due = due.exclude(context__in=blocked).select_related("parent", "source")
        return due.order_by("next_at", "pk").first()


def _check(owner_id, mark, api: Client) -> None:
    """Confere de quem é o token. O pessoal alcança tudo o que a conta do dono alcança."""
    with _shape():
        bot = api.me().get("bot") or {}
        kind = (bot.get("owner") or {}).get("type")
        workspace = " ".join(str(bot.get("workspace_name") or "").split())[:200]
    if kind != "workspace":
        raise Failure(
            "chave",
            "Este token age em nome de uma pessoa e alcança tudo o que ela alcança. Use o token "
            "de uma conexão interna, que só vê as páginas liberadas.",
        )
    with data_scope(owner_id):
        connection = lock(owner_id, mark)
        connection.state, connection.workspace = State.CONNECTED, workspace
        connection.connected_at = timezone.now()
        connection.save()
        record("notion.conectado", user_id=owner_id)


def _cycle(owner_id, mark, api: Client, connection: Connection) -> None:
    started = monotonic()
    if connection.state == State.CHECKING:
        _check(owner_id, mark, api)
    outbox.run(owner_id, mark, api)
    while monotonic() - started < BUDGET:
        page = _next(owner_id, mark)
        if page is None:
            break
        _sync(owner_id, mark, api, page)
    if connection.failures or connection.error:
        with data_scope(owner_id):
            connection = lock(owner_id, mark)
            connection.failures, connection.error, connection.retry_at = 0, "", None
            connection.save()


def _keep_failure(owner_id, mark, failure: Failure) -> None:
    with data_scope(owner_id):
        connection = lock(owner_id, mark)
        connection.error = str(failure)
        if failure.kind == "chave":
            connection.state = State.BLOCKED
            record("notion.token_recusado", user_id=owner_id)
        else:
            if failure.kind != "ritmo":  # a pausa pedida não é defeito
                connection.failures = min(connection.failures + 1, 10)
            wait = failure.wait or min(900, 30 * 2**connection.failures)
            connection.retry_at = timezone.now() + timedelta(seconds=wait)
        connection.save()


def _start(owner_id) -> Connection | None:
    with data_scope(owner_id):
        prune(owner_id)
        connection = Connection.objects.filter(owner_id=owner_id).first()
        if connection is None or not connection.token:
            return None
        if gate.is_stopped(owner_id):
            waiting = Submission.objects.filter(owner_id=owner_id, status=Status.QUEUED)
            drop_submissions(waiting, "Cancelada pela parada geral.")
            return None
        if connection.state not in (State.CHECKING, State.CONNECTED):
            return None
        if connection.retry_at and connection.retry_at > timezone.now():
            return None
        return connection


def run(owner_id) -> None:
    """Uma rodada. Duas ao mesmo tempo só gastariam consultas, então a segunda desiste."""
    key = f"notion:rodada:{owner_id}"
    if not cache.add(key, "1", LOCK):
        return
    try:
        connection = _start(owner_id)
        if connection is None:
            return
        mark = connection.token
        try:
            _cycle(owner_id, mark, Client(decrypt(mark)), connection)
        except Failure as exc:
            _keep_failure(owner_id, mark, exc)
    except Gone:
        logger.info("A conexão com o Notion mudou durante a rodada.")
    finally:
        cache.delete(key)
