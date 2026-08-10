from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("notification", "0012_alter_notification_notification_type"),
    ]

    operations = [
        migrations.AlterModelOptions(
            name="notification",
            options={"ordering": ["is_read", "-created_at", "-pk"]},
        ),
    ]
