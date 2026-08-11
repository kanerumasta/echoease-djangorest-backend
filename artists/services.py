import os

from django.core.files import File
from django.db import transaction
from django.utils import timezone

from notification.models import Notification
from users.models import UserAccount
from media_security.models import MediaScanStatus

from .models import (
    Artist,
    ArtistApplication,
    PortfolioItem,
    PortfolioItemMedia,
)


class ApplicationDecisionError(Exception):
    pass


def _copy_field_file(source, target, field_name):
    if not source:
        return False
    source.open("rb")
    try:
        getattr(target, field_name).save(
            os.path.basename(source.name),
            File(source.file),
            save=False,
        )
    finally:
        source.close()
    return True


@transaction.atomic
def decide_artist_application(application, *, reviewer, decision, reason=""):
    application = ArtistApplication.objects.select_for_update().get(pk=application.pk)
    if application.status != ArtistApplication.Status.UNDER_REVIEW:
        raise ApplicationDecisionError("This application has already been reviewed.")
    if application.user is None:
        raise ApplicationDecisionError("The application has no account owner.")

    if decision == "reject":
        if not reason.strip():
            raise ApplicationDecisionError("A rejection reason is required.")
        application.status = ArtistApplication.Status.REJECTED
        application.rejection_reason = reason.strip()
    elif decision == "approve":
        if application.media_scan_status != MediaScanStatus.CLEAN:
            raise ApplicationDecisionError("Application media has not passed security scanning.")
        artist, created = Artist.objects.get_or_create(
            user=application.user,
            defaults={
                "bio": application.bio,
                "stage_name": application.stage_name,
                "fb_link": application.fb_link,
                "instagram": application.instagram,
                "twitter": application.twitter,
                "spotify": application.spotify,
                "youtube": application.youtube,
                "idol": application.idol,
                "years_experience": application.years_experience,
            },
        )
        if created:
            copied_awards = [
                field_name
                for field_name in ("award_image1", "award_image2", "award_image3")
                if _copy_field_file(getattr(application, field_name), artist, field_name)
            ]
            if copied_awards:
                artist.save(update_fields=copied_awards)
            artist.genres.set(application.genres.all())
            sample_files = [
                application.sample_video1,
                application.sample_video2,
                application.sample_video3,
            ]
            if any(sample_files):
                item = PortfolioItem.objects.create(
                    portfolio=artist.portfolio,
                    title="Application samples",
                    description="Media supplied during artist verification.",
                    group="portfolio",
                )
                for sample_file in sample_files:
                    if not sample_file:
                        continue
                    media = PortfolioItemMedia(
                        portfolio_item=item,
                        media_type="video",
                        scan_status=MediaScanStatus.CLEAN,
                        scanned_at=application.media_scanned_at or timezone.now(),
                    )
                    _copy_field_file(sample_file, media, "file")
                    media.save()
        application.user.role = UserAccount.Role.ARTIST
        application.user.save(update_fields=("role",))
        application.status = ArtistApplication.Status.APPROVED
        application.rejection_reason = ""
        Notification.objects.create(
            user=application.user,
            notification_type="application_accepted",
            title="Your artist application was approved",
            description="Your artist profile is ready to configure.",
        )
    else:
        raise ApplicationDecisionError("Unsupported application decision.")

    application.reviewed_by = reviewer
    application.reviewed_at = timezone.now()
    application.save(
        update_fields=("status", "rejection_reason", "reviewed_by", "reviewed_at", "updated")
    )
    return application
