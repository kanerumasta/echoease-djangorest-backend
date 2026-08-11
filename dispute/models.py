import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

from artists.models import Artist, PortfolioItem
from booking.models import Booking
from media_security.models import MediaScanStatus
from media_security.paths import dispute_evidence_upload_to
from media_security.storage import private_storage
from media_security.validators import validate_evidence


class Dispute(models.Model):
    class Party(models.TextChoices):
        ARTIST = "artist", "Artist"
        CLIENT = "client", "Client"

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        UNDER_REVIEW = "under_review", "Under review"
        ESCALATED = "escalated", "Escalated"
        RESOLVED = "resolved", "Resolved"
        CANCELLED = "cancelled", "Cancelled"

    class Reason(models.TextChoices):
        PERFORMANCE_QUALITY = "performance_quality", "Performance quality"
        CANCELLATION = "cancellation", "Cancellation"
        NO_SHOW = "no_show", "No show"
        MISCOMMUNICATION = "miscommunication", "Miscommunication"
        DELAYED_PAYMENT = "delayed_payment", "Delayed payment"
        ACCOMMODATION = "accommodation", "Accommodation"
        SAFETY = "safety", "Safety"
        OTHER = "other", "Other"

    class Resolution(models.TextChoices):
        NO_ACTION = "no_action", "No action"
        WARNING = "warning", "Warning"
        REPUTATION_PENALTY = "reputation_penalty", "Reputation penalty"
        SUSPENSION = "suspension", "Suspension"
        PARTIAL_REFUND = "partial_refund", "Partial refund"
        FULL_REFUND = "full_refund", "Full refund"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    is_canonical = models.BooleanField(default=True, editable=False)
    dispute_type = models.CharField(max_length=20, choices=Party.choices)
    booking = models.ForeignKey(
        Booking,
        on_delete=models.PROTECT,
        related_name="disputes",
    )
    opened_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="opened_disputes",
    )
    subject_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="disputes_against",
    )
    artist = models.ForeignKey(Artist, on_delete=models.PROTECT, null=True, blank=True)
    client = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="legacy_client_disputes",
    )
    reason = models.CharField(
        max_length=50,
        choices=Reason.choices,
        default=Reason.OTHER,
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.OPEN,
    )
    description = models.TextField()
    resolution_code = models.CharField(
        max_length=30,
        choices=Resolution.choices,
        blank=True,
        default="",
    )
    resolution = models.TextField(null=True, blank=True)
    notes = models.TextField(null=True, blank=True)
    moderator = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="moderated_disputes",
    )
    refund = models.ForeignKey(
        "payment.Refund",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="dispute_resolutions",
    )
    is_resolved = models.BooleanField(default=False)
    date_resolved = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def clean(self):
        super().clean()
        if not self.description or not self.description.strip():
            raise ValidationError({"description": "Description is required."})
        if self.opened_by_id == self.subject_user_id:
            raise ValidationError("A user cannot open a dispute against themselves.")
        if self.pk:
            original = Dispute.objects.filter(pk=self.pk).values(
                "booking_id", "opened_by_id", "subject_user_id", "dispute_type"
            ).first()
            if original and any(
                (
                    original["booking_id"] != self.booking_id,
                    original["opened_by_id"] != self.opened_by_id,
                    original["subject_user_id"] != self.subject_user_id,
                    original["dispute_type"] != self.dispute_type,
                )
            ):
                raise ValidationError("Dispute identity is immutable.")

    def save(self, *args, **kwargs):
        self.clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"Dispute {self.public_id} for {self.booking.booking_reference}"

    class Meta:
        ordering = ("-created_at", "-pk")
        constraints = [
            models.UniqueConstraint(
                fields=("booking", "opened_by"),
                condition=Q(is_canonical=True),
                name="dispute_unique_opener_per_booking",
            ),
            models.CheckConstraint(
                condition=Q(
                    status__in=(
                        "open",
                        "under_review",
                        "escalated",
                        "resolved",
                        "cancelled",
                    )
                ),
                name="dispute_valid_status",
            ),
            models.CheckConstraint(
                condition=~Q(opened_by=models.F("subject_user")),
                name="dispute_distinct_parties",
            ),
        ]


class DisputeEvidence(models.Model):
    class MediaType(models.TextChoices):
        IMAGE = "image", "Image"
        DOCUMENT = "document", "Document"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    media_type = models.CharField(max_length=20, choices=MediaType.choices)
    description = models.TextField(null=True, blank=True)
    dispute = models.ForeignKey(
        Dispute,
        on_delete=models.CASCADE,
        related_name="evidences",
    )
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="dispute_evidence",
    )
    file = models.FileField(upload_to=dispute_evidence_upload_to, storage=private_storage, validators=[validate_evidence], max_length=500)
    scan_status = models.CharField(max_length=12, choices=MediaScanStatus.choices, default=MediaScanStatus.PENDING, db_index=True)
    scanned_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at", "pk")


