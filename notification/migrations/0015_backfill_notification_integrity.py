import uuid

from django.db import migrations


def backfill_notifications(apps, schema_editor):
    Notification = apps.get_model("notification", "Notification")
    orphan_count = Notification.objects.filter(user__isnull=True).count()
    if orphan_count:
        raise RuntimeError(
            f"Cannot secure notifications: {orphan_count} notifications have no owner. "
            "Assign or remove those rows before retrying the migration."
        )
    for notification in Notification.objects.all().iterator():
        updates = []
        if notification.public_id is None:
            notification.public_id = uuid.uuid4()
            updates.append("public_id")
        if notification.is_read and notification.read_at is None:
            notification.read_at = notification.created_at
            updates.append("read_at")
        if updates:
            notification.save(update_fields=updates)


class Migration(migrations.Migration):
    dependencies = [("notification", "0014_alter_notification_options_notification_chat_message_and_more")]

    operations = [migrations.RunPython(backfill_notifications, migrations.RunPython.noop)]
