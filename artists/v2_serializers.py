from decimal import Decimal

from rest_framework import serializers
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field

from .models import (
    Artist,
    ArtistApplication,
    ArtistPayoutAccount,
    Genre,
    PortfolioItem,
    PortfolioItemMedia,
    Rate,
)


class GenreV2Serializer(serializers.ModelSerializer):
    class Meta:
        model = Genre
        fields = ("id", "name")
        read_only_fields = fields


class ArtistApplicationSubmissionSerializer(serializers.ModelSerializer):
    genres = serializers.PrimaryKeyRelatedField(
        queryset=Genre.objects.all(),
        many=True,
        allow_empty=False,
    )

    class Meta:
        model = ArtistApplication
        fields = (
            "stage_name",
            "bio",
            "genres",
            "sample_video1",
            "sample_video2",
            "sample_video3",
            "fb_link",
            "instagram",
            "twitter",
            "spotify",
            "youtube",
            "idol",
            "years_experience",
            "award_image1",
            "award_image2",
            "award_image3",
            "id_type",
            "front_id",
            "back_id",
        )
        extra_kwargs = {
            "stage_name": {"required": True, "allow_blank": False},
            "bio": {"required": True, "allow_blank": False},
        }

    def validate_stage_name(self, value):
        return " ".join(value.split())

    def validate_bio(self, value):
        return value.strip()

    def validate_years_experience(self, value):
        if value is not None and not 0 <= value <= 80:
            raise serializers.ValidationError("Enter a value between 0 and 80.")
        return value


class ArtistApplicationOwnerSerializer(serializers.ModelSerializer):
    genres = GenreV2Serializer(many=True, read_only=True)

    class Meta:
        model = ArtistApplication
        fields = (
            "public_id",
            "status",
            "stage_name",
            "bio",
            "genres",
            "sample_video1",
            "sample_video2",
            "sample_video3",
            "fb_link",
            "instagram",
            "twitter",
            "spotify",
            "youtube",
            "idol",
            "years_experience",
            "award_image1",
            "award_image2",
            "award_image3",
            "id_type",
            "front_id",
            "back_id",
            "rejection_reason",
            "created",
            "updated",
            "reviewed_at",
        )
        read_only_fields = fields


class ApplicationApplicantSerializer(serializers.Serializer):
    public_id = serializers.UUIDField()
    email = serializers.EmailField()
    name = serializers.CharField()


class ArtistApplicationModerationSerializer(ArtistApplicationOwnerSerializer):
    applicant = serializers.SerializerMethodField()

    class Meta(ArtistApplicationOwnerSerializer.Meta):
        fields = ArtistApplicationOwnerSerializer.Meta.fields + ("applicant",)

    @extend_schema_field(ApplicationApplicantSerializer)
    def get_applicant(self, obj):
        if obj.user is None:
            return None
        return {
            "public_id": obj.user.public_id,
            "email": obj.user.email,
            "name": obj.user.full_name,
        }


class ApplicationDecisionSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=("approve", "reject"))
    reason = serializers.CharField(required=False, allow_blank=True, max_length=500)

    def validate(self, attrs):
        if attrs["decision"] == "reject" and not attrs.get("reason", "").strip():
            raise serializers.ValidationError({"reason": "A rejection reason is required."})
        return attrs


class RatePublicSerializer(serializers.ModelSerializer):
    class Meta:
        model = Rate
        fields = ("public_id", "name", "description", "amount")
        read_only_fields = fields


class RateWriteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Rate
        fields = ("name", "description", "amount")

    def validate_amount(self, value):
        if value <= Decimal("0"):
            raise serializers.ValidationError("Amount must be greater than zero.")
        return value


class PortfolioMediaPublicSerializer(serializers.ModelSerializer):
    class Meta:
        model = PortfolioItemMedia
        fields = ("public_id", "media_type", "file", "created_at")
        read_only_fields = fields


