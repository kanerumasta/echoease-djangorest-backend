from django.db.models.signals import post_save
from django.dispatch import receiver
from .models import Booking
from django.conf import settings
import requests
from notification.models import Notification
from logs.models import TransactionLogs
from notification.utils import notify_client_of_completed_booking, notify_artist_of_completed_booking
import logging


logger = logging.getLogger(__name__)

@receiver(post_save, sender=Booking)
def setLatLong(sender, instance, created, **kwargs):
    if created and settings.DISTANCE_MATRIX_ENABLED:
        url = settings.DISTANCE_MATRIX_API_URL
        key = settings.DISTANCE_MATRIX_API_KEY
        if not url or not key:
            logger.warning(
                "Booking geocoding skipped because it is not configured",
                extra={"booking_id": instance.pk},
            )
            return
        address = f'{instance.street}, {instance.barangay}, {instance.municipality}, {instance.province}, Philippines'
        params = {
            "address":address,
            "key":key,
        }
        try:
            response = requests.post(url, params=params, timeout=10)
            response.raise_for_status()
            data = response.json()
            lat = data['result'][0]['geometry']['location']['lat']
            long = data['result'][0]['geometry']['location']['lng']
            instance.latitude = lat
            instance.longitude = long
            instance.save()
        except Exception:
            # Do not log the request URL or exception text: both may contain the API key.
            logger.warning(
                "Booking geocoding failed",
                extra={"booking_id": instance.pk},
            )
            return



@receiver(post_save, sender = Booking)
def generate_booking_reference(sender, instance, created, **kwargs):
    if created and not instance.booking_reference:
        instance.booking_reference = f"BKG{instance.id:06d}"
        instance.save()
@receiver(post_save, sender = Booking)
def log_booking(sender, instance, created, **kwargs):
    transaction_type = 'BOOKING'
    if created:
        try:
            TransactionLogs.objects.create(
                transaction_type=transaction_type,
                message=f"New booking created {instance.pk} by {instance.client.first_name}{instance.client.last_name} : artist:{instance.artist.user.first_name} {instance.artist.user.last_name}"
            )
        except Exception as e:
            print('Error logging', e)
    else:
        try:
            TransactionLogs.objects.create(
                transaction_type=transaction_type,
                message=f"Booking {instance.pk} status updated to {instance.status}"
            )
        except Exception as e:
            print("Error logging", e)
