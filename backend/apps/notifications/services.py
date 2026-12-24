import uuid
from datetime import datetime, timedelta

from django.db.models import Count, Q
from django.utils import timezone

from apps.notifications.models import Hold, Notification, NotificationSettings

FEEDBACK_WINDOW = timedelta(days=90)


def get_settings(owner_id) -> NotificationSettings:
    found = NotificationSettings.objects.filter(owner_id=owner_id).first()
    return found or NotificationSettings(owner_id=owner_id)


def is_quiet(settings: NotificationSettings, moment: datetime) -> bool:
    now, start, end = moment.time(), settings.quiet_start, settings.quiet_end
    if start <= end:
        return start <= now < end
    return now >= start or now < end


def next_summary(settings: NotificationSettings, moment: datetime) -> datetime:
    today = moment.replace(
        hour=settings.quiet_end.hour, minute=settings.quiet_end.minute, second=0, microsecond=0
    )
    return today if today > moment else today + timedelta(days=1)


def _hold(settings, moment, critical, defer) -> Hold:
    if critical:
        return Hold.NONE
    if defer:
        return Hold.SUMMARY
    if is_quiet(settings, moment):
        return Hold.QUIET
    midnight = moment.replace(hour=0, minute=0, second=0, microsecond=0)
    sent = Notification.objects.filter(delivered_at__gte=midnight, hold=Hold.NONE, critical=False)
    return Hold.LIMIT if sent.count() >= settings.daily_limit else Hold.NONE


def hold_now(owner_id) -> Hold:
    """O que aconteceria com um aviso comum enviado agora. Chame no escopo do dono."""
    return _hold(get_settings(owner_id), timezone.localtime(), False, False)


def notify(context, *, kind, title, source, body="", link="", reference=None, **options):
    """Entrega agora ou retém para o próximo resumo.

    `critical` ignora silêncio e limite; `defer` manda direto para o resumo.
    O limite diário conta todos os contextos, então chame no escopo do dono.
    """
    settings, moment = get_settings(context.owner_id), timezone.localtime()
    critical = options.get("critical", False)
    hold = _hold(settings, moment, critical, options.get("defer", False))
    return Notification.objects.create(
        owner_id=context.owner_id,
        context=context,
        kind=kind,
        title=title[:200],
        body=body[:1000],
        link=link,
        source=source,
        reference=reference,
        critical=critical,
        hold=hold,
        deliver_at=next_summary(settings, moment) if hold else moment,
        delivered_at=None if hold else moment,
    )


def deliver_due() -> int:
    """Entrega de uma vez, como um grupo, tudo o que estava retido e venceu."""
    now = timezone.now()
    due = Notification.objects.filter(delivered_at=None, deliver_at__lte=now)
    return due.update(delivered_at=now, batch=uuid.uuid4())


def withdraw(reference) -> None:
    """A situação acabou antes da entrega: o aviso retido não faz mais sentido."""
    Notification.objects.filter(reference=reference, delivered_at=None).delete()


def erase(references) -> None:
    """A origem foi excluída: o texto do aviso sai até do que já tinha sido entregue."""
    Notification.objects.filter(reference__in=references).delete()


def adjustment(source: str) -> int:
    """Quanto o retorno do dono soma ou tira da pontuação de uma origem."""
    since = timezone.now() - FEEDBACK_WINDOW
    votes = Notification.objects.filter(source=source, created_at__gte=since).aggregate(
        good=Count("id", filter=Q(feedback=1)), bad=Count("id", filter=Q(feedback=-1))
    )
    return max(-60, min(20, 10 * votes["good"] - 20 * votes["bad"]))
