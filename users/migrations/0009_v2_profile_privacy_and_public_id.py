import uuid

from django.db import migrations, models
from django.utils import timezone


def populate_public_ids_and_profiles(apps, schema_editor):
    UserAccount = apps.get_model("users", "UserAccount")
    Profile = apps.get_model("users", "Profile")

    for user in UserAccount.objects.filter(public_id__isnull=True).iterator():
        user.public_id = uuid.uuid4()
        user.save(update_fields=("public_id",))

    users_with_profiles = Profile.objects.exclude(user_id=None).values_list(
        "user_id", flat=True
    )
    for user_id in UserAccount.objects.exclude(id__in=users_with_profiles).values_list(
        "id", flat=True
    ).iterator():
        Profile.objects.create(user_id=user_id)


class Migration(migrations.Migration):
    dependencies = [
        ("users", "0008_useraccount_government_id_back"),
    ]

    operations = [
        migrations.AddField(
            model_name="useraccount",
            name="public_id",
            field=models.UUIDField(editable=False, null=True, unique=True),
        ),
        migrations.AddField(
            model_name="profile",
            name="bio",
            field=models.CharField(blank=True, default="", max_length=500),
        ),
        migrations.AddField(
            model_name="profile",
            name="visibility",
            field=models.CharField(
                choices=[("public", "Public"), ("private", "Private")],
                default="public",
                max_length=20,
            ),
        ),
        migrations.AddField(
            model_name="profile",
            name="show_location",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="profile",
            name="show_social_links",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="profile",
            name="created_at",
            field=models.DateTimeField(auto_now_add=True, default=timezone.now),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name="profile",
            name="updated_at",
            field=models.DateTimeField(auto_now=True, default=timezone.now),
            preserve_default=False,
        ),
        migrations.AlterField(
            model_name="useraccount",
            name="role",
            field=models.CharField(
                blank=True,
                choices=[
                    ("client", "Client"),
                    ("artist", "Artist"),
                    ("moderator", "Moderator"),
                    ("admin", "Administrator"),
                ],
                default="client",
                max_length=20,
                null=True,
            ),
        ),
        migrations.RunPython(
            populate_public_ids_and_profiles,
            reverse_code=migrations.RunPython.noop,
        ),
        migrations.AlterField(
            model_name="useraccount",
            name="public_id",
            field=models.UUIDField(default=uuid.uuid4, editable=False, unique=True),
        ),
    ]
