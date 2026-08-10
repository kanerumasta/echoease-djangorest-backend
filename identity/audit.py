import hashlib
import hmac

from django.conf import settings

from .models import AuthenticationEvent


def subject_fingerprint(subject):
    normalized = str(subject or "").strip().lower().encode("utf-8")
    if not normalized:
        return ""
    return hmac.new(
        settings.SECRET_KEY.encode("utf-8"),
        normalized,
        hashlib.sha256,
    ).hexdigest()


def record_authentication_event(
    request,
    event_type,
    *,
    user=None,
    session_id=None,
    subject=None,
    success=True,
    metadata=None,
):
    return AuthenticationEvent.objects.create(
        event_type=event_type,
        user=user,
        session_id=session_id,
        subject_hash=subject_fingerprint(subject),
        success=success,
        ip_address=request.META.get("REMOTE_ADDR") or None,
        user_agent=request.META.get("HTTP_USER_AGENT", "")[:500],
        metadata=metadata or {},
    )

