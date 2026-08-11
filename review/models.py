import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q

from booking.models import Booking


class Review(models.Model):
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    is_canonical = models.BooleanField(default=True, editable=False)
    booking = models.ForeignKey(
        Booking,
        on_delete=models.PROTECT,
        related_name="reviews",
    )
    rating = models.PositiveSmallIntegerField(
        validators=(MinValueValidator(1), MaxValueValidator(5))
    )
    client = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="reviews_written",
    )
    feedback = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    def clean(self):
        super().clean()
        if self.rating < 1 or self.rating > 5:
            raise ValidationError({"rating": "Rating must be between 1 and 5."})
        if len(self.feedback or "") > 2000:
            raise ValidationError({"feedback": "Feedback must be 2000 characters or fewer."})
        if self.booking_id and self.client_id != self.booking.client_id:
            raise ValidationError("Only the booking client can author its review.")
        if self.pk:
            original = Review.objects.filter(pk=self.pk).values(
                "booking_id", "client_id", "rating", "feedback"
            ).first()
            if original and any(
                (
                    original["booking_id"] != self.booking_id,
                    original["client_id"] != self.client_id,
                    original["rating"] != self.rating,
                    original["feedback"] != self.feedback,
                )
            ):
                raise ValidationError("Published reviews are immutable.")

    def save(self, *args, **kwargs):
        self.clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"Review for booking {self.booking.booking_reference}"

    class Meta:
        ordering = ("-created_at", "-pk")
        constraints = [
            models.UniqueConstraint(
                fields=("booking",),
                condition=Q(is_canonical=True),
                name="review_unique_canonical_booking",
            ),
            models.CheckConstraint(
                condition=Q(rating__gte=1) & Q(rating__lte=5),
                name="review_rating_between_1_5",
            ),
        ]
