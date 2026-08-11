from django.db import IntegrityError, transaction

from booking.models import Booking
from dispute.models import Dispute

from .models import Review


class ReviewDomainError(Exception):
    pass


@transaction.atomic
def create_review(*, booking, client, rating, feedback=""):
    booking = Booking.objects.select_for_update().get(pk=booking.pk)
    if booking.client_id != client.pk:
        raise ReviewDomainError("Only the booking client can publish a review.")
    if booking.status != Booking.Status.COMPLETED or not booking.is_completed:
        raise ReviewDomainError("Only a completed booking can be reviewed.")
    if booking.disputes.filter(
        status__in=(
            Dispute.Status.OPEN,
            Dispute.Status.UNDER_REVIEW,
            Dispute.Status.ESCALATED,
        )
    ).exists():
        raise ReviewDomainError("Resolve the active dispute before publishing a review.")
    cleaned_feedback = " ".join((feedback or "").split())
    if len(cleaned_feedback) > 2000:
        raise ReviewDomainError("Feedback must be 2000 characters or fewer.")
    try:
        review = Review.objects.create(
            booking=booking,
            client=client,
            is_canonical=True,
            rating=rating,
            feedback=cleaned_feedback,
        )
    except IntegrityError as exc:
        raise ReviewDomainError("This booking already has a review.") from exc
    if not booking.is_reviewed:
        booking.is_reviewed = True
        booking.save(update_fields=("is_reviewed", "updated_at"))
    return review
