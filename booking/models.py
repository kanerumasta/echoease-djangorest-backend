import uuid
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q
from django.utils import timezone

from artists.models import Artist, Rate

User = get_user_model()


def generate_booking_reference():
    return f"EE-{uuid.uuid4().hex[:12].upper()}"

class Booking(models.Model):
    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        AWAITING_DOWNPAYMENT = 'awaiting_downpayment', 'Awaiting Downpayment'
        APPROVED = 'approved', 'Approved'
        REJECTED = 'rejected', 'Rejected'
        CANCELLED = 'cancelled', 'Cancelled'
        COMPLETED = 'completed', 'Completed'
        EXPIRED = 'expired', 'Expired'

    class CancelledBy(models.TextChoices):
        CLIENT = 'client', 'Client'
        ARTIST = 'artist', 'Artist'

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    booking_reference = models.CharField(
        max_length=15,
        default=generate_booking_reference,
        editable=False,
        unique=True,
    )
    artist = models.ForeignKey(Artist, on_delete=models.CASCADE, verbose_name='Echoee', related_name='bookings')
    client = models.ForeignKey(User, on_delete=models.CASCADE, null=True, blank=True, verbose_name='Echoer', related_name='bookings')
    amount = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    currency = models.CharField(max_length=3, default='PHP', editable=False)
    rate_name_snapshot = models.CharField(max_length=255, blank=True, default='')
    rate_description_snapshot = models.CharField(max_length=255, blank=True, default='')
    event_name = models.CharField(max_length=100)
    event_date = models.DateField()
    start_time = models.TimeField()
    end_time = models.TimeField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    state_changed_at = models.DateTimeField(auto_now_add=True)
    accepted_at = models.DateTimeField(null=True, blank=True)
    rejected_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    is_completed = models.BooleanField(default=False)
    rate = models.ForeignKey(Rate, on_delete=models.CASCADE, null=True, blank=True)
    province = models.CharField(max_length=255, null=True, blank=True)
    municipality = models.CharField(max_length=255, null=True, blank=True)
    barangay = models.CharField(max_length=255, null=True, blank=True)
    street = models.CharField(max_length=255, null=True, blank=True)
    landmark = models.CharField(max_length=255, null=True, blank=True)
    venue = models.CharField(max_length=255, null=True, blank=True)
    is_reviewed = models.BooleanField(default=False)
    decline_reason = models.TextField(null=True, blank=True)
    cancel_reason = models.TextField(null=True, blank=True)
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)
    cancelled_by = models.CharField(
        max_length=10,
        null=True,
        blank=True,
        choices=CancelledBy.choices,
    )
    is_expired = models.BooleanField(default=False)
    has_sent_payment_reminder = models.BooleanField(default=False)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)

    @property
    def is_event_due(self):
        try:
            schedule_zone = ZoneInfo(self.artist.schedule_policy.timezone)
        except (AttributeError, ValueError):
            schedule_zone = timezone.get_current_timezone()
        event_end_datetime = timezone.make_aware(
            datetime.combine(self.event_date, self.end_time),
            schedule_zone,
        )
        return timezone.now() > event_end_datetime

    def calculate_downpayment(self):
        if self.amount is None:
            return Decimal(0)
        return Decimal(0.20) * self.amount #20% downpayment

    def approve(self):
        self.status = self.Status.AWAITING_DOWNPAYMENT
        self.state_changed_at = timezone.now()
        self.accepted_at = self.state_changed_at
        self.save(update_fields=('status', 'state_changed_at', 'accepted_at', 'updated_at'))

    def reject(self):
        self.status = self.Status.REJECTED
        self.state_changed_at = timezone.now()
        self.rejected_at = self.state_changed_at
        self.save(update_fields=('status', 'state_changed_at', 'rejected_at', 'updated_at'))

    #this sets the booking as ready
    def downpayment_paid(self):
        self.status = self.Status.APPROVED
        #create timeslot exception for this time slot
        self.save()


    def cancel(self, cancelled_by):
        if cancelled_by not in self.CancelledBy.values:
            raise ValidationError("Invalid cancellation party. Must be 'client' or 'artist'.")

        # Check if the booking can still be canceled
        if self.is_completed:
            raise ValidationError("You cannot cancel a completed booking.")

        self.status = self.Status.CANCELLED
        self.cancelled_by = cancelled_by
        self.state_changed_at = timezone.now()
        self.cancelled_at = self.state_changed_at
        self.save(
            update_fields=(
                'status', 'cancelled_by', 'state_changed_at', 'cancelled_at', 'updated_at'
            )
        )

    def complete(self):
        self.status = self.Status.COMPLETED
        self.is_completed = True
        self.state_changed_at = timezone.now()
        self.completed_at = self.state_changed_at
        self.save(
            update_fields=(
                'status', 'is_completed', 'state_changed_at', 'completed_at', 'updated_at'
            )
        )

    @property
    def is_approved(self):
        return self.status == self.Status.APPROVED

    @property
    def is_complete(self):
        return self.status == self.Status.COMPLETED

    @property
    def is_cancelled(self):
        return self.status == self.Status.CANCELLED

    @property
    def is_rejected(self):
        return self.status == self.Status.REJECTED

    @property
    def is_pending(self):
        return self.status == self.Status.PENDING

    @property
    def full_address(self):
        address_parts = [
            self.street,
            self.province,
            self.municipality,
            self.barangay
        ]
        return f'{", ".join(filter(None, address_parts))} @ {self.landmark}'


    def clean(self) -> None:
        super().clean()
        if self.start_time >= self.end_time:
            raise ValidationError("The start time must be before the end time.")

        if self.amount is not None and self.amount <= 0:
            raise ValidationError({'amount': 'Booking amount must be greater than zero.'})

        if self.artist_id and self.artist.user == self.client:
            raise ValidationError("Client user should not book it's own artist profile")




    def save(self, *args, **kwargs):
        self.clean()
        if self._state.adding:
            if self.rate_id is None:
                raise ValidationError({'rate': 'A rate is required.'})
            if self.amount is None:
                self.amount = self.rate.amount
            if not self.rate_name_snapshot:
                self.rate_name_snapshot = self.rate.name
            if not self.rate_description_snapshot:
                self.rate_description_snapshot = self.rate.description or ''
        super().save(*args, **kwargs)



    def __str__(self):
        return f'{self.event_name} - {self.artist} - {self.client}'

    class Meta:
        ordering = ['-created_at', '-pk']
        indexes = [
            models.Index(fields=('artist', 'event_date', 'status'), name='booking_artist_date_status'),
            models.Index(fields=('client', 'status'), name='booking_client_status'),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(start_time__lt=F('end_time')),
                name='booking_start_before_end',
            ),
            models.CheckConstraint(
                condition=Q(amount__isnull=True) | Q(amount__gt=0),
                name='booking_positive_amount',
            ),
            models.CheckConstraint(
                condition=Q(
                    status__in=(
                        'pending',
                        'awaiting_downpayment',
                        'approved',
                        'rejected',
                        'cancelled',
                        'completed',
                        'expired',
                    )
                ),
                name='booking_valid_status',
            ),
            models.UniqueConstraint(
                fields=('artist', 'event_date', 'start_time', 'end_time'),
                condition=Q(
                    status__in=(
                        'pending',
                        'awaiting_downpayment',
                        'approved',
                    )
                ),
                name='booking_unique_exact_active_slot',
            ),
        ]
