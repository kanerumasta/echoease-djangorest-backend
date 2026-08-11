import uuid

import django.db.models.deletion
import dispute.models
from django.conf import settings
from django.db import migrations, models
from django.db.models import F, Q
from django.utils import timezone


def backfill_trust_domain(apps, schema_editor):
    Dispute = apps.get_model("dispute", "Dispute")
    Evidence = apps.get_model("dispute", "DisputeEvidence")

    canonical_keys = set()
    for dispute in Dispute.objects.select_related("booking__artist__user").order_by(
        "created_at", "pk"
    ).iterator():
        booking = dispute.booking
        if booking.client_id is None:
            raise RuntimeError(
                f"Dispute {dispute.pk} has a booking without a client and must be reconciled."
            )
        if dispute.dispute_type == "artist":
            opened_by_id = booking.artist.user_id
            subject_user_id = booking.client_id
        else:
            dispute.dispute_type = "client"
            opened_by_id = booking.client_id
            subject_user_id = booking.artist.user_id
        dispute.public_id = uuid.uuid4()
        dispute.opened_by_id = opened_by_id
        dispute.subject_user_id = subject_user_id
        dispute.artist_id = booking.artist_id
        dispute.client_id = booking.client_id
        if dispute.reason == "accomodation":
            dispute.reason = "accommodation"
        if dispute.status == "closed":
            dispute.status = "resolved"
        if dispute.status not in {
            "open", "under_review", "escalated", "resolved", "cancelled"
        }:
            dispute.status = "under_review"
        dispute.is_resolved = dispute.status == "resolved"
        if dispute.is_resolved and dispute.date_resolved is None:
            dispute.date_resolved = dispute.updated_at or timezone.now()
        key = (booking.pk, opened_by_id)
        dispute.is_canonical = key not in canonical_keys
        canonical_keys.add(key)
        dispute.save(
            update_fields=(
                "public_id",
                "opened_by_id",
                "subject_user_id",
                "artist_id",
                "client_id",
                "dispute_type",
                "reason",
                "status",
                "is_resolved",
                "date_resolved",
                "is_canonical",
            )
        )

    for evidence in Evidence.objects.select_related("dispute").iterator():
        evidence.public_id = uuid.uuid4()
        evidence.uploaded_by_id = evidence.dispute.opened_by_id
        evidence.media_type = (
            "image" if evidence.media_type == "image" else "document"
        )
        evidence.save(
            update_fields=("public_id", "uploaded_by_id", "media_type")
        )


