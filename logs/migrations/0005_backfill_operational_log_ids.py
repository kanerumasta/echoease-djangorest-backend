import uuid

from django.db import migrations


def backfill_public_ids(apps, schema_editor):
    for model_name in ("UserLogs", "TransactionLogs"):
        Model = apps.get_model("logs", model_name)
        for event in Model.objects.filter(public_id__isnull=True).iterator(chunk_size=500):
            event.public_id = uuid.uuid4()
            event.save(update_fields=("public_id",))


class Migration(migrations.Migration):
    dependencies = [
        ("logs", "0004_alter_transactionlogs_options_alter_userlogs_options_and_more"),
    ]

    operations = [migrations.RunPython(backfill_public_ids, migrations.RunPython.noop)]
