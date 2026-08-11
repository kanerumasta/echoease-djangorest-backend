import uuid

import django.core.validators
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
from django.db.models import Q


def backfill_reviews(apps, schema_editor):
    Review = apps.get_model("review", "Review")
    canonical_bookings = set()
    for review in Review.objects.select_related("booking").order_by(
        "created_at", "pk"
    ).iterator():
        if review.booking.client_id is None:
            raise RuntimeError(
                f"Review {review.pk} has a booking without a client and must be reconciled."
            )
        review.public_id = uuid.uuid4()
        review.client_id = review.booking.client_id
        review.feedback = review.feedback or ""
        review.rating = max(1, min(5, review.rating))
        review.is_canonical = review.booking_id not in canonical_bookings
        canonical_bookings.add(review.booking_id)
        review.save(
            update_fields=(
                "public_id",
                "client_id",
                "feedback",
                "rating",
                "is_canonical",
            )
        )


class Migration(migrations.Migration):
    dependencies = [
        ("booking", "0018_secure_booking_domain"),
        ("review", "0002_alter_review_feedback"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AlterModelOptions(
            name="review",
            options={"ordering": ("-created_at", "-pk")},
        ),
        migrations.AlterUniqueTogether(name="review", unique_together=set()),
        migrations.AddField(
            model_name="review",
            name="public_id",
            field=models.UUIDField(editable=False, null=True, unique=True),
        ),
        migrations.AddField(
            model_name="review",
            name="is_canonical",
            field=models.BooleanField(default=False, editable=False),
        ),
        migrations.AlterField(
            model_name="review",
            name="booking",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="reviews",
                to="booking.booking",
            ),
        ),
        migrations.AlterField(
            model_name="review",
            name="client",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="reviews_written",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AlterField(
            model_name="review",
            name="feedback",
            field=models.TextField(blank=True, default=""),
        ),
        migrations.AlterField(
            model_name="review",
            name="rating",
            field=models.PositiveSmallIntegerField(
                validators=(
                    django.core.validators.MinValueValidator(1),
                    django.core.validators.MaxValueValidator(5),
                )
            ),
        ),
        migrations.RunPython(backfill_reviews, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="review",
            name="public_id",
            field=models.UUIDField(default=uuid.uuid4, editable=False, unique=True),
        ),
        migrations.AlterField(
            model_name="review",
            name="is_canonical",
            field=models.BooleanField(default=True, editable=False),
        ),
        migrations.AddConstraint(
            model_name="review",
            constraint=models.UniqueConstraint(
                condition=Q(is_canonical=True),
                fields=("booking",),
                name="review_unique_canonical_booking",
            ),
        ),
        migrations.AddConstraint(
            model_name="review",
            constraint=models.CheckConstraint(
                condition=Q(rating__gte=1) & Q(rating__lte=5),
                name="review_rating_between_1_5",
            ),
        ),
    ]