class Migration(migrations.Migration):
    dependencies = [
        ("artists", "0016_secure_content_moderation"),
        ("booking", "0018_secure_booking_domain"),
        ("dispute", "0010_alter_dispute_reason"),
        ("payment", "0016_secure_financial_domain"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AlterModelOptions(
            name="dispute",
            options={"ordering": ("-created_at", "-pk")},
        ),
        migrations.AlterModelOptions(
            name="disputeevidence",
            options={"ordering": ("created_at", "pk")},
        ),
        migrations.AddField(
            model_name="dispute",
            name="public_id",
            field=models.UUIDField(editable=False, null=True, unique=True),
        ),
        migrations.AddField(
            model_name="dispute",
            name="is_canonical",
            field=models.BooleanField(default=False, editable=False),
        ),
        migrations.AddField(
            model_name="dispute",
            name="opened_by",
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="opened_disputes",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="dispute",
            name="subject_user",
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="disputes_against",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="dispute",
            name="moderator",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="moderated_disputes",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="dispute",
            name="refund",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="dispute_resolutions",
                to="payment.refund",
            ),
        ),
        migrations.AddField(
            model_name="dispute",
            name="resolution_code",
            field=models.CharField(
                blank=True,
                choices=(
                    ("no_action", "No action"),
                    ("warning", "Warning"),
                    ("reputation_penalty", "Reputation penalty"),
                    ("suspension", "Suspension"),
                    ("partial_refund", "Partial refund"),
                    ("full_refund", "Full refund"),
                ),
                default="",
                max_length=30,
            ),
        ),
        migrations.AddField(
            model_name="disputeevidence",
            name="public_id",
            field=models.UUIDField(editable=False, null=True, unique=True),
        ),
        migrations.AddField(
            model_name="disputeevidence",
            name="uploaded_by",
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="dispute_evidence",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="disputeevidence",
            name="created_at",
            field=models.DateTimeField(auto_now_add=True, default=timezone.now),
            preserve_default=False,
        ),
        migrations.AlterField(
            model_name="dispute",
            name="booking",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="disputes",
                to="booking.booking",
            ),
        ),
        migrations.AlterField(
            model_name="dispute",
            name="artist",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                to="artists.artist",
            ),
        ),
        migrations.AlterField(
            model_name="dispute",
            name="client",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="legacy_client_disputes",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AlterField(
            model_name="dispute",
            name="dispute_type",
            field=models.CharField(
                choices=(("artist", "Artist"), ("client", "Client")),
                max_length=20,
            ),
        ),
        migrations.AlterField(
            model_name="dispute",
            name="reason",
            field=models.CharField(
                choices=(
                    ("performance_quality", "Performance quality"),
                    ("cancellation", "Cancellation"),
                    ("no_show", "No show"),
                    ("miscommunication", "Miscommunication"),
                    ("delayed_payment", "Delayed payment"),
                    ("accommodation", "Accommodation"),
                    ("safety", "Safety"),
                    ("other", "Other"),
                ),
                default="other",
                max_length=50,
            ),
        ),
        migrations.AlterField(
            model_name="dispute",
            name="status",
            field=models.CharField(
                choices=(
                    ("open", "Open"),
                    ("under_review", "Under review"),
                    ("escalated", "Escalated"),
                    ("resolved", "Resolved"),
                    ("cancelled", "Cancelled"),
                ),
                default="open",
                max_length=20,
            ),
        ),
        migrations.AlterField(
            model_name="disputeevidence",
            name="file",
            field=models.FileField(
                max_length=500,
                upload_to=dispute.models.dispute_evidence_upload_to,
            ),
        ),
        migrations.AlterField(
            model_name="disputeevidence",
            name="media_type",
            field=models.CharField(
                choices=(("image", "Image"), ("document", "Document")),
                max_length=20,
            ),
        ),
        migrations.CreateModel(
            name="ContentReport",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("public_id", models.UUIDField(default=uuid.uuid4, editable=False, unique=True)),
                ("reason", models.CharField(choices=(("spam", "Spam"), ("harassment", "Harassment"), ("sexual_content", "Sexual content"), ("violence", "Violence"), ("copyright", "Copyright"), ("other", "Other")), max_length=30)),
                ("description", models.TextField(blank=True, default="")),
                ("status", models.CharField(choices=(("open", "Open"), ("actioned", "Actioned"), ("dismissed", "Dismissed")), default="open", max_length=20)),
                ("decision_note", models.TextField(blank=True, default="")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("resolved_at", models.DateTimeField(blank=True, null=True)),
                ("moderator", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="moderated_content_reports", to=settings.AUTH_USER_MODEL)),
                ("portfolio_item", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="content_reports", to="artists.portfolioitem")),
                ("reporter", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="content_reports", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ("-created_at", "-pk")},
        ),
        migrations.CreateModel(
            name="ReputationEvent",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("public_id", models.UUIDField(default=uuid.uuid4, editable=False, unique=True)),
                ("source", models.CharField(choices=(("booking_completion", "Booking completion"), ("dispute_resolution", "Dispute resolution"), ("moderation", "Moderation")), max_length=30)),
                ("delta", models.SmallIntegerField()),
                ("resulting_score", models.PositiveSmallIntegerField()),
                ("reason", models.CharField(max_length=500)),
                ("idempotency_key", models.CharField(editable=False, max_length=100, unique=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("booking", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="reputation_events", to="booking.booking")),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="created_reputation_events", to=settings.AUTH_USER_MODEL)),
                ("dispute", models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="reputation_event", to="dispute.dispute")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="reputation_events", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ("-created_at", "-pk")},
        ),
        migrations.RunPython(backfill_trust_domain, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="dispute",
            name="public_id",
            field=models.UUIDField(default=uuid.uuid4, editable=False, unique=True),
        ),
        migrations.AlterField(
            model_name="dispute",
            name="is_canonical",
            field=models.BooleanField(default=True, editable=False),
        ),
        migrations.AlterField(
            model_name="dispute",
            name="opened_by",
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="opened_disputes", to=settings.AUTH_USER_MODEL),
        ),
        migrations.AlterField(
            model_name="dispute",
            name="subject_user",
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="disputes_against", to=settings.AUTH_USER_MODEL),
        ),
        migrations.AlterField(
            model_name="disputeevidence",
            name="public_id",
            field=models.UUIDField(default=uuid.uuid4, editable=False, unique=True),
        ),
        migrations.AlterField(
            model_name="disputeevidence",
            name="uploaded_by",
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="dispute_evidence", to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddConstraint(
            model_name="dispute",
            constraint=models.UniqueConstraint(condition=Q(is_canonical=True), fields=("booking", "opened_by"), name="dispute_unique_opener_per_booking"),
        ),
        migrations.AddConstraint(
            model_name="dispute",
            constraint=models.CheckConstraint(condition=Q(status__in=("open", "under_review", "escalated", "resolved", "cancelled")), name="dispute_valid_status"),
        ),
        migrations.AddConstraint(
            model_name="dispute",
            constraint=models.CheckConstraint(condition=~Q(opened_by=F("subject_user")), name="dispute_distinct_parties"),
        ),
        migrations.AddConstraint(
            model_name="contentreport",
            constraint=models.UniqueConstraint(fields=("portfolio_item", "reporter"), name="content_report_unique_reporter_item"),
        ),
        migrations.AddConstraint(
            model_name="contentreport",
            constraint=models.CheckConstraint(condition=Q(status__in=("open", "actioned", "dismissed")), name="content_report_valid_status"),
        ),
        migrations.AddConstraint(
            model_name="reputationevent",
            constraint=models.CheckConstraint(condition=Q(resulting_score__gte=0) & Q(resulting_score__lte=100), name="reputation_result_between_0_100"),
        ),
    ]
