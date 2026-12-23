"""Leva os eventos de autenticação para a trilha de auditoria."""

from allauth.account.signals import password_changed
from allauth.mfa.signals import (
    authentication_failed,
    authenticator_added,
    authenticator_removed,
    authenticator_reset,
    authenticator_used,
)
from allauth.usersessions.signals import session_client_changed
from django.contrib.auth import get_user_model
from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.db.models.signals import post_delete
from django.dispatch import receiver

from apps.audit.services import record


@receiver(user_logged_in)
def logged_in(request, user, **kwargs):
    record("login.sucesso", request=request, user_id=user.pk)


@receiver(user_logged_out)
def logged_out(request, user, **kwargs):
    if user is not None:
        record("login.saida", request=request, user_id=user.pk)


@receiver(user_login_failed)
def login_failed(credentials, request=None, **kwargs):
    email = (credentials.get("email") or "").lower()
    user_id = (
        get_user_model().objects.filter(email=email).values_list("pk", flat=True).first()
        if email
        else None
    )
    record("login.falha", request=request, user_id=user_id)


@receiver(authentication_failed)
def second_factor_failed(request, user, **kwargs):
    record("segundo_fator.falha", request=request, user_id=user.pk)


@receiver(authenticator_used)
def second_factor_used(request, user, authenticator, **kwargs):
    record(
        "segundo_fator.confirmado",
        request=request,
        user_id=user.pk,
        details={"tipo": authenticator.type},
    )


@receiver(authenticator_added)
def second_factor_added(request, user, authenticator, **kwargs):
    if authenticator.type != "totp":
        return  # códigos de recuperação nascem junto com o aplicativo
    # O dono acabou de provar que tem o aplicativo: esta sessão passa a valer.
    request.session["mfa_enrolled"] = True
    record(
        "segundo_fator.ativado",
        request=request,
        user_id=user.pk,
    )


@receiver(authenticator_removed)
def second_factor_removed(request, user, authenticator, **kwargs):
    if authenticator.type == "totp":
        request.session.pop("mfa_enrolled", None)
    record(
        "segundo_fator.removido",
        request=request,
        user_id=user.pk,
        details={"tipo": authenticator.type},
    )


@receiver(authenticator_reset)
def recovery_codes_reset(request, user, **kwargs):
    record("segundo_fator.codigos_renovados", request=request, user_id=user.pk)


@receiver(password_changed)
def password_was_changed(request, user, **kwargs):
    record("senha.alterada", request=request, user_id=user.pk)


@receiver(session_client_changed)
def client_changed(request, from_session, to_session, **kwargs):
    if from_session.ip != to_session.ip:
        record(
            "sessao.ip_alterado",
            request=request,
            user_id=to_session.user_id,
            details={"de": from_session.ip, "para": to_session.ip},
        )


@receiver(post_delete, sender="usersessions.UserSession")
def session_ended(instance, **kwargs):
    record(
        "sessao.encerrada",
        user_id=instance.user_id,
        target=str(instance.pk),
        details={"ip": instance.ip},
    )
