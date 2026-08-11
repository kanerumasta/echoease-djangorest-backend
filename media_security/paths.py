import os
import uuid


SAFE_EXTENSIONS = {
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
    ".pdf",
    ".mp4",
    ".webm",
}


def _extension(filename):
    extension = os.path.splitext(filename or "")[1].lower()
    return ".jpg" if extension == ".jpeg" else extension if extension in SAFE_EXTENSIONS else ".bin"


def _opaque_path(prefix, filename):
    return f"{prefix}/{uuid.uuid4().hex}{_extension(filename)}"


def profile_image_upload_to(instance, filename):
    return _opaque_path("profiles", filename)


def business_image_upload_to(instance, filename):
    return _opaque_path("business-images", filename)


def identity_document_upload_to(instance, filename):
    owner = getattr(instance, "public_id", None) or uuid.uuid4()
    return _opaque_path(f"identity/{owner}", filename)


def application_media_upload_to(instance, filename):
    return _opaque_path(f"artist-applications/{instance.public_id}", filename)


def artist_award_upload_to(instance, filename):
    return _opaque_path(f"artist-awards/{instance.public_id}", filename)


def portfolio_media_upload_to(instance, filename):
    item_id = getattr(instance.portfolio_item, "public_id", uuid.uuid4())
    return _opaque_path(f"portfolio/{item_id}", filename)


def dispute_evidence_upload_to(instance, filename):
    return _opaque_path(f"disputes/{instance.dispute.public_id}", filename)
