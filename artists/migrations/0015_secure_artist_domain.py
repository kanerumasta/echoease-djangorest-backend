import uuid

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion
from django.utils import timezone
from django.utils.text import slugify


def populate_public_ids_slugs_and_payouts(apps, schema_editor):
    Artist = apps.get_model("artists", "Artist")
    ArtistApplication = apps.get_model("artists", "ArtistApplication")
    ArtistPayoutAccount = apps.get_model("artists", "ArtistPayoutAccount")
    Portfolio = apps.get_model("artists", "Portfolio")
    PortfolioItem = apps.get_model("artists", "PortfolioItem")
    PortfolioItemMedia = apps.get_model("artists", "PortfolioItemMedia")
    Rate = apps.get_model("artists", "Rate")

    for model in (Artist, ArtistApplication, PortfolioItem, PortfolioItemMedia, Rate):
        for instance in model.objects.filter(public_id__isnull=True).iterator():
            instance.public_id = uuid.uuid4()
            instance.save(update_fields=("public_id",))

    used_slugs = set()
    for artist in Artist.objects.order_by("pk").select_related("user").iterator():
        user_name = " ".join(
            part for part in (artist.user.first_name, artist.user.last_name) if part
        )
        base = slugify(artist.stage_name or user_name) or "artist"
        candidate = base
        counter = 2
        while candidate in used_slugs:
            candidate = f"{base}-{counter}"
            counter += 1
        artist.slug = candidate
        artist.save(update_fields=("slug",))
        Portfolio.objects.get_or_create(artist_id=artist.pk)
        used_slugs.add(candidate)

    key = settings.ENCRYPTION_KEY

    def migrate_payout(user_id, channel_code, holder_name, encrypted, plaintext):
        if not user_id or not any((channel_code, holder_name, encrypted, plaintext)):
            return
        encrypted_value = bytes(encrypted) if encrypted else None
        last_four = ""
        if plaintext:
            last_four = plaintext[-4:]
            if not encrypted_value:
                if not key:
                    raise RuntimeError(
                        "ENCRYPTION_KEY is required to migrate artist payout data."
                    )
                encrypted_value = Fernet(key).encrypt(plaintext.encode())
        elif encrypted_value and key:
            try:
                last_four = Fernet(key).decrypt(encrypted_value).decode()[-4:]
            except (InvalidToken, UnicodeDecodeError):
                last_four = ""
        if not encrypted_value:
            return
        ArtistPayoutAccount.objects.update_or_create(
            user_id=user_id,
            defaults={
                "channel_code": channel_code or "",
                "account_holder_name": holder_name or "",
                "encrypted_account_number": encrypted_value,
                "account_number_last_four": last_four,
                "encryption_key_version": settings.DATA_ENCRYPTION_KEY_VERSION,
            },
        )

    for artist in Artist.objects.exclude(user_id=None).iterator():
        migrate_payout(
            artist.user_id,
            artist.channel_code,
            artist.account_holder_name,
            artist.encrypted_account_number,
            artist.account_number,
        )

    for application in ArtistApplication.objects.exclude(user_id=None).iterator():
        if ArtistPayoutAccount.objects.filter(user_id=application.user_id).exists():
            continue
        migrate_payout(
            application.user_id,
            application.channel_code,
            application.account_holder_name,
            None,
            application.account_number,
        )


