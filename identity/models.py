import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class AuthenticationSession(models.Model):
    class RevokeReason(models.TextChoices):
        LOGOUT = "logout", "Logout"
        LOGOUT_ALL = "logout_all", "Logout all"
        ROTATED = "rotated", "Rotated"
        REUSE_DETECTED = "reuse_detected", "Refresh token reuse detected"
        ACCOUNT_STATE = "account_state", "Account state changed"
        PASSWORD_CHANGED = "password_changed", "Password changed"
        USER_REVOKED = "user_revoked", "Revoked by user"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    family_id = models.UUIDField(default=uuid.uuid4, db_index=True, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="authentication_sessions",
    )
    refresh_token_hash = models.CharField(max_length=64, unique=True, editable=False)
    user_agent = models.CharField(max_length=500, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_used_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(db_index=True)
    revoked_at = models.DateTimeField(null=True, blank=True, db_index=True)
    revoke_reason = models.CharField(
        max_length=32,
        choices=RevokeReason.choices,
        blank=True,
    )
    replaced_by = models.OneToOneField(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="replaces",
    )

    class Meta:
        ordering = ("-created_at",)
        indexes = [
            models.Index(fields=("user", "revoked_at"), name="identity_user_active_idx"),
        ]

    @property
    def is_active(self):
        return self.revoked_at is None and self.expires_at > timezone.now()

    def __str__(self):
        return f"Authentication session {self.id} for user {self.user_id}"


class AppendOnlyQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise RuntimeError("Authentication events are append-only")

    def delete(self):
        raise RuntimeError("Authentication events are append-only")


class AuthenticationEvent(models.Model):
    class EventType(models.TextChoices):
        REGISTRATION_CREATED = "registration_created", "Registration created"
        EMAIL_VERIFIED = "email_verified", "Email verified"
        LOGIN_SUCCEEDED = "login_succeeded", "Login succeeded"
        LOGIN_FAILED = "login_failed", "Login failed"
        SESSION_REFRESHED = "session_refreshed", "Session refreshed"
        REFRESH_FAILED = "refresh_failed", "Refresh failed"
        REFRESH_REUSE_DETECTED = "refresh_reuse_detected", "Refresh reuse detected"
        LOGOUT = "logout", "Logout"
        SESSION_REVOKED = "session_revoked", "Session revoked"
        ALL_SESSIONS_REVOKED = "all_sessions_revoked", "All sessions revoked"
        PASSWORD_CHANGED = "password_changed", "Password changed"
        PASSWORD_RESET_REQUESTED = "password_reset_requested", "Password reset requested"
        PASSWORD_RESET_COMPLETED = "password_reset_completed", "Password reset completed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event_type = models.CharField(max_length=40, choices=EventType.choices, db_index=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="authentication_events",
    )
    session_id = models.UUIDField(null=True, blank=True, db_index=True)
    subject_hash = models.CharField(max_length=64, blank=True, db_index=True)
    success = models.BooleanField(default=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=500, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    objects = AppendOnlyQuerySet.as_manager()

    class Meta:
        ordering = ("-created_at",)

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise RuntimeError("Authentication events are append-only")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise RuntimeError("Authentication events are append-only")


class AccountEmailDelivery(models.Model):
    class Purpose(models.TextChoices):
        ACTIVATION = "activation", "Account activation"
        PASSWORD_RESET = "password_reset", "Password reset"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PROCESSING = "processing", "Processing"
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="account_email_deliveries",
    )
    purpose = models.CharField(max_length=32, choices=Purpose.choices)
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    attempts = models.PositiveSmallIntegerField(default=0)
    next_attempt_at = models.DateTimeField(default=timezone.now, db_index=True)
    last_error = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("created_at",)
