import logging
from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db.models import F
from django.utils import timezone

from apps.core.db import data_scope
from apps.knowledge import chunks, reader
from apps.knowledge.models import Chunk, Document, DocumentFile, Status
from apps.policy.gate import is_stopped

logger = logging.getLogger(__name__)

STUCK_AFTER = timedelta(minutes=5)
MAX_ATTEMPTS = 4
BATCH = 4  # pedidos curtos: uma busca do dono não espera atrás de um arquivo grande
TURN_SECONDS = 180  # se o worker cair, a vez é liberada depois disto
ROUND = 80  # lotes por execução: um arquivo grande não prende o worker


def _change(document: Document, **fields) -> int:
    """Só grava se o conteúdo ainda é o que foi lido: uma cópia pode mudar durante a leitura."""
    same = Document.objects.filter(pk=document.pk, sha256=document.sha256, status=Status.READING)
    return same.update(changed_at=timezone.now(), **fields)


@shared_task
def read_document(owner_id: str, document_id: str) -> None:
    with data_scope(owner_id):
        claimed = Document.objects.filter(pk=document_id, status=Status.QUEUED).update(
            status=Status.READING, attempts=F("attempts") + 1, changed_at=timezone.now()
        )
        if not claimed:
            return
        document = Document.objects.get(pk=document_id)
        data = bytes(DocumentFile.objects.get(document=document).content)
    # Daqui em diante, o banco só mostra o contexto do arquivo.
    scope = (owner_id, document.context_id)
    try:
        result = reader.extract(document.kind, data)
    except reader.Unreadable as exc:
        with data_scope(*scope):
            _change(document, status=Status.FAILED, error=str(exc)[:300])
        return
    except reader.Unavailable as exc:
        logger.warning("Leitor indisponível: %s", exc)
        failed = document.attempts >= MAX_ATTEMPTS
        with data_scope(*scope):
            _change(
                document,
                status=Status.FAILED if failed else Status.QUEUED,
                error="O leitor de arquivos não respondeu. Tente de novo." if failed else "",
            )
        return
    pieces = chunks.split(result["blocks"], markdown=document.kind == "md")
    with data_scope(*scope):
        done = _change(
            document,
            status=Status.READY,
            pages=result["pages"],
            empty_pages=result["empty_pages"],
            error="",
        )
        if not done:
            return  # excluído ou trocado durante a leitura
        Chunk.objects.bulk_create(
            Chunk(
                owner_id=owner_id,
                context_id=document.context_id,
                document_id=document_id,
                position=position,
                page=piece.page,
                heading=piece.heading,
                text=piece.text,
            )
            for position, piece in enumerate(pieces, 1)
        )
    embed_chunks.delay(owner_id)


@shared_task
def embed_chunks(owner_id: str) -> None:
    """Gera os vetores que faltam. Recomeça de onde parou, inclusive se o modelo mudar."""
    # Um por vez: vários arquivos juntos não calculam os mesmos trechos em paralelo.
    turn = f"embed:{owner_id}"
    if not cache.add(turn, 1, TURN_SECONDS):
        return
    try:
        unfinished = _embed_round(owner_id, turn)
    finally:
        cache.delete(turn)
    if unfinished:
        embed_chunks.delay(owner_id)


def _embed_round(owner_id: str, turn: str) -> bool:
    """Devolve se ainda pode haver trechos esperando."""
    for _ in range(ROUND):
        cache.touch(turn, TURN_SECONDS)
        with data_scope(owner_id):
            if is_stopped(owner_id):
                return False
            waiting = Chunk.objects.exclude(embedding_model=settings.EMBEDDING_MODEL)
            batch = list(
                waiting.order_by("document_id", "position").values_list("pk", "text")[:BATCH]
            )
        if not batch:
            return False
        try:
            vectors = reader.embed("passage", [text for _, text in batch])
        except reader.Unavailable as exc:
            logger.info("Busca por significado indisponível: %s", exc)
            return False
        with data_scope(owner_id):
            for (pk, _), vector in zip(batch, vectors, strict=True):
                Chunk.objects.filter(pk=pk).update(
                    embedding=vector, embedding_model=settings.EMBEDDING_MODEL
                )
    return True


@shared_task
def sweep() -> None:
    """Retoma o que ficou para trás por queda do worker ou do leitor."""
    for owner_id in get_user_model().objects.filter(is_active=True).values_list("pk", flat=True):
        with data_scope(owner_id):
            if is_stopped(owner_id):
                continue
            stuck = Document.objects.filter(changed_at__lt=timezone.now() - STUCK_AFTER)
            reading = stuck.filter(status=Status.READING)
            reading.filter(attempts__gte=MAX_ATTEMPTS).update(
                status=Status.FAILED, error="A leitura foi interrompida várias vezes."
            )
            reading.update(status=Status.QUEUED)
            queued = list(
                Document.objects.filter(status=Status.QUEUED).values_list("pk", flat=True)
            )
            waiting = Chunk.objects.exclude(embedding_model=settings.EMBEDDING_MODEL).exists()
        for pk in queued:
            read_document.delay(str(owner_id), str(pk))
        if waiting:
            embed_chunks.delay(str(owner_id))
