from datetime import timedelta

from celery import shared_task
from django.utils import timezone

from .models import WebSocketTicket


@shared_task
def cleanup_websocket_tickets():
    cutoff = timezone.now() - timedelta(days=1)
    expired = WebSocketTicket.objects.filter(expires_at__lt=cutoff)
    deleted, _ = expired.delete()
    return deleted
