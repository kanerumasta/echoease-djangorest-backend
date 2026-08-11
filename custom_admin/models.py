import uuid

from django.conf import settings
from django.db import models


class AppendOnlyAuditQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise RuntimeError("Back-office audit events are append-only")

    def delete(self):
        raise RuntimeError("Back-office audit events are append-only")


class BackofficeAuditEvent(models.Model):
    class Outcome(models.TextChoices):
        SUCCEEDED = "succeeded", "Succeeded"
        DENIED = "denied", "Denied"
        FAILED = "failed", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="backoffice_audit_events",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    actor_public_id = models.UUIDField(null=True, blank=True, editable=False)
    action = models.CharField(max_length=80, db_index=True)
    outcome = models.CharField(max_length=16, choices=Outcome.choices, db_index=True)
    target_type = models.CharField(max_length=50, blank=True)
    target_public_id = models.CharField(max_length=64, blank=True, db_index=True)
    request_id = models.UUIDField(default=uuid.uuid4, db_index=True, editable=False)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=500, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    objects = AppendOnlyAuditQuerySet.as_manager()

    class Meta:
        ordering = ("-created_at",)
        permissions = (
            ("access_moderation_console", "Can access moderation operations"),
            ("access_support_console", "Can access support conversations"),
            ("view_financial_operations", "Can view financial operations"),
            ("issue_refunds", "Can issue refunds"),
        )

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise RuntimeError("Back-office audit events are append-only")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise RuntimeError("Back-office audit events are append-only")

    def __str__(self):
        return f"{self.action} ({self.outcome}) at {self.created_at}"
