import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone

from booking.models import Booking


class Notification(models.Model):
    notification_choices = [
        ("booking_rejected", "Booking Rejected"),
        ("booking_completed", "Booking Completed"),
        ("booking_confirmation", "Booking Confirmation"),
        ("new_booking", "New Booking"),
        ("booking_cancelled", "Booking Cancelled"),
        ("downpayment_paid", "Down Payment Paid"),
        ("dibursement_received", "Dibursement Received"),
        ("refund_received", "Refund Received"),
        ("message", "Message"),
        ("new_follower", "New Follower"),
        ("connection_request_accepted", "Connection Request Accepted"),
        ("connection_request_rejected", "Connection Request Rejected"),
        ("connection_request_sent", "Connection Request Sent"),
        ("payment_reminder", "Payment Reminder"),
        ("event_reminder", "Event Reminder"),
        ("application_accepted", "Application Accepted"),
        ("reputation", "Reputation"),
        ("admin", "Admin"),
        ("warning", "Warning"),
        ("reports", "Reports"),
    ]

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="booking_notifications",
    )
    notification_type = models.CharField(max_length=50, choices=notification_choices)
    title = models.CharField(max_length=255)
    description = models.TextField()
    booking = models.ForeignKey(
        Booking,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )
    # Legacy preview field. New chat notifications point at chat_message and do
    # not duplicate private message bodies in notification payloads.
    message = models.CharField(max_length=255, null=True, blank=True)
    chat_message = models.ForeignKey(
        "chat.Message",
        related_name="notifications",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )
    follower = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        related_name="notifications_as_follower",
        on_delete=models.SET_NULL,
    )
    event_key = models.CharField(max_length=160, unique=True, null=True, blank=True)
    payload = models.JSONField(default=dict, blank=True)
    is_read = models.BooleanField(default=False)
    read_at = models.DateTimeField(null=True, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    def read(self):
        if not self.is_read:
            self.is_read = True
            self.read_at = timezone.now()
            self.save(update_fields=("is_read", "read_at"))

    class Meta:
        ordering = ("is_read", "-created_at", "-pk")
        indexes = [
            models.Index(
                fields=("user", "deleted_at", "is_read"),
                name="notification_inbox_idx",
            )
        ]
