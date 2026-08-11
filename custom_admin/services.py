import ipaddress

from django.conf import settings
from django.db import transaction

from identity.models import AuthenticationSession
from identity.services import revoke_user_sessions

from .models import BackofficeAuditEvent


SAFE_METADATA_KEYS = {
    "reason_code",
    "resolution_code",
    "points",
    "role",
    "message_id",
    "conversation_id",
}


def _request_ip(request):
    forwarded = (
        request.META.get("HTTP_X_FORWARDED_FOR", "")
        if settings.BACKOFFICE_TRUST_X_FORWARDED_FOR
        else ""
    )
    candidate = (
        forwarded.split(",", 1)[0].strip()
        if forwarded
        else request.META.get("REMOTE_ADDR")
    )
    try:
        return str(ipaddress.ip_address(candidate)) if candidate else None
    except ValueError:
        return None


def record_backoffice_event(
    *,
    request,
    action,
    outcome,
    target=None,
    metadata=None,
):
    actor = request.user if getattr(request.user, "is_authenticated", False) else None
    safe_metadata = {
        key: value
        for key, value in (metadata or {}).items()
        if key in SAFE_METADATA_KEYS and isinstance(value, (str, int, float, bool, type(None)))
    }
    return BackofficeAuditEvent.objects.create(
        actor=actor,
        actor_public_id=getattr(actor, "public_id", None),
        action=action[:80],
        outcome=outcome,
        target_type=target._meta.label_lower[:50] if target is not None else "",
        target_public_id=str(
            getattr(target, "public_id", None)
            or getattr(target, "code", "")
        )[:64],
        ip_address=_request_ip(request),
        user_agent=request.META.get("HTTP_USER_AGENT", "")[:500],
        metadata=safe_metadata,
    )


@transaction.atomic
def deactivate_backoffice_admin(*, actor, target):
    target = type(target).objects.select_for_update().get(pk=target.pk)
    if not target.is_superuser:
        raise ValueError("The selected account is not an administrator.")
    if target.pk == actor.pk:
        raise ValueError("You cannot deactivate your own administrator account.")
    active_superusers = type(target).objects.filter(
        is_superuser=True,
        is_active=True,
    ).count()
    if active_superusers <= 1:
        raise ValueError("The final active superuser cannot be deactivated.")
    target.is_active = False
    target.is_staff = False
    target.is_superuser = False
    target.save(update_fields=("is_active", "is_staff", "is_superuser"))
    revoke_user_sessions(target, AuthenticationSession.RevokeReason.ACCOUNT_STATE)
    return target
