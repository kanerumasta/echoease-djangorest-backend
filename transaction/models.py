import uuid

from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

from booking.models import Booking
from payment.models import Payment, Refund
from users.models import UserAccount


def generate_transaction_reference():
    return f"TXN-{uuid.uuid4().hex[:12].upper()}"


class Transaction(models.Model):
    class Type(models.TextChoices):
        DOWNPAYMENT = "downpayment", "Down Payment"
        FINAL_PAYMENT = "final_payment", "Final Payment"
        PAYOUT = "payout", "Payout"
        REFUND = "refund", "Refund"

    class Direction(models.TextChoices):
        DEBIT = "debit", "Debit"
        CREDIT = "credit", "Credit"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    payment = models.ForeignKey(
        Payment,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="ledger_entries",
    )
    refund = models.OneToOneField(
        Refund,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="ledger_entry",
    )
    transaction_reference = models.CharField(
        max_length=20,
        default=generate_transaction_reference,
        editable=False,
        unique=True,
    )
    transaction_type = models.CharField(max_length=50, choices=Type.choices)
    direction = models.CharField(max_length=10, choices=Direction.choices)
    user = models.ForeignKey(UserAccount, on_delete=models.PROTECT, null=True)
    booking = models.ForeignKey(Booking, on_delete=models.PROTECT)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    title = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        if self.pk and Transaction.objects.filter(pk=self.pk).exists():
            raise ValidationError("Ledger entries are immutable.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Ledger entries cannot be deleted.")

    class Meta:
        ordering = ("-created_at", "-pk")
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name="ledger_positive_amount",
            ),
            models.CheckConstraint(
                condition=Q(
                    transaction_type__in=(
                        "downpayment",
                        "final_payment",
                        "payout",
                        "refund",
                    )
                ),
                name="ledger_valid_type",
            ),
            models.CheckConstraint(
                condition=Q(direction__in=("debit", "credit")),
                name="ledger_valid_direction",
            ),
            models.UniqueConstraint(
                fields=("payment",),
                condition=Q(payment__isnull=False),
                name="ledger_unique_payment_entry",
            ),
        ]
