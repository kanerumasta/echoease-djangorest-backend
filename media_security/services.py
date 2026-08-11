import os

from django.core.exceptions import ValidationError
from django.utils import timezone

from .models import MediaScanStatus
from .scanners import MalwareDetected, ScanUnavailable, scan_upload


def validate_and_scan(upload, inspector):
    """Validate bytes, normalize the name, and run the configured scanner."""

    _, extension = inspector(upload)
    scan_upload(upload)
    upload.name = f"upload{extension}"
    return upload


def mark_clean(instance, *, status_field="scan_status", scanned_at_field="scanned_at"):
    setattr(instance, status_field, MediaScanStatus.CLEAN)
    setattr(instance, scanned_at_field, timezone.now())
    return instance


def safe_download_name(prefix, field_file):
    extension = os.path.splitext(field_file.name)[1].lower()
    return f"{prefix}{extension}"


def scan_stored_instance(
    instance,
    *,
    file_fields,
    status_field,
    scanned_at_field,
    inspector_resolver,
):
    """Scan a quarantined record and persist a fail-closed state."""

    verdict = MediaScanStatus.CLEAN
    try:
        for field_name in file_fields:
            field_file = getattr(instance, field_name)
            if field_file:
                with field_file.open("rb") as stream:
                    inspector_resolver(instance, field_name)(stream)
                    scan_upload(stream)
    except MalwareDetected:
        verdict = MediaScanStatus.REJECTED
    except ScanUnavailable:
        verdict = MediaScanStatus.ERROR
    except ValidationError:
        verdict = MediaScanStatus.REJECTED
    setattr(instance, status_field, verdict)
    setattr(instance, scanned_at_field, timezone.now())
    instance.save(update_fields=(status_field, scanned_at_field))
    return verdict