class PortfolioItemPublicSerializer(serializers.ModelSerializer):
    medias = PortfolioMediaPublicSerializer(many=True, read_only=True)

    class Meta:
        model = PortfolioItem
        fields = (
            "public_id",
            "title",
            "description",
            "group",
            "medias",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields


class PortfolioItemWriteSerializer(serializers.ModelSerializer):
    class Meta:
        model = PortfolioItem
        fields = ("title", "description", "group")

    def validate_title(self, value):
        cleaned = " ".join(value.split())
        if not cleaned:
            raise serializers.ValidationError("Title cannot be blank.")
        return cleaned


class PortfolioMediaUploadSerializer(serializers.ModelSerializer):
    item_id = serializers.UUIDField(write_only=True)

    class Meta:
        model = PortfolioItemMedia
        fields = ("item_id", "media_type", "file")

    def validate(self, attrs):
        uploaded = attrs["file"]
        media_type = attrs["media_type"]
        content_type = getattr(uploaded, "content_type", "")
        header = uploaded.read(16)
        uploaded.seek(0)
        if media_type == "image":
            if content_type not in {"image/jpeg", "image/png", "image/webp"}:
                raise serializers.ValidationError({"file": "Use a JPEG, PNG, or WebP image."})
            signatures = {
                "image/jpeg": header.startswith(b"\xff\xd8\xff"),
                "image/png": header.startswith(b"\x89PNG\r\n\x1a\n"),
                "image/webp": header.startswith(b"RIFF") and header[8:12] == b"WEBP",
            }
            if not signatures[content_type]:
                raise serializers.ValidationError(
                    {"file": "The uploaded file does not match its declared image type."}
                )
            if uploaded.size > 10 * 1024 * 1024:
                raise serializers.ValidationError({"file": "Images must be 10 MB or smaller."})
        elif media_type == "video":
            if content_type not in {"video/mp4", "video/webm"}:
                raise serializers.ValidationError({"file": "Use an MP4 or WebM video."})
            is_valid_video = (
                content_type == "video/mp4" and header[4:8] == b"ftyp"
            ) or (
                content_type == "video/webm" and header.startswith(b"\x1aE\xdf\xa3")
            )
            if not is_valid_video:
                raise serializers.ValidationError(
                    {"file": "The uploaded file does not match its declared video type."}
                )
            if uploaded.size > 100 * 1024 * 1024:
                raise serializers.ValidationError({"file": "Videos must be 100 MB or smaller."})
        return attrs


class ArtistOwnerPublicSerializer(serializers.Serializer):
    public_id = serializers.UUIDField()
    display_name = serializers.CharField(source="full_name")
    reputation_score = serializers.IntegerField()


class ArtistPublicSerializer(serializers.ModelSerializer):
    user = ArtistOwnerPublicSerializer(read_only=True)
    genres = GenreV2Serializer(many=True, read_only=True)
    rates = RatePublicSerializer(source="artist_rates", many=True, read_only=True)

    class Meta:
        model = Artist
        fields = (
            "public_id",
            "slug",
            "stage_name",
            "bio",
            "genres",
            "fb_link",
            "instagram",
            "twitter",
            "spotify",
            "youtube",
            "idol",
            "years_experience",
            "award_image1",
            "award_image2",
            "award_image3",
            "user",
            "rates",
            "created_at",
        )
        read_only_fields = fields


class ArtistUpdateSerializer(serializers.ModelSerializer):
    genres = serializers.PrimaryKeyRelatedField(
        queryset=Genre.objects.all(), many=True, required=False
    )

    class Meta:
        model = Artist
        fields = (
            "stage_name",
            "bio",
            "genres",
            "fb_link",
            "instagram",
            "twitter",
            "spotify",
            "youtube",
            "idol",
            "years_experience",
            "award_image1",
            "award_image2",
            "award_image3",
        )


class PayoutAccountSerializer(serializers.ModelSerializer):
    configured = serializers.SerializerMethodField()

    class Meta:
        model = ArtistPayoutAccount
        fields = (
            "configured",
            "channel_code",
            "account_holder_name",
            "account_number_last_four",
            "updated_at",
        )
        read_only_fields = fields

    @extend_schema_field(OpenApiTypes.BOOL)
    def get_configured(self, obj):
        return bool(obj.encrypted_account_number)


class PayoutAccountUpdateSerializer(serializers.Serializer):
    current_password = serializers.CharField(write_only=True, trim_whitespace=False)
    channel_code = serializers.CharField(max_length=20)
    account_holder_name = serializers.CharField(max_length=255)
    account_number = serializers.RegexField(r"^[0-9]{6,34}$", write_only=True)

    def validate_current_password(self, value):
        if not self.context["request"].user.check_password(value):
            raise serializers.ValidationError("The current password is incorrect.")
        return value
