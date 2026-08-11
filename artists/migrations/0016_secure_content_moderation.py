from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("artists", "0015_secure_artist_domain")]

    operations = [
        migrations.AddField(
            model_name="portfolioitem",
            name="moderated_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="portfolioitem",
            name="moderation_status",
            field=models.CharField(
                choices=(
                    ("visible", "Visible"),
                    ("under_review", "Under review"),
                    ("removed", "Removed"),
                ),
                default="visible",
                max_length=20,
            ),
        ),
    ]
