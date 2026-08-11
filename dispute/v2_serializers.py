from decimal import Decimal

from django.urls import reverse
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from review.models import Review

from .models import (
    AccountModerationAction,
    ContentReport,
    Dispute,
    DisputeEvidence,
    ReputationEvent,
)


class TrustUserSerializer(serializers.Serializer):
    public_id = serializers.UUIDField()
    display_name = serializers.CharField(source="full_name")


class DisputeCreateSerializer(serializers.Serializer):
    booking_id = serializers.UUIDField()
    reason = serializers.ChoiceField(choices=Dispute.Reason.choices)
    description = serializers.CharField(min_length=10, max_length=5000, trim_whitespace=True)


class EvidenceSerializer(serializers.ModelSerializer):
    uploaded_by = TrustUserSerializer(read_only=True)
    download_url = serializers.SerializerMethodField()

    class Meta:
        model = DisputeEvidence
        fields = (
            "public_id",
            "media_type",
            "description",
            "uploaded_by",
            "download_url",
            "created_at",
        )
        read_only_fields = fields

    @extend_schema_field(serializers.URLField)
    def get_download_url(self, obj):
        request = self.context.get("request")
        path = reverse("trust_v2:evidence-download", args=(obj.dispute.public_id, obj.public_id))
        return request.build_absolute_uri(path) if request else path


class DisputeSerializerV2(serializers.ModelSerializer):
    booking_id = serializers.UUIDField(source="booking.public_id", read_only=True)
    booking_reference = serializers.CharField(source="booking.booking_reference", read_only=True)
    opened_by = TrustUserSerializer(read_only=True)
    subject_user = TrustUserSerializer(read_only=True)
    moderator_id = serializers.UUIDField(source="moderator.public_id", read_only=True, allow_null=True)
    refund_id = serializers.UUIDField(source="refund.public_id", read_only=True, allow_null=True)
    evidences = EvidenceSerializer(many=True, read_only=True)

    class Meta:
        model = Dispute
        fields = (
            "public_id",
            "booking_id",
            "booking_reference",
            "dispute_type",
            "opened_by",
            "subject_user",
            "reason",
            "description",
            "status",
            "resolution_code",
            "resolution",
            "moderator_id",
            "refund_id",
            "evidences",
            "created_at",
            "updated_at",
            "date_resolved",
        )
        read_only_fields = fields


class EvidenceUploadSerializer(serializers.Serializer):
    media_type = serializers.ChoiceField(choices=DisputeEvidence.MediaType.choices)
    description = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=1000,
    )
    file = serializers.FileField()

    def validate(self, attrs):
        uploaded = attrs["file"]
        media_type = attrs["media_type"]
        content_type = getattr(uploaded, "content_type", "").lower()
        header = uploaded.read(16)
        uploaded.seek(0)
        signatures = {
            "image/jpeg": header.startswith(b"\xff\xd8\xff"),
            "image/png": header.startswith(b"\x89PNG\r\n\x1a\n"),
            "image/webp": header.startswith(b"RIFF") and header[8:12] == b"WEBP",
            "application/pdf": header.startswith(b"%PDF-"),
        }
        allowed = (
            {"image/jpeg", "image/png", "image/webp"}
            if media_type == DisputeEvidence.MediaType.IMAGE
            else {"application/pdf"}
        )
        if content_type not in allowed or not signatures.get(content_type, False):
            raise serializers.ValidationError(
                {"file": "The file does not match an allowed JPEG, PNG, WebP, or PDF type."}
            )
        if uploaded.size > 10 * 1024 * 1024:
            raise serializers.ValidationError({"file": "Evidence must be 10 MB or smaller."})
        return attrs


class DisputeResolutionSerializer(serializers.Serializer):
    resolution_code = serializers.ChoiceField(choices=Dispute.Resolution.choices)
    resolution = serializers.CharField(min_length=5, max_length=5000)
    penalty_points = serializers.IntegerField(min_value=1, max_value=25, required=False)
    payment_id = serializers.UUIDField(required=False)
    refund_amount = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal("0.01"),
        required=False,
    )

    def validate(self, attrs):
        code = attrs["resolution_code"]
        if code == Dispute.Resolution.REPUTATION_PENALTY and "penalty_points" not in attrs:
            raise serializers.ValidationError({"penalty_points": "This field is required."})
        if code in {Dispute.Resolution.PARTIAL_REFUND, Dispute.Resolution.FULL_REFUND}:
            if "payment_id" not in attrs:
                raise serializers.ValidationError({"payment_id": "This field is required."})
        if code == Dispute.Resolution.PARTIAL_REFUND and "refund_amount" not in attrs:
            raise serializers.ValidationError({"refund_amount": "This field is required."})
        return attrs


class ContentReportCreateSerializer(serializers.Serializer):
    item_id = serializers.UUIDField()
    reason = serializers.ChoiceField(choices=ContentReport.Reason.choices)
    description = serializers.CharField(required=False, allow_blank=True, max_length=2000)


class ContentReportSerializer(serializers.ModelSerializer):
    item_id = serializers.UUIDField(source="portfolio_item.public_id", read_only=True)
    reporter = TrustUserSerializer(read_only=True)
    moderator_id = serializers.UUIDField(source="moderator.public_id", read_only=True, allow_null=True)

    class Meta:
        model = ContentReport
        fields = (
            "public_id",
            "item_id",
            "reporter",
            "reason",
            "description",
            "status",
            "moderator_id",
            "decision_note",
            "created_at",
            "resolved_at",
        )
        read_only_fields = fields


class ContentDecisionSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=("remove", "dismiss"))
    note = serializers.CharField(min_length=5, max_length=2000)


class ReputationEventSerializer(serializers.ModelSerializer):
    dispute_id = serializers.UUIDField(source="dispute.public_id", read_only=True, allow_null=True)
    booking_id = serializers.UUIDField(source="booking.public_id", read_only=True, allow_null=True)

    class Meta:
        model = ReputationEvent
        fields = (
            "public_id",
            "source",
            "delta",
            "resulting_score",
            "reason",
            "dispute_id",
            "booking_id",
            "created_at",
        )
        read_only_fields = fields


class AccountModerationCommandSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=AccountModerationAction.Action.choices)
    reason = serializers.CharField(min_length=5, max_length=1000)


class AccountModerationActionSerializer(serializers.ModelSerializer):
    target_user = TrustUserSerializer(read_only=True)
    moderator = TrustUserSerializer(read_only=True)

    class Meta:
        model = AccountModerationAction
        fields = (
            "public_id",
            "target_user",
            "moderator",
            "action",
            "reason",
            "created_at",
        )
        read_only_fields = fields


class ReviewCreateSerializer(serializers.Serializer):
    booking_id = serializers.UUIDField()
    rating = serializers.IntegerField(min_value=1, max_value=5)
    feedback = serializers.CharField(required=False, allow_blank=True, max_length=2000)


class ReviewPublicSerializer(serializers.ModelSerializer):
    author = TrustUserSerializer(source="client", read_only=True)
    booking_id = serializers.UUIDField(source="booking.public_id", read_only=True)

    class Meta:
        model = Review
        fields = ("public_id", "booking_id", "rating", "feedback", "author", "created_at")
        read_only_fields = fields


class ReviewSummarySerializer(serializers.Serializer):
    average_rating = serializers.DecimalField(max_digits=3, decimal_places=2, allow_null=True)
    review_count = serializers.IntegerField()
