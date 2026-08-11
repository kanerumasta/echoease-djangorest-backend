from django.utils import timezone

from .models import Notification


def visible_notifications(user):
    return Notification.objects.filter(user=user, deleted_at__isnull=True)


def mark_notification_read(notification):
    notification.read()
    return notification


def mark_all_notifications_read(user):
    return visible_notifications(user).filter(is_read=False).update(
        is_read=True,
        read_at=timezone.now(),
    )


def delete_notification(notification):
    if notification.deleted_at is None:
        notification.deleted_at = timezone.now()
        notification.save(update_fields=("deleted_at",))
