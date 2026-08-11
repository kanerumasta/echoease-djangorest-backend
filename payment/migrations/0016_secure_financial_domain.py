import uuid
from decimal import Decimal

import django.db.models.deletion
import payment.models
from django.conf import settings
from django.db import migrations, models
from django.db.models import Q
from django.utils import timezone


def backfill_financial_domain(apps, schema_editor):
    Payment = apps.get_model("payment", "Payment")
    Refund = apps.get_model("payment", "Refund")

    canonical_keys = set()
    provider_ids = set()
    for payment in Payment.objects.order_by(
        "booking_id", "payment_type", "payment_status", "payment_date", "pk"
    ).iterator():
        fields = []
        payment.public_id = payment.public_id or uuid.uuid4()
        payment.idempotency_key = payment.idempotency_key or uuid.uuid4().hex
        fields.extend(("public_id", "idempotency_key"))
        if not payment.payment_reference:
            payment.payment_reference = f"PAY-{uuid.uuid4().hex[:12].upper()}"
            fields.append("payment_reference")
        if payment.payment_status == "completed":
            payment.payment_status = "paid"
            fields.append("payment_status")
        elif payment.payment_status not in {
            "pending", "paid", "failed", "expired", "refunded", "partially_refunded"
        }:
            payment.payment_status = "pending"
            fields.append("payment_status")
        if payment.payment_id:
            if payment.payment_id in provider_ids:
                payment.payment_id = None
                fields.append("payment_id")
            else:
                provider_ids.add(payment.payment_id)
        key = (payment.booking_id, payment.payment_type)
        payment.is_canonical = key not in canonical_keys
        canonical_keys.add(key)
        fields.append("is_canonical")
        if payment.amount <= 0 or payment.net_amount < 0:
            raise RuntimeError(
                f"Payment {payment.pk} has invalid amounts and must be reconciled before migration."
            )
        payment.save(update_fields=tuple(set(fields)))

    refund_ids = set()
    for refund in Refund.objects.order_by("pk").iterator():
        refund.public_id = refund.public_id or uuid.uuid4()
        refund.idempotency_key = refund.idempotency_key or uuid.uuid4().hex
        fields = ["public_id", "idempotency_key"]
        if refund.refund_id:
            if refund.refund_id in refund_ids:
                refund.refund_id = None
                fields.append("refund_id")
            else:
                refund_ids.add(refund.refund_id)
        if refund.amount <= 0:
            raise RuntimeError(
                f"Refund {refund.pk} has an invalid amount and must be reconciled before migration."
            )
        refund.save(update_fields=tuple(fields))


