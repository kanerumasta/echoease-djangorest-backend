from django.db.models.signals import post_save
from django.dispatch import receiver
from django.utils.text import slugify

from .models import Artist, Portfolio


@receiver(post_save, sender=Artist)
def generate_slug(sender, instance, created, **kwargs):
    if created and not instance.slug:
        base = slugify(instance.stage_name or instance.user.full_name) or "artist"
        candidate = base
        counter = 2
        while Artist.objects.filter(slug=candidate).exclude(pk=instance.pk).exists():
            candidate = f"{base}-{counter}"
            counter += 1
        instance.slug = candidate
        instance.save(update_fields=("slug",))


@receiver(post_save, sender=Artist)
def create_portfolio(sender, instance, created, **kwargs):
    if created:
        Portfolio.objects.get_or_create(artist=instance)
