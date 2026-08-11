from contextlib import contextmanager

from django.conf import settings
from django.core.exceptions import ValidationError
from PIL import Image, UnidentifiedImageError


IMAGE_TYPES = {
    "JPEG": ("image/jpeg", ".jpg"),
    "PNG": ("image/png", ".png"),
    "WEBP": ("image/webp", ".webp"),
}
VIDEO_TYPES = {
    "video/mp4": ".mp4",
    "video/webm": ".webm",
}
DOCUMENT_TYPES = {"application/pdf": ".pdf"}


@contextmanager
def _rewound(upload):
    position = upload.tell() if hasattr(upload, "tell") else 0
    try:
        upload.seek(0)
        yield
    finally:
        upload.seek(position)


def _declared_type(upload):
    return (getattr(upload, "content_type", "") or "").lower().split(";", 1)[0]


def _check_size(upload, maximum, label):
    size = getattr(upload, "size", None)
    if size is None:
        with _rewound(upload):
            upload.seek(0, 2)
            size = upload.tell()
    if not size:
        raise ValidationError(f"{label} cannot be empty.")
    if size > maximum:
        raise ValidationError(f"{label} must be {maximum // (1024 * 1024)} MB or smaller.")


def inspect_image(upload, *, maximum=None):
    maximum = maximum or settings.MEDIA_MAX_IMAGE_BYTES
    _check_size(upload, maximum, "Images")
    try:
        with _rewound(upload):
            image = Image.open(upload)
            image_format = image.format
            width, height = image.size
            image.verify()
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
        raise ValidationError("The file is not a valid supported image.") from exc
    if image_format not in IMAGE_TYPES:
        raise ValidationError("Use a JPEG, PNG, or WebP image.")
    if width < 1 or height < 1:
        raise ValidationError("The image dimensions are invalid.")
    if width * height > settings.MEDIA_MAX_IMAGE_PIXELS:
        raise ValidationError("The image dimensions are too large.")
    detected_type, extension = IMAGE_TYPES[image_format]
    declared = _declared_type(upload)
    if declared and declared != detected_type:
        raise ValidationError("The image content does not match its declared type.")
    return detected_type, extension


def inspect_video(upload, *, maximum=None):
    maximum = maximum or settings.MEDIA_MAX_VIDEO_BYTES
    _check_size(upload, maximum, "Videos")
    with _rewound(upload):
        header = upload.read(64)
    if len(header) >= 12 and header[4:8] == b"ftyp":
        detected_type = "video/mp4"
    elif header.startswith(b"\x1aE\xdf\xa3"):
        detected_type = "video/webm"
    else:
        raise ValidationError("The file is not a supported MP4 or WebM video.")
    declared = _declared_type(upload)
    if declared and declared != detected_type:
        raise ValidationError("The video content does not match its declared type.")
    return detected_type, VIDEO_TYPES[detected_type]


def inspect_pdf(upload, *, maximum=None):
    maximum = maximum or settings.MEDIA_MAX_DOCUMENT_BYTES
    _check_size(upload, maximum, "Documents")
    with _rewound(upload):
        header = upload.read(8)
        upload.seek(max(0, upload.size - 2048))
        trailer = upload.read(2048)
    if not header.startswith(b"%PDF-") or b"%%EOF" not in trailer:
        raise ValidationError("The file is not a valid PDF document.")
    declared = _declared_type(upload)
    if declared and declared != "application/pdf":
        raise ValidationError("The document content does not match its declared type.")
    return "application/pdf", ".pdf"


def validate_public_image(upload):
    inspect_image(upload)


def validate_identity_image(upload):
    inspect_image(upload, maximum=settings.MEDIA_MAX_IDENTITY_IMAGE_BYTES)


def validate_video(upload):
    inspect_video(upload)


def validate_portfolio_media(upload):
    declared = _declared_type(upload)
    if declared.startswith("image/"):
        inspect_image(upload)
    elif declared.startswith("video/"):
        inspect_video(upload)
    else:
        raise ValidationError("Only supported images and videos can be uploaded.")


def validate_evidence(upload):
    declared = _declared_type(upload)
    if declared.startswith("image/"):
        inspect_image(upload, maximum=settings.MEDIA_MAX_EVIDENCE_BYTES)
    elif declared == "application/pdf":
        inspect_pdf(upload, maximum=settings.MEDIA_MAX_EVIDENCE_BYTES)
    else:
        raise ValidationError("Evidence must be a JPEG, PNG, WebP, or PDF file.")
