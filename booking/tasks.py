from celery import shared_task
from django.utils import timezone
from .models import Booking
from django.core.mail import send_mail
import logging
from django.conf import settings
from notification.models import Notification
from django.db import transaction

logger = logging.getLogger(__name__)

@shared_task
def send_payment_reminders():
    due_bookings = Booking.objects.filter(
        is_completed=False,
        has_sent_payment_reminder=False,
        status=Booking.Status.APPROVED,
        client__isnull=False,
    )
    for booking in due_bookings:
        if booking.is_event_due:
            logger.info(f"Sending payment reminder for booking {booking.booking_reference}")
            subject = f"Payment Reminder for Booking {booking.booking_reference}"
            message = f"Dear {booking.client.full_name},\n\n" \
                    f"This is a reminder that your payment for the booking of '{booking.event_name}' " \
                    f"on {booking.event_date} is due. Please ensure that your payment is completed." \
                    f"\n\nThank you!"
            send_mail(subject, message, settings.DEFAULT_FROM_EMAIL, [booking.client.email]) # type: ignore
            booking.has_sent_payment_reminder = True
            booking.save()

            Notification.objects.create(
                user = booking.client,
                notification_type = 'payment_reminder',
                title=f"Payment Reminder for Booking {booking.booking_reference}",
                description=message,
                booking=booking
            )

@shared_task
def expire_bookings():
    current = timezone.now()
    booking_ids = Booking.objects.filter(
        is_completed=False,
        status__in=(Booking.Status.PENDING, Booking.Status.AWAITING_DOWNPAYMENT),
        expires_at__isnull=False,
        expires_at__lte=current,
    ).values_list('pk', flat=True)
    for booking_id in booking_ids.iterator():
        with transaction.atomic():
            booking = Booking.objects.select_for_update().get(pk=booking_id)
            if (
                booking.status
                not in (Booking.Status.PENDING, Booking.Status.AWAITING_DOWNPAYMENT)
                or booking.expires_at is None
                or booking.expires_at > timezone.now()
            ):
                continue
            changed_at = timezone.now()
            booking.status = Booking.Status.EXPIRED
            booking.is_expired = True
            booking.state_changed_at = changed_at
            booking.save(
                update_fields=(
                    'status',
                    'is_expired',
                    'state_changed_at',
                    'updated_at',
                )
            )
            logger.info("Expired booking %s", booking.booking_reference)
