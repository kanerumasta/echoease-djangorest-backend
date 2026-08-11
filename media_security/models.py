from django.db import models


class MediaScanStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    CLEAN = "clean", "Clean"
    REJECTED = "rejected", "Rejected"
    ERROR = "error", "Error"
