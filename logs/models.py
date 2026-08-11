import uuid

from django.db import models


class AppendOnlyLogQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise RuntimeError("Operational logs are append-only")

    def delete(self):
        raise RuntimeError("Operational logs are append-only")


class AppendOnlyLogModel(models.Model):
    objects = AppendOnlyLogQuerySet.as_manager()

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise RuntimeError("Operational logs are append-only")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise RuntimeError("Operational logs are append-only")


class UserLogs(AppendOnlyLogModel):
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    user = models.ForeignKey(
        "users.UserAccount",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    action = models.CharField(max_length=80, db_index=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    timestamp = models.DateTimeField(auto_now_add=True, db_index=True)
    message = models.TextField(null=True, blank=True)
    metadata = models.JSONField(default=dict, blank=True)

    def __str__(self):
        return f"{self.action} at {self.timestamp}"

    class Meta:
        ordering = ("-timestamp",)


class TransactionLogs(AppendOnlyLogModel):
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    transaction_type = models.CharField(max_length=80, db_index=True)
    booking = models.ForeignKey(
        "booking.Booking",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    payment = models.ForeignKey(
        "payment.Payment",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    message = models.TextField(null=True, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    timestamp = models.DateTimeField(auto_now_add=True, db_index=True)

    def __str__(self):
        return f"{self.transaction_type} at {self.timestamp}"

    class Meta:
        ordering = ("-timestamp",)
