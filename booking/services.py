from datetime import timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone

from artists.models import Artist, Rate
from notification.models import Notification
from payment.models import Payment
from schedule.services import BLOCKING_BOOKING_STATUSES, resolved_windows_for_date

from .models import Booking


class BookingDomainError(Exception):
    pass


class BookingConflictError(BookingDomainError):
    pass


def _overlapping_blocking_bookings(*, artist, event_date, start_time, end_time):
    return Booking.objects.filter(
        artist=artist,
        event_date=event_date,
        status__in=BLOCKING_BOOKING_STATUSES,
        start_time__lt=end_time,
        end_time__gt=start_time,
    )


@transaction.atomic
def create_booking(*, client, artist, rate, booking_data):
    artist = Artist.objects.select_for_update().select_related("user").get(pk=artist.pk)
    rate = Rate.objects.select_for_update().get(pk=rate.pk, artist=artist)
    if artist.user_id == client.pk:
        raise BookingDomainError("You cannot book your own artist profile.")
    if (
        artist.status != Artist.Status.ACTIVE
        or not artist.user.is_active
        or not artist.user.is_verified
        or artist.user.is_deactivated
        or artist.user.is_suspended
    ):
        raise BookingDomainError("This artist is not currently bookable.")
    if rate.amount <= 0:
        raise BookingDomainError("The selected rate has an invalid amount.")

    event_date = booking_data["event_date"]
    start_time = booking_data["start_time"]
    end_time = booking_data["end_time"]
    if start_time >= end_time:
        raise BookingDomainError("End time must be after start time.")

    available_windows = resolved_windows_for_date(artist, event_date)
    if not any(
        window["start_time"] <= start_time and window["end_time"] >= end_time
        for window in available_windows
    ):
        raise BookingConflictError("The requested time is not available.")
    if _overlapping_blocking_bookings(
        artist=artist,
        event_date=event_date,
        start_time=start_time,
        end_time=end_time,
    ).exists():
        raise BookingConflictError("The requested time conflicts with another booking.")

    try:
        booking = Booking.objects.create(
            client=client,
            artist=artist,
            rate=rate,
            amount=rate.amount,
            rate_name_snapshot=rate.name,
            rate_description_snapshot=rate.description or "",
            expires_at=timezone.now() + timedelta(hours=48),
            **booking_data,
        )
    except IntegrityError as exc:
        raise BookingConflictError("The requested time is no longer available.") from exc

    Notification.objects.create(
        user=artist.user,
        notification_type="new_booking",
        title="New booking request",
        description=f"A booking request was submitted for {booking.event_date}.",
        booking=booking,
    )
    return booking


@transaction.atomic
def decide_booking(*, booking, actor, decision, reason=""):
    booking = Booking.objects.select_for_update().get(pk=booking.pk)
    if booking.artist.user_id != actor.pk:
        raise BookingDomainError("Only the booked artist can decide this request.")
    if booking.status != Booking.Status.PENDING:
        raise BookingDomainError("Only pending bookings can be accepted or rejected.")

    changed_at = timezone.now()
    if decision == "accept":
        conflicts = _overlapping_blocking_bookings(
            artist=booking.artist,
            event_date=booking.event_date,
            start_time=booking.start_time,
            end_time=booking.end_time,
        ).exclude(pk=booking.pk)
        if conflicts.exists():
            raise BookingConflictError("This time now conflicts with another booking.")
        booking.status = Booking.Status.AWAITING_DOWNPAYMENT
        booking.accepted_at = changed_at
        booking.expires_at = changed_at + timedelta(hours=48)
        booking.decline_reason = None
        notification_type = "booking_confirmation"
        title = "Booking request accepted"
        description = "Your booking was accepted and is awaiting the downpayment."
    elif decision == "reject":
        cleaned_reason = reason.strip()
        if not cleaned_reason:
            raise BookingDomainError("A rejection reason is required.")
        booking.status = Booking.Status.REJECTED
        booking.rejected_at = changed_at
        booking.decline_reason = cleaned_reason
        notification_type = "booking_rejected"
        title = "Booking request rejected"
        description = cleaned_reason
    else:
        raise BookingDomainError("Unsupported booking decision.")

    booking.state_changed_at = changed_at
    booking.save(
        update_fields=(
            "status",
            "accepted_at",
            "rejected_at",
            "expires_at",
            "decline_reason",
            "state_changed_at",
            "updated_at",
        )
    )
    Notification.objects.create(
        user=booking.client,
        notification_type=notification_type,
        title=title,
        description=description,
        booking=booking,
    )
    return booking


@transaction.atomic
def cancel_booking(*, booking, actor, reason):
    booking = Booking.objects.select_for_update().get(pk=booking.pk)
    if actor.pk not in (booking.client_id, booking.artist.user_id):
        raise BookingDomainError("Only booking participants can cancel this booking.")
    if booking.status not in (
        Booking.Status.PENDING,
        Booking.Status.AWAITING_DOWNPAYMENT,
        Booking.Status.APPROVED,
    ):
        raise BookingDomainError("This booking can no longer be cancelled.")
    if Payment.objects.filter(booking=booking, payment_status="paid").exists():
        raise BookingDomainError(
            "This booking has a payment and must use the financial cancellation workflow."
        )
    cleaned_reason = reason.strip()
    if not cleaned_reason:
        raise BookingDomainError("A cancellation reason is required.")

    changed_at = timezone.now()
    cancelled_by = (
        Booking.CancelledBy.CLIENT
        if actor.pk == booking.client_id
        else Booking.CancelledBy.ARTIST
    )
    booking.status = Booking.Status.CANCELLED
    booking.cancelled_by = cancelled_by
    booking.cancel_reason = cleaned_reason
    booking.cancelled_at = changed_at
    booking.state_changed_at = changed_at
    booking.save(
        update_fields=(
            "status",
            "cancelled_by",
            "cancel_reason",
            "cancelled_at",
            "state_changed_at",
            "updated_at",
        )
    )
    recipient = booking.artist.user if cancelled_by == Booking.CancelledBy.CLIENT else booking.client
    Notification.objects.create(
        user=recipient,
        notification_type="booking_cancelled",
        title="Booking cancelled",
        description=cleaned_reason,
        booking=booking,
    )
    return booking
