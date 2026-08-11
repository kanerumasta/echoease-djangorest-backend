import uuid

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("logs", "0005_backfill_operational_log_ids")]

    operations = [
        migrations.AlterField(
            model_name="userlogs",
            name="public_id",
            field=models.UUIDField(default=uuid.uuid4, editable=False, unique=True),
        ),
        migrations.AlterField(
            model_name="transactionlogs",
            name="public_id",
            field=models.UUIDField(default=uuid.uuid4, editable=False, unique=True),
        ),
    ]
