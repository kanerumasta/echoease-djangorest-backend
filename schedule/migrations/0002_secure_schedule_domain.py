import uuid

import django.core.validators
import django.db.models.deletion
from django.db import migrations, models
from django.db.models import F, Q
from django.utils import timezone


def backfill_schedule_domain(apps, schema_editor):
    Artist = apps.get_model("artists", "Artist")
    Availability = apps.get_model("schedule", "Availability")
    SchedulePolicy = apps.get_model("schedule", "SchedulePolicy")
    UnavailableDate = apps.get_model("schedule", "UnavailableDate")

    for model in (Availability, UnavailableDate):
        for instance in model.objects.filter(public_id__isnull=True).iterator():
            instance.public_id = uuid.uuid4()
            instance.save(update_fields=("public_id",))

    seen_windows = set()
    for window in Availability.objects.order_by("pk").iterator():
        key = (window.artist_id, window.day_of_week, window.start_time, window.end_time)
        if key in seen_windows:
            window.delete()
        else:
            seen_windows.add(key)

    seen_dates = set()
    for blocked in UnavailableDate.objects.order_by("pk").iterator():
        key = (blocked.artist_id, blocked.date)
        if key in seen_dates:
            blocked.delete()
        else:
            seen_dates.add(key)

    for artist_id in Artist.objects.values_list("pk", flat=True).iterator():
        SchedulePolicy.objects.get_or_create(artist_id=artist_id)


class Migration(migrations.Migration):
    dependencies = [
        ("artists", "0015_secure_artist_domain"),
        ("schedule", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="SchedulePolicy",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("public_id", models.UUIDField(default=uuid.uuid4, editable=False, unique=True)),
                ("timezone", models.CharField(default="Asia/Manila", max_length=64)),
                (
                    "minimum_notice_hours",
                    models.PositiveSmallIntegerField(
                        default=24,
                        validators=(django.core.validators.MaxValueValidator(8760),),
                    ),
                ),
                (
                    "maximum_advance_days",
                    models.PositiveSmallIntegerField(
                        default=365,
                        validators=(
                            django.core.validators.MinValueValidator(1),
                            django.core.validators.MaxValueValidator(730),
                        ),
                    ),
                ),
                (
                    "buffer_minutes",
                    models.PositiveSmallIntegerField(
                        default=0,
                        validators=(django.core.validators.MaxValueValidator(720),),
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "artist",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="schedule_policy",
                        to="artists.artist",
                    ),
                ),
            ],
        ),
        migrations.AddField(
            model_name="availability",
            name="public_id",
            field=models.UUIDField(editable=False, null=True, unique=True),
        ),
        migrations.AddField(
            model_name="availability",
            name="is_enabled",
            field=models.BooleanField(default=True),
        ),
        migrations.AddField(
            model_name="availability",
            name="created_at",
            field=models.DateTimeField(auto_now_add=True, default=timezone.now),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name="availability",
            name="updated_at",
            field=models.DateTimeField(auto_now=True, default=timezone.now),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name="unavailabledate",
            name="public_id",
            field=models.UUIDField(editable=False, null=True, unique=True),
        ),
        migrations.AddField(
            model_name="unavailabledate",
            name="reason",
            field=models.CharField(blank=True, default="", max_length=255),
        ),
        migrations.AddField(
            model_name="unavailabledate",
            name="created_at",
            field=models.DateTimeField(auto_now_add=True, default=timezone.now),
            preserve_default=False,
        ),
        migrations.AlterField(
            model_name="unavailabledate",
            name="artist",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="unavailable_dates",
                to="artists.artist",
            ),
        ),
        migrations.RunPython(backfill_schedule_domain, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="availability",
            name="public_id",
            field=models.UUIDField(default=uuid.uuid4, editable=False, unique=True),
        ),
        migrations.AlterField(
            model_name="unavailabledate",
            name="public_id",
            field=models.UUIDField(default=uuid.uuid4, editable=False, unique=True),
        ),
        migrations.AlterModelOptions(
            name="availability",
            options={"ordering": ("day_of_week", "start_time", "pk")},
        ),
        migrations.AlterModelOptions(
            name="unavailabledate",
            options={"ordering": ("date", "pk")},
        ),
        migrations.AddConstraint(
            model_name="availability",
            constraint=models.CheckConstraint(
                condition=Q(start_time__lt=F("end_time")),
                name="schedule_availability_start_before_end",
            ),
        ),
        migrations.AddConstraint(
            model_name="availability",
            constraint=models.UniqueConstraint(
                fields=("artist", "day_of_week", "start_time", "end_time"),
                name="schedule_unique_exact_availability",
            ),
        ),
        migrations.AddConstraint(
            model_name="unavailabledate",
            constraint=models.UniqueConstraint(
                fields=("artist", "date"),
                name="schedule_unique_unavailable_date",
            ),
        ),
    ]
