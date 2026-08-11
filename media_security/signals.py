import logging

from django.db import transaction
from django.db.models.signals import post_delete, pre_save


logger = logging.getLogger(__name__)


def _perform_delete(storage, name):
    try:
        storage.delete(name)
    except Exception:
        logger.exception("Deferred media blob deletion failed")


def _delete(name, storage):
    if name:
        transaction.on_commit(lambda: _perform_delete(storage, name))


def _cleanup_replaced_files(sender, instance, **kwargs):
    if not instance.pk:
        return
    old = sender.objects.filter(pk=instance.pk).first()
    if old is None:
        return
    for field_name in sender._media_security_fields:
        previous = getattr(old, field_name)
        current = getattr(instance, field_name)
        if previous and previous.name != getattr(current, "name", None):
            _delete(previous.name, previous.storage)


def _cleanup_deleted_files(sender, instance, **kwargs):
    for field_name in sender._media_security_fields:
        field_file = getattr(instance, field_name)
        if field_file:
            _delete(field_file.name, field_file.storage)


def _connect():
    from artists.models import Artist, ArtistApplication, PortfolioItemMedia
    from dispute.models import DisputeEvidence
    from users.models import Profile, UserAccount

    registrations = {
        UserAccount: (
            "business_image",
            "doc_image1",
            "doc_image2",
            "doc_image3",
            "doc_image4",
            "doc_image5",
            "business_permit",
            "government_id",
            "government_id_back",
        ),
        Profile: ("profile_image",),
        ArtistApplication: (
            "sample_video1",
            "sample_video2",
            "sample_video3",
            "award_image1",
            "award_image2",
            "award_image3",
            "front_id",
            "back_id",
        ),
        Artist: ("award_image1", "award_image2", "award_image3"),
        PortfolioItemMedia: ("file",),
        DisputeEvidence: ("file",),
    }
    for sender, field_names in registrations.items():
        sender._media_security_fields = field_names
        pre_save.connect(
            _cleanup_replaced_files,
            sender=sender,
            dispatch_uid=f"media-security-replace-{sender._meta.label_lower}",
        )
        post_delete.connect(
            _cleanup_deleted_files,
            sender=sender,
            dispatch_uid=f"media-security-delete-{sender._meta.label_lower}",
        )


_connect()
