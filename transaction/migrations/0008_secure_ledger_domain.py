import uuid

import django.db.models.deletion
import transaction.models
from django.conf import settings
from django.db import migrations, models
from django.db.models import Q


def backfill_ledger(apps, schema_editor):
    Transaction = apps.get_model("transaction", "Transaction")
    seen_payment_ids = set()
    for entry in Transaction.objects.order_by("created_at", "pk").iterator():
        entry.public_id = entry.public_id or uuid.uuid4()
        if not entry.transaction_reference:
            entry.transaction_reference = f"TXN-{uuid.uuid4().hex[:12].upper()}"
        entry.direction = (
            "credit" if entry.transaction_type in ("payout", "refund") else "debit"
        )
        if entry.transaction_type == "refund":
            entry.payment_id = None
        elif entry.payment_id:
            if entry.payment_id in seen_payment_ids:
                entry.payment_id = None
            else:
                seen_payment_ids.add(entry.payment_id)
        if entry.amount <= 0:
            raise RuntimeError(
                f"Ledger entry {entry.pk} has an invalid amount and must be reconciled."
            )
        entry.save(
            update_fields=(
                "public_id",
                "transaction_reference",
                "direction",
                "payment_id",
            )
        )


class Migration(migrations.Migration):
    dependencies = [
        ("payment", "0016_secure_financial_domain"),
        ("transaction", "0007_transaction_title"),
    ]

    operations = [
        migrations.AddField(
            model_name="transaction",
            name="public_id",
            field=models.UUIDField(editable=False, null=True, unique=True),
        ),
        migrations.AddField(
            model_name="transaction",
            name="direction",
            field=models.CharField(
                blank=True,
                choices=(("debit", "Debit"), ("credit", "Credit")),
                max_length=10,
            ),
        ),
        migrations.AddField(
            model_name="transaction",
            name="refund",
            field=models.OneToOneField(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="ledger_entry",
                to="payment.refund",
            ),
        ),
        migrations.AlterField(
            model_name="transaction",
            name="booking",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                to="booking.booking",
            ),
        ),
        migrations.AlterField(
            model_name="transaction",
            name="payment",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="ledger_entries",
                to="payment.payment",
            ),
        ),
        migrations.AlterField(
            model_name="transaction",
            name="user",
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.RunPython(backfill_ledger, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="transaction",
            name="public_id",
            field=models.UUIDField(default=uuid.uuid4, editable=False, unique=True),
        ),
        migrations.AlterField(
            model_name="transaction",
            name="direction",
            field=models.CharField(
                choices=(("debit", "Debit"), ("credit", "Credit")),
                max_length=10,
            ),
        ),
        migrations.AlterField(
            model_name="transaction",
            name="transaction_reference",
            field=models.CharField(
                default=transaction.models.generate_transaction_reference,
                editable=False,
                max_length=20,
                unique=True,
            ),
        ),
        migrations.AlterModelOptions(
            name="transaction",
            options={"ordering": ("-created_at", "-pk")},
        ),
        migrations.AddConstraint(
            model_name="transaction",
            constraint=models.CheckConstraint(
                condition=Q(amount__gt=0), name="ledger_positive_amount"
            ),
        ),
        migrations.AddConstraint(
            model_name="transaction",
            constraint=models.CheckConstraint(
                condition=Q(
                    transaction_type__in=(
                        "downpayment", "final_payment", "payout", "refund"
                    )
                ),
                name="ledger_valid_type",
            ),
        ),
        migrations.AddConstraint(
            model_name="transaction",
            constraint=models.CheckConstraint(
                condition=Q(direction__in=("debit", "credit")),
                name="ledger_valid_direction",
            ),
        ),
        migrations.AddConstraint(
            model_name="transaction",
            constraint=models.UniqueConstraint(
                condition=Q(payment__isnull=False),
                fields=("payment",),
                name="ledger_unique_payment_entry",
            ),
        ),
    ]