class ContentReport(models.Model):
    class Reason(models.TextChoices):
        SPAM = "spam", "Spam"
        HARASSMENT = "harassment", "Harassment"
        SEXUAL_CONTENT = "sexual_content", "Sexual content"
        VIOLENCE = "violence", "Violence"
        COPYRIGHT = "copyright", "Copyright"
        OTHER = "other", "Other"

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        ACTIONED = "actioned", "Actioned"
        DISMISSED = "dismissed", "Dismissed"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    portfolio_item = models.ForeignKey(
        PortfolioItem,
        on_delete=models.PROTECT,
        related_name="content_reports",
    )
    reporter = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="content_reports",
    )
    reason = models.CharField(max_length=30, choices=Reason.choices)
    description = models.TextField(blank=True, default="")
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.OPEN,
    )
    moderator = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="moderated_content_reports",
    )
    decision_note = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at", "-pk")
        constraints = [
            models.UniqueConstraint(
                fields=("portfolio_item", "reporter"),
                name="content_report_unique_reporter_item",
            ),
            models.CheckConstraint(
                condition=Q(status__in=("open", "actioned", "dismissed")),
                name="content_report_valid_status",
            ),
        ]


class ReputationEvent(models.Model):
    class Source(models.TextChoices):
        BOOKING_COMPLETION = "booking_completion", "Booking completion"
        DISPUTE_RESOLUTION = "dispute_resolution", "Dispute resolution"
        MODERATION = "moderation", "Moderation"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="reputation_events",
    )
    source = models.CharField(max_length=30, choices=Source.choices)
    delta = models.SmallIntegerField()
    resulting_score = models.PositiveSmallIntegerField()
    reason = models.CharField(max_length=500)
    dispute = models.OneToOneField(
        Dispute,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="reputation_event",
    )
    booking = models.ForeignKey(
        Booking,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="reputation_events",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_reputation_events",
    )
    idempotency_key = models.CharField(max_length=100, unique=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        if self.pk and ReputationEvent.objects.filter(pk=self.pk).exists():
            raise ValidationError("Reputation events are immutable.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Reputation events cannot be deleted.")

    class Meta:
        ordering = ("-created_at", "-pk")
        constraints = [
            models.CheckConstraint(
                condition=Q(resulting_score__gte=0) & Q(resulting_score__lte=100),
                name="reputation_result_between_0_100",
            ),
        ]


class AccountModerationAction(models.Model):
    class Action(models.TextChoices):
        WARNING = "warning", "Warning"
        SUSPEND = "suspend", "Suspend"
        UNSUSPEND = "unsuspend", "Unsuspend"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    target_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="moderation_actions_received",
    )
    moderator = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="moderation_actions_created",
    )
    action = models.CharField(max_length=20, choices=Action.choices)
    reason = models.CharField(max_length=1000)
    idempotency_key = models.CharField(max_length=100, unique=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        if self.pk and AccountModerationAction.objects.filter(pk=self.pk).exists():
            raise ValidationError("Moderation actions are immutable.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Moderation actions cannot be deleted.")

    class Meta:
        ordering = ("-created_at", "-pk")


# Deprecated historical tables retained for migration compatibility. New code
# uses Dispute exclusively.
class ArtistDispute(models.Model):
    DISPUTE_STATUS = (
        ("open", "Open"),
        ("closed", "Closed"),
        ("under_review", "Under Review"),
        ("resolved", "Resolved"),
        ("escalated", "Escalated"),
    )
    DISPUTE_REASON = (
        ("performance_quality", "Performance Quality"),
        ("cancellation", "Cancellation"),
        ("no_show", "No Show"),
        ("miscommunication", "Miscommunication"),
        ("other", "Other"),
    )
    booking = models.ForeignKey(Booking, on_delete=models.CASCADE, related_name="artist_disputes")
    artist = models.ForeignKey(Artist, on_delete=models.CASCADE)
    status = models.CharField(choices=DISPUTE_STATUS, default="under_review")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    reason = models.CharField(max_length=50, choices=DISPUTE_REASON)
    description = models.TextField()
    is_resolved = models.BooleanField(default=False)
    date_resolved = models.DateField(null=True, blank=True)
    resolution_notes = models.TextField(null=True, blank=True)


class ClientDispute(models.Model):
    DISPUTE_STATUS = (
        ("open", "Open"),
        ("closed", "Closed"),
        ("under_review", "Under Review"),
        ("resolved", "Resolved"),
        ("escalated", "Escalated"),
    )
    DISPUTE_REASON = (
        ("performance_quality", "Performance Quality"),
        ("cancellation", "Cancellation"),
        ("no_show", "No Show"),
        ("miscommunication", "Miscommunication"),
        ("other", "Other"),
    )
    booking = models.ForeignKey(Booking, on_delete=models.CASCADE, related_name="client_disputes")
    client = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    status = models.CharField(max_length=50, choices=DISPUTE_STATUS, default="under_review")
    date_created = models.DateTimeField(auto_now_add=True)
    reason = models.CharField(max_length=50, choices=DISPUTE_REASON)
    description = models.TextField()
    is_resolved = models.BooleanField(default=False)
    date_resolved = models.DateField(null=True, blank=True)
    resolution_notes = models.TextField(null=True, blank=True)
