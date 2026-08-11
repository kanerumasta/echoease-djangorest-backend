from enum import StrEnum

from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils.module_loading import import_string


class ScanVerdict(StrEnum):
    CLEAN = "clean"
    INFECTED = "infected"
    ERROR = "error"


class MalwareDetected(ValidationError):
    pass


class ScanUnavailable(ValidationError):
    pass


def allow_validated_upload(upload):
    """Development scanner; production configuration rejects this adapter."""

    return ScanVerdict.CLEAN


def scan_upload(upload):
    scanner = import_string(settings.MEDIA_MALWARE_SCANNER)
    position = upload.tell() if hasattr(upload, "tell") else 0
    try:
        upload.seek(0)
        verdict = ScanVerdict(scanner(upload))
    except (MalwareDetected, ScanUnavailable):
        raise
    except ValidationError as exc:
        raise ScanUnavailable("The file security scan could not be completed.") from exc
    except Exception as exc:
        raise ScanUnavailable("The file security scan could not be completed.") from exc
    finally:
        upload.seek(position)
    if verdict == ScanVerdict.INFECTED:
        raise MalwareDetected("The file failed its security scan.")
    if verdict != ScanVerdict.CLEAN:
        raise ScanUnavailable("The file security scan could not be completed.")
    return verdict
