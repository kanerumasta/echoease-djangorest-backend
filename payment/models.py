import uuid
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

from booking.models import Booking


def generate_payment_reference():
    return f"PAY-{uuid.uuid4().hex[:12].upper()}"


def generate_financial_idempotency_key():
    return uuid.uuid4().hex


class Payment(models.Model):
    class Type(models.TextChoices):
        DOWNPAYMENT = "downpayment", "Downpayment"
        FINAL_PAYMENT = "final_payment", "Final Payment"
        PAYOUT = "payout", "Payout"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PAID = "paid", "Paid"
        FAILED = "failed", "Failed"
        EXPIRED = "expired", "Expired"
        REFUNDED = "refunded", "Refunded"
        PARTIALLY_REFUNDED = "partially_refunded", "Partially Refunded"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="payments",
    )
    title = models.TextField(null=True, blank=True)
    payment_reference = models.CharField(
        max_length=20,
        default=generate_payment_reference,
        editable=False,
        unique=True,
    )
    payment_status = models.CharField(
        max_length=25,
        choices=Status.choices,
        default=Status.PENDING,
    )
    booking = models.ForeignKey(
        Booking,
        on_delete=models.PROTECT,
        related_name="payments",
    )
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    net_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0"))
    payment_date = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    payment_id = models.CharField(max_length=255, blank=True, null=True, unique=True)
    provider_invoice_url = models.URLField(max_length=1000, blank=True, default="")
    idempotency_key = models.CharField(
        max_length=64,
        default=generate_financial_idempotency_key,
        editable=False,
        unique=True,
    )
    is_canonical = models.BooleanField(default=True, editable=False)
    payment_method = models.CharField(max_length=50, null=True, blank=True)
    processing_fee = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0"),
    )
    payer_channel = models.CharField(max_length=50, null=True, blank=True)
    payer_email = models.EmailField(max_length=254, null=True, blank=True)
    is_refunded = models.BooleanField(default=False)
    echoease_fee = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0"),
    )
    payment_type = models.CharField(max_length=25, choices=Type.choices)

    def clean(self):
        super().clean()
        if self.amount <= 0:
            raise ValidationError({"amount": "Amount must be greater than zero."})
        if self.net_amount < 0 or self.processing_fee < 0 or self.echoease_fee < 0:
            raise ValidationError("Financial amounts cannot be negative.")
        if self.pk:
            original = Payment.objects.filter(pk=self.pk).values(
                "booking_id", "payment_type", "amount"
            ).first()
            if original and (
                original["booking_id"] != self.booking_id
                or original["payment_type"] != self.payment_type
                or original["amount"] != self.amount
            ):
                raise ValidationError("Payment identity and expected amount are immutable.")

    def save(self, *args, **kwargs):
        self.clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"Payment {self.payment_reference} ({self.payment_type})"

    class Meta:
        ordering = ("-payment_date", "-pk")
        constraints = [
            models.UniqueConstraint(
                fields=("booking", "payment_type"),
                condition=Q(is_canonical=True),
                name="payment_unique_canonical_type_per_booking",
            ),
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name="payment_positive_amount",
            ),
            models.CheckConstraint(
                condition=Q(net_amount__gte=0)
                & Q(processing_fee__gte=0)
                & Q(echoease_fee__gte=0),
                name="payment_nonnegative_components",
            ),
            models.CheckConstraint(
                condition=Q(
                    payment_status__in=(
                        "pending",
                        "paid",
                        "failed",
                        "expired",
                        "refunded",
                        "partially_refunded",
                    )
                ),
                name="payment_valid_status",
            ),
        ]


class Refund(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        SUCCEEDED = "succeeded", "Succeeded"
        FAILED = "failed", "Failed"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    payment = models.ForeignKey(
        Payment,
        on_delete=models.PROTECT,
        related_name="refunds",
    )
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="requested_refunds",
    )
    refund_id = models.CharField(max_length=255, blank=True, null=True, unique=True)
    idempotency_key = models.CharField(
        max_length=64,
        default=generate_financial_idempotency_key,
        editable=False,
        unique=True,
    )
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    reason = models.TextField()
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    def clean(self):
        super().clean()
        if self.amount <= 0:
            raise ValidationError({"amount": "Refund amount must be greater than zero."})
        if self.pk:
            original = Refund.objects.filter(pk=self.pk).values(
                "payment_id", "amount"
            ).first()
            if original and (
                original["payment_id"] != self.payment_id
                or original["amount"] != self.amount
            ):
                raise ValidationError("Refund payment and amount are immutable.")

    def save(self, *args, **kwargs):
        self.clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"Refund {self.public_id} - {self.payment.payment_reference}"

    class Meta:
        ordering = ("-created_at", "-pk")
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name="refund_positive_amount",
            ),
            models.CheckConstraint(
                condition=Q(status__in=("pending", "succeeded", "failed")),
                name="refund_valid_status",
            ),
        ]
