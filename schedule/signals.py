from django.db.models.signals import post_save
from django.dispatch import receiver

from artists.models import Artist

from .models import SchedulePolicy


@receiver(post_save, sender=Artist)
def create_schedule_policy(sender, instance, created, **kwargs):
    if created:
        SchedulePolicy.objects.get_or_create(artist=instance)