class Migration(migrations.Migration):
    dependencies = [
        ("booking", "0018_secure_booking_domain"),
        ("payment", "0015_payment_echoease_fee"),
    ]

    operations = [
        migrations.AddField(
            model_name="payment",
            name="public_id",
            field=models.UUIDField(editable=False, null=True, unique=True),
        ),
        migrations.AddField(
            model_name="payment",
            name="idempotency_key",
            field=models.CharField(editable=False, max_length=64, null=True, unique=True),
        ),
        migrations.AddField(
            model_name="payment",
            name="is_canonical",
            field=models.BooleanField(default=False, editable=False),
        ),
        migrations.AddField(
            model_name="payment",
            name="provider_invoice_url",
            field=models.URLField(blank=True, default="", max_length=1000),
        ),
        migrations.AddField(
            model_name="payment",
            name="updated_at",
            field=models.DateTimeField(auto_now=True, default=timezone.now),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name="payment",
            name="paid_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="refund",
            name="public_id",
            field=models.UUIDField(editable=False, null=True, unique=True),
        ),
        migrations.AddField(
            model_name="refund",
            name="idempotency_key",
            field=models.CharField(editable=False, max_length=64, null=True, unique=True),
        ),
        migrations.AddField(
            model_name="refund",
            name="status",
            field=models.CharField(
                choices=(("pending", "Pending"), ("succeeded", "Succeeded"), ("failed", "Failed")),
                default="pending",
                max_length=20,
            ),
        ),
        migrations.AddField(
            model_name="refund",
            name="completed_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="refund",
            name="requested_by",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="requested_refunds",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AlterField(
            model_name="payment",
            name="booking",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="payments",
                to="booking.booking",
            ),
        ),
        migrations.AlterField(
            model_name="payment",
            name="user",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="payments",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AlterField(
            model_name="payment",
            name="net_amount",
            field=models.DecimalField(decimal_places=2, default=Decimal("0"), max_digits=10),
        ),
        migrations.AlterField(
            model_name="payment",
            name="payer_email",
            field=models.EmailField(blank=True, max_length=254, null=True),
        ),
        migrations.AlterField(
            model_name="payment",
            name="payment_id",
            field=models.CharField(blank=True, max_length=255, null=True, unique=True),
        ),
        migrations.AlterField(
            model_name="payment",
            name="payment_reference",
            field=models.CharField(
                default=payment.models.generate_payment_reference,
                editable=False,
                max_length=20,
                unique=True,
            ),
        ),
        migrations.AlterField(
            model_name="payment",
            name="payment_status",
            field=models.CharField(
                choices=(
                    ("pending", "Pending"),
                    ("paid", "Paid"),
                    ("failed", "Failed"),
                    ("expired", "Expired"),
                    ("refunded", "Refunded"),
                    ("partially_refunded", "Partially Refunded"),
                ),
                default="pending",
                max_length=25,
            ),
        ),
        migrations.AlterField(
            model_name="refund",
            name="payment",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="refunds",
                to="payment.payment",
            ),
        ),
        migrations.AlterField(
            model_name="refund",
            name="refund_id",
            field=models.CharField(blank=True, max_length=255, null=True, unique=True),
        ),
        migrations.RunPython(backfill_financial_domain, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="payment",
            name="public_id",
            field=models.UUIDField(default=uuid.uuid4, editable=False, unique=True),
        ),
        migrations.AlterField(
            model_name="payment",
            name="idempotency_key",
            field=models.CharField(
                default=payment.models.generate_financial_idempotency_key,
                editable=False,
                max_length=64,
                unique=True,
            ),
        ),
        migrations.AlterField(
            model_name="payment",
            name="is_canonical",
            field=models.BooleanField(default=True, editable=False),
        ),
        migrations.AlterField(
            model_name="refund",
            name="public_id",
            field=models.UUIDField(default=uuid.uuid4, editable=False, unique=True),
        ),
        migrations.AlterField(
            model_name="refund",
            name="idempotency_key",
            field=models.CharField(
                default=payment.models.generate_financial_idempotency_key,
                editable=False,
                max_length=64,
                unique=True,
            ),
        ),
        migrations.AlterModelOptions(
            name="payment",
            options={"ordering": ("-payment_date", "-pk")},
        ),
        migrations.AlterModelOptions(
            name="refund",
            options={"ordering": ("-created_at", "-pk")},
        ),
        migrations.AddConstraint(
            model_name="payment",
            constraint=models.UniqueConstraint(
                condition=Q(is_canonical=True),
                fields=("booking", "payment_type"),
                name="payment_unique_canonical_type_per_booking",
            ),
        ),
        migrations.AddConstraint(
            model_name="payment",
            constraint=models.CheckConstraint(
                condition=Q(amount__gt=0), name="payment_positive_amount"
            ),
        ),
        migrations.AddConstraint(
            model_name="payment",
            constraint=models.CheckConstraint(
                condition=Q(net_amount__gte=0)
                & Q(processing_fee__gte=0)
                & Q(echoease_fee__gte=0),
                name="payment_nonnegative_components",
            ),
        ),
        migrations.AddConstraint(
            model_name="payment",
            constraint=models.CheckConstraint(
                condition=Q(
                    payment_status__in=(
                        "pending", "paid", "failed", "expired", "refunded", "partially_refunded"
                    )
                ),
                name="payment_valid_status",
            ),
        ),
        migrations.AddConstraint(
            model_name="refund",
            constraint=models.CheckConstraint(
                condition=Q(amount__gt=0), name="refund_positive_amount"
            ),
        ),
        migrations.AddConstraint(
            model_name="refund",
            constraint=models.CheckConstraint(
                condition=Q(status__in=("pending", "succeeded", "failed")),
                name="refund_valid_status",
            ),
        ),
    ]