class Migration(migrations.Migration):
    dependencies = [
        ("artists", "0014_portfolioitem_reported"),
        ("users", "0009_v2_profile_privacy_and_public_id"),
    ]

    operations = [
        migrations.CreateModel(
            name="ArtistPayoutAccount",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("channel_code", models.CharField(max_length=20)),
                ("account_holder_name", models.CharField(max_length=255)),
                ("encrypted_account_number", models.BinaryField(max_length=512)),
                ("account_number_last_four", models.CharField(max_length=4)),
                ("encryption_key_version", models.PositiveSmallIntegerField(default=1)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "user",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="artist_payout_account",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
        ),
        migrations.AddField(
            model_name="artist",
            name="public_id",
            field=models.UUIDField(editable=False, null=True, unique=True),
        ),
        migrations.AddField(
            model_name="artistapplication",
            name="public_id",
            field=models.UUIDField(editable=False, null=True, unique=True),
        ),
        migrations.AddField(
            model_name="portfolioitem",
            name="public_id",
            field=models.UUIDField(editable=False, null=True, unique=True),
        ),
        migrations.AddField(
            model_name="portfolioitemmedia",
            name="public_id",
            field=models.UUIDField(editable=False, null=True, unique=True),
        ),
        migrations.AddField(
            model_name="rate",
            name="public_id",
            field=models.UUIDField(editable=False, null=True, unique=True),
        ),
        migrations.AddField(
            model_name="artistapplication",
            name="reviewed_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="artistapplication",
            name="reviewed_by",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="reviewed_artist_applications",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="artistapplication",
            name="rejection_reason",
            field=models.CharField(blank=True, default="", max_length=500),
        ),
        migrations.AddField(
            model_name="portfolioitem",
            name="created_at",
            field=models.DateTimeField(auto_now_add=True, default=timezone.now),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name="portfolioitem",
            name="updated_at",
            field=models.DateTimeField(auto_now=True, default=timezone.now),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name="portfolioitemmedia",
            name="created_at",
            field=models.DateTimeField(auto_now_add=True, default=timezone.now),
            preserve_default=False,
        ),
        migrations.AlterField(
            model_name="artistapplication",
            name="status",
            field=models.CharField(
                choices=[
                    ("under_review", "Under Review"),
                    ("approved", "Approved"),
                    ("rejected", "Rejected"),
                    ("withdrawn", "Withdrawn"),
                ],
                default="under_review",
                max_length=50,
            ),
        ),
        migrations.AlterField(
            model_name="artistapplication",
            name="user",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="artist_applications",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.RunPython(
            populate_public_ids_slugs_and_payouts,
            reverse_code=migrations.RunPython.noop,
        ),
        migrations.RemoveField(
            model_name="artist",
            name="account_holder_name",
        ),
        migrations.RemoveField(
            model_name="artist",
            name="account_number",
        ),
        migrations.RemoveField(
            model_name="artist",
            name="channel_code",
        ),
        migrations.RemoveField(
            model_name="artist",
            name="encrypted_account_number",
        ),
        migrations.RemoveField(
            model_name="artistapplication",
            name="account_holder_name",
        ),
        migrations.RemoveField(
            model_name="artistapplication",
            name="account_number",
        ),
        migrations.RemoveField(
            model_name="artistapplication",
            name="channel_code",
        ),
        migrations.AlterField(
            model_name="artist",
            name="public_id",
            field=models.UUIDField(default=uuid.uuid4, editable=False, unique=True),
        ),
        migrations.AlterField(
            model_name="artistapplication",
            name="public_id",
            field=models.UUIDField(default=uuid.uuid4, editable=False, unique=True),
        ),
        migrations.AlterField(
            model_name="portfolioitem",
            name="public_id",
            field=models.UUIDField(default=uuid.uuid4, editable=False, unique=True),
        ),
        migrations.AlterField(
            model_name="portfolioitemmedia",
            name="public_id",
            field=models.UUIDField(default=uuid.uuid4, editable=False, unique=True),
        ),
        migrations.AlterField(
            model_name="rate",
            name="public_id",
            field=models.UUIDField(default=uuid.uuid4, editable=False, unique=True),
        ),
        migrations.AlterField(
            model_name="artist",
            name="slug",
            field=models.SlugField(blank=True, max_length=255, null=True, unique=True),
        ),
        migrations.AlterModelOptions(
            name="artistapplication",
            options={"ordering": ("-created", "-pk")},
        ),
        migrations.AlterModelOptions(
            name="rate",
            options={"ordering": ("amount", "pk")},
        ),
        migrations.AddConstraint(
            model_name="artistapplication",
            constraint=models.UniqueConstraint(
                condition=models.Q(status="under_review"),
                fields=("user",),
                name="unique_pending_artist_application_per_user",
            ),
        ),
    ]
