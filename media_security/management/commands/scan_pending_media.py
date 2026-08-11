from django.core.management.base import BaseCommand

from artists.models import ArtistApplication, PortfolioItemMedia
from dispute.models import DisputeEvidence
from media_security.models import MediaScanStatus
from media_security.services import scan_stored_instance
from media_security.validators import inspect_image, inspect_pdf, inspect_video


APPLICATION_IMAGES = {
    "award_image1", "award_image2", "award_image3", "front_id", "back_id",
}


def application_inspector(instance, field_name):
    return inspect_image if field_name in APPLICATION_IMAGES else inspect_video


def portfolio_inspector(instance, field_name):
    return inspect_image if instance.media_type == "image" else inspect_video


def evidence_inspector(instance, field_name):
    return inspect_image if instance.media_type == "image" else inspect_pdf


class Command(BaseCommand):
    help = "Scan quarantined application, portfolio, and dispute media."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=100)
        parser.add_argument("--retry-errors", action="store_true")

    def handle(self, *args, **options):
        limit = max(1, options["limit"])
        states = [MediaScanStatus.PENDING]
        if options["retry_errors"]:
            states.append(MediaScanStatus.ERROR)
        specifications = (
            (
                ArtistApplication,
                (
                    "sample_video1", "sample_video2", "sample_video3",
                    "award_image1", "award_image2", "award_image3", "front_id", "back_id",
                ),
                "media_scan_status",
                "media_scanned_at",
                application_inspector,
            ),
            (PortfolioItemMedia, ("file",), "scan_status", "scanned_at", portfolio_inspector),
            (DisputeEvidence, ("file",), "scan_status", "scanned_at", evidence_inspector),
        )
        processed = 0
        for model, file_fields, status_field, scanned_at_field, inspector_resolver in specifications:
            queryset = model.objects.filter(**{f"{status_field}__in": states}).order_by("pk")
            for instance in queryset[: max(0, limit - processed)]:
                verdict = scan_stored_instance(
                    instance,
                    file_fields=file_fields,
                    status_field=status_field,
                    scanned_at_field=scanned_at_field,
                    inspector_resolver=inspector_resolver,
                )
                processed += 1
                self.stdout.write(f"{model._meta.label} {instance.pk}: {verdict}")
            if processed >= limit:
                break
        self.stdout.write(self.style.SUCCESS(f"Processed {processed} media record(s)."))
