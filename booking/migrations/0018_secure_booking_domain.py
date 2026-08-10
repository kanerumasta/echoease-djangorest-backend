import uuid
from datetime import timedelta

import booking.models
from django.db import migrations, models
from django.db.models import F, Q
from django.utils import timezone


ACTIVE_STATUSES = ("pending", "awaiting_downpayment", "approved")


def backfill_booking_domain(apps, schema_editor):
    Booking = apps.get_model("booking", "Booking")
    seen_exact_slots = set()

    for booking in Booking.objects.select_related("rate").order_by("created_at", "pk").iterator():
        update_fields = []
        if booking.public_id is None:
            booking.public_id = uuid.uuid4()
            update_fields.append("public_id")
        if not booking.booking_reference:
            booking.booking_reference = f"EE-{uuid.uuid4().hex[:12].upper()}"
            update_fields.append("booking_reference")
        if booking.rate_id:
            if not booking.rate_name_snapshot:
                booking.rate_name_snapshot = booking.rate.name
                update_fields.append("rate_name_snapshot")
            if not booking.rate_description_snapshot:
                booking.rate_description_snapshot = booking.rate.description or ""
                update_fields.append("rate_description_snapshot")
            if booking.amount is None:
                booking.amount = booking.rate.amount
                update_fields.append("amount")
        if booking.amount is not None and booking.amount <= 0:
            booking.amount = None
            update_fields.append("amount")

        if booking.status in ACTIVE_STATUSES:
            slot = (
                booking.artist_id,
                booking.event_date,
                booking.start_time,
                booking.end_time,
            )
            if slot in seen_exact_slots:
                booking.status = "expired"
                booking.is_expired = True
                update_fields.extend(("status", "is_expired"))
            else:
                seen_exact_slots.add(slot)
        if booking.status in ("pending", "awaiting_downpayment") and booking.expires_at is None:
            booking.expires_at = booking.created_at + timedelta(hours=48)
            update_fields.append("expires_at")

        if update_fields:
            booking.save(update_fields=tuple(set(update_fields)))


class Migration(migrations.Migration):
    dependencies = [
        ("artists", "0015_secure_artist_domain"),
        ("booking", "0017_alter_booking_unique_together"),
        ("schedule", "0002_secure_schedule_domain"),
    ]

    operations = [
        migrations.AlterUniqueTogether(name="booking", unique_together=set()),
        migrations.AddField(
            model_name="booking",
            name="public_id",
            field=models.UUIDField(editable=False, null=True, unique=True),
        ),
        migrations.AddField(
            model_name="booking",
            name="currency",
            field=models.CharField(default="PHP", editable=False, max_length=3),
        ),
        migrations.AddField(
            model_name="booking",
            name="rate_name_snapshot",
            field=models.CharField(blank=True, default="", max_length=255),
        ),
        migrations.AddField(
            model_name="booking",
            name="rate_description_snapshot",
            field=models.CharField(blank=True, default="", max_length=255),
        ),
        migrations.AddField(
            model_name="booking",
            name="state_changed_at",
            field=models.DateTimeField(auto_now_add=True, default=timezone.now),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name="booking",
            name="accepted_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="booking",
            name="rejected_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="booking",
            name="cancelled_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="booking",
            name="completed_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="booking",
            name="expires_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AlterField(
            model_name="booking",
            name="created_at",
            field=models.DateTimeField(auto_now_add=True),
        ),
        migrations.AlterField(
            model_name="booking",
            name="updated_at",
            field=models.DateTimeField(auto_now=True),
        ),
        migrations.RunPython(backfill_booking_domain, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="booking",
            name="public_id",
            field=models.UUIDField(default=uuid.uuid4, editable=False, unique=True),
        ),
        migrations.AlterField(
            model_name="booking",
            name="booking_reference",
            field=models.CharField(
                default=booking.models.generate_booking_reference,
                editable=False,
                max_length=15,
                unique=True,
            ),
        ),
        migrations.AlterField(
            model_name="booking",
            name="cancelled_by",
            field=models.CharField(
                blank=True,
                choices=(("client", "Client"), ("artist", "Artist")),
                max_length=10,
                null=True,
            ),
        ),
        migrations.AlterField(
            model_name="booking",
            name="status",
            field=models.CharField(
                choices=(
                    ("pending", "Pending"),
                    ("awaiting_downpayment", "Awaiting Downpayment"),
                    ("approved", "Approved"),
                    ("rejected", "Rejected"),
                    ("cancelled", "Cancelled"),
                    ("completed", "Completed"),
                    ("expired", "Expired"),
                ),
                default="pending",
                max_length=20,
            ),
        ),
        migrations.AlterModelOptions(
            name="booking",
            options={"ordering": ["-created_at", "-pk"]},
        ),
        migrations.AddIndex(
            model_name="booking",
            index=models.Index(
                fields=("artist", "event_date", "status"),
                name="booking_artist_date_status",
            ),
        ),
        migrations.AddIndex(
            model_name="booking",
            index=models.Index(
                fields=("client", "status"),
                name="booking_client_status",
            ),
        ),
        migrations.AddConstraint(
            model_name="booking",
            constraint=models.CheckConstraint(
                condition=Q(start_time__lt=F("end_time")),
                name="booking_start_before_end",
            ),
        ),
        migrations.AddConstraint(
            model_name="booking",
            constraint=models.CheckConstraint(
                condition=Q(amount__isnull=True) | Q(amount__gt=0),
                name="booking_positive_amount",
            ),
        ),
        migrations.AddConstraint(
            model_name="booking",
            constraint=models.CheckConstraint(
                condition=Q(
                    status__in=(
                        "pending",
                        "awaiting_downpayment",
                        "approved",
                        "rejected",
                        "cancelled",
                        "completed",
                        "expired",
                    )
                ),
                name="booking_valid_status",
            ),
        ),
        migrations.AddConstraint(
            model_name="booking",
            constraint=models.UniqueConstraint(
                condition=Q(status__in=ACTIVE_STATUSES),
                fields=("artist", "event_date", "start_time", "end_time"),
                name="booking_unique_exact_active_slot",
            ),
        ),
    ]
