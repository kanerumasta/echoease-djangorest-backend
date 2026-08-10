from celery import shared_task
from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from .delivery import process_account_email_delivery
from .models import AccountEmailDelivery, AuthenticationSession


@shared_task(bind=True, max_retries=5)
def deliver_account_email(self, delivery_id):
    delivered = process_account_email_delivery(delivery_id)
    if not delivered:
        raise self.retry(countdown=min(2 ** self.request.retries * 60, 3600))
    return True


@shared_task
def dispatch_due_account_emails():
    delivery_ids = list(
        AccountEmailDelivery.objects.filter(
            status__in=(
                AccountEmailDelivery.Status.PENDING,
                AccountEmailDelivery.Status.FAILED,
            ),
            attempts__lt=settings.AUTH_EMAIL_MAX_ATTEMPTS,
            next_attempt_at__lte=timezone.now(),
        ).values_list("id", flat=True)[:100]
    )
    for delivery_id in delivery_ids:
        deliver_account_email.delay(str(delivery_id))
    return len(delivery_ids)


@shared_task
def cleanup_authentication_sessions():
    cutoff = timezone.now() - timezone.timedelta(
        days=settings.AUTH_V2_SESSION_RETENTION_DAYS
    )
    stale = AuthenticationSession.objects.filter(
        Q(expires_at__lt=cutoff) | Q(revoked_at__lt=cutoff)
    )
    count = stale.count()
    stale.delete()
    return count

