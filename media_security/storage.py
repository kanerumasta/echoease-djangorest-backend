from django.conf import settings
from django.core.files.storage import FileSystemStorage, storages
from django.core.files.storage.handler import InvalidStorageError


class PrivateFileSystemStorage(FileSystemStorage):
    """Local private storage that intentionally has no public URL."""

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("location", settings.PRIVATE_MEDIA_ROOT)
        kwargs.setdefault("base_url", None)
        super().__init__(*args, **kwargs)

    def url(self, name):
        raise ValueError("Private media is only available through an authorized endpoint.")


def private_storage():
    """Return the private alias, with a test-friendly in-memory fallback."""

    try:
        return storages["private"]
    except InvalidStorageError:
        return storages["default"]
