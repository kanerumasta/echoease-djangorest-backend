import hashlib
import secrets
from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework_simplejwt.tokens import AccessToken

from .models import AuthenticationSession


class InvalidSession(Exception):
    def __init__(self, reason="invalid"):
        self.reason = reason
        super().__init__(reason)


@dataclass(frozen=True)
class IssuedCredentials:
    access_token: str
    refresh_token: str
    session: AuthenticationSession


def account_can_authenticate(user):
    return bool(
        user
        and user.is_active
        and user.is_verified
        and not user.is_suspended
        and not user.is_deactivated
    )


def account_status(user):
    if user.is_suspended:
        return "suspended"
    if user.is_deactivated:
        return "deactivated"
    if not user.is_active:
        return "inactive"
    if not user.is_verified:
        return "pending_verification"
    return "active"


def hash_refresh_token(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _new_refresh_token():
    return secrets.token_urlsafe(48)


def _request_metadata(request):
    return {
        "user_agent": request.META.get("HTTP_USER_AGENT", "")[:500],
        "ip_address": request.META.get("REMOTE_ADDR") or None,
    }


def _access_token(user, session):
    token = AccessToken.for_user(user)
    token["sid"] = str(session.id)
    token.set_exp(
        from_time=timezone.now(),
        lifetime=timedelta(minutes=settings.AUTH_V2_ACCESS_MINUTES),
    )
    return str(token)


def issue_credentials(user, request):
    refresh_token = _new_refresh_token()
    session = AuthenticationSession.objects.create(
        user=user,
        refresh_token_hash=hash_refresh_token(refresh_token),
        expires_at=timezone.now() + timedelta(days=settings.AUTH_V2_REFRESH_DAYS),
        **_request_metadata(request),
    )
    return IssuedCredentials(
        access_token=_access_token(user, session),
        refresh_token=refresh_token,
        session=session,
    )


def _revoke_family(family_id, reason):
    AuthenticationSession.objects.filter(
        family_id=family_id,
        revoked_at__isnull=True,
    ).update(revoked_at=timezone.now(), revoke_reason=reason)


def rotate_credentials(refresh_token, request):
    invalid = False
    invalid_reason = "invalid"
    credentials = None
    with transaction.atomic():
        try:
            current = (
                AuthenticationSession.objects.select_for_update()
                .select_related("user")
                .get(refresh_token_hash=hash_refresh_token(refresh_token))
            )
        except AuthenticationSession.DoesNotExist as exc:
            raise InvalidSession("not_found") from exc

        if current.revoked_at is not None:
            _revoke_family(
                current.family_id,
                AuthenticationSession.RevokeReason.REUSE_DETECTED,
            )
            invalid = True
            invalid_reason = "reuse_detected"
        else:
            now = timezone.now()
            if current.expires_at <= now or not account_can_authenticate(current.user):
                current.revoked_at = now
                current.revoke_reason = AuthenticationSession.RevokeReason.ACCOUNT_STATE
                current.save(update_fields=("revoked_at", "revoke_reason"))
                invalid = True
                invalid_reason = "account_state"
            else:
                replacement_token = _new_refresh_token()
                replacement = AuthenticationSession.objects.create(
                    user=current.user,
                    family_id=current.family_id,
                    refresh_token_hash=hash_refresh_token(replacement_token),
                    # Rotation does not extend the original session lifetime.
                    expires_at=current.expires_at,
                    **_request_metadata(request),
                )
                current.last_used_at = now
                current.revoked_at = now
                current.revoke_reason = AuthenticationSession.RevokeReason.ROTATED
                current.replaced_by = replacement
                current.save(
                    update_fields=(
                        "last_used_at",
                        "revoked_at",
                        "revoke_reason",
                        "replaced_by",
                    )
                )
                credentials = IssuedCredentials(
                    access_token=_access_token(current.user, replacement),
                    refresh_token=replacement_token,
                    session=replacement,
                )

    if invalid or credentials is None:
        raise InvalidSession(invalid_reason)
    return credentials


def revoke_refresh_token(refresh_token, reason):
    if not refresh_token:
        return None
    session = AuthenticationSession.objects.filter(
        refresh_token_hash=hash_refresh_token(refresh_token),
        revoked_at__isnull=True,
    ).first()
    if session is None:
        return None
    session.revoked_at = timezone.now()
    session.revoke_reason = reason
    session.save(update_fields=("revoked_at", "revoke_reason"))
    return session


def revoke_user_sessions(user, reason, exclude_session_id=None):
    sessions = AuthenticationSession.objects.filter(user=user, revoked_at__isnull=True)
    if exclude_session_id:
        sessions = sessions.exclude(id=exclude_session_id)
    return sessions.update(revoked_at=timezone.now(), revoke_reason=reason)
