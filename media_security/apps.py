from django.apps import AppConfig


class MediaSecurityConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "media_security"

    def ready(self):
        from . import signals  # noqa: F401
