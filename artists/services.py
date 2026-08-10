from django.db import transaction
from django.utils import timezone

from notification.models import Notification
from users.models import UserAccount

from .models import (
    Artist,
    ArtistApplication,
    PortfolioItem,
    PortfolioItemMedia,
)


class ApplicationDecisionError(Exception):
    pass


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
                "award_image1": application.award_image1,
                "award_image2": application.award_image2,
                "award_image3": application.award_image3,
            },
        )
        if created:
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
                PortfolioItemMedia.objects.bulk_create(
                    [
                        PortfolioItemMedia(
                            portfolio_item=item,
                            media_type="video",
                            file=sample_file,
                        )
                        for sample_file in sample_files
                        if sample_file
                    ]
                )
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
