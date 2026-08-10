from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .emails import send_account_email_now
from .models import AccountEmailDelivery


def process_account_email_delivery(delivery_id):
    with transaction.atomic():
        delivery = (
            AccountEmailDelivery.objects.select_for_update()
            .select_related("user")
            .get(id=delivery_id)
        )
        if delivery.status == AccountEmailDelivery.Status.SENT:
            return True
        if delivery.status == AccountEmailDelivery.Status.PROCESSING:
            return True
        if delivery.attempts >= settings.AUTH_EMAIL_MAX_ATTEMPTS:
            return False
        delivery.status = AccountEmailDelivery.Status.PROCESSING
        delivery.attempts += 1
        delivery.last_error = ""
        delivery.save(update_fields=("status", "attempts", "last_error", "updated_at"))
        user = delivery.user
        purpose = delivery.purpose

    try:
        send_account_email_now(user, purpose)
    except Exception as exc:
        delay_minutes = min(2 ** delivery.attempts, 60)
        AccountEmailDelivery.objects.filter(id=delivery_id).update(
            status=AccountEmailDelivery.Status.FAILED,
            last_error=exc.__class__.__name__[:255],
            next_attempt_at=timezone.now() + timedelta(minutes=delay_minutes),
        )
        return False

    AccountEmailDelivery.objects.filter(id=delivery_id).update(
        status=AccountEmailDelivery.Status.SENT,
        sent_at=timezone.now(),
        last_error="",
    )
    return True


def queue_account_email(user, purpose):
    delivery = AccountEmailDelivery.objects.create(user=user, purpose=purpose)
    if settings.AUTH_EMAIL_DELIVERY_SYNC:
        process_account_email_delivery(delivery.id)
    else:
        from .tasks import deliver_account_email

        transaction.on_commit(lambda: deliver_account_email.delay(str(delivery.id)))
    return delivery

