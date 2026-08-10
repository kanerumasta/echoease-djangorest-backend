from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("chat", "0010_message_mark_deleted"),
    ]

    operations = [
        migrations.AlterModelOptions(
            name="message",
            options={"ordering": ("created_at", "pk")},
        ),
    ]
