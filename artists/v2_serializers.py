from decimal import Decimal

from django.urls import reverse
from django.utils import timezone
from rest_framework import serializers
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field

from media_security.models import MediaScanStatus
from media_security.services import validate_and_scan
from media_security.validators import inspect_image, inspect_video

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

    def validate(self, attrs):
        for field_name in (
            "award_image1", "award_image2", "award_image3", "front_id", "back_id",
        ):
            if attrs.get(field_name):
                validate_and_scan(attrs[field_name], inspect_image)
        for field_name in ("sample_video1", "sample_video2", "sample_video3"):
            if attrs.get(field_name):
                validate_and_scan(attrs[field_name], inspect_video)
        return attrs

    def create(self, validated_data):
        validated_data["media_scan_status"] = MediaScanStatus.CLEAN
        validated_data["media_scanned_at"] = timezone.now()
        return super().create(validated_data)

    def update(self, instance, validated_data):
        media_fields = {
            "sample_video1", "sample_video2", "sample_video3",
            "award_image1", "award_image2", "award_image3", "front_id", "back_id",
        }
        if media_fields.intersection(validated_data):
            has_unscanned_existing_media = (
                instance.media_scan_status != MediaScanStatus.CLEAN
                and any(
                    getattr(instance, field_name) and field_name not in validated_data
                    for field_name in media_fields
                )
            )
            if not has_unscanned_existing_media:
                validated_data["media_scan_status"] = MediaScanStatus.CLEAN
                validated_data["media_scanned_at"] = timezone.now()
        return super().update(instance, validated_data)


class ArtistApplicationOwnerSerializer(serializers.ModelSerializer):
    genres = GenreV2Serializer(many=True, read_only=True)
    sample_video1 = serializers.SerializerMethodField()
    sample_video2 = serializers.SerializerMethodField()
    sample_video3 = serializers.SerializerMethodField()
    award_image1 = serializers.SerializerMethodField()
    award_image2 = serializers.SerializerMethodField()
    award_image3 = serializers.SerializerMethodField()
    front_id = serializers.SerializerMethodField()
    back_id = serializers.SerializerMethodField()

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
            "media_scan_status",
        )
        read_only_fields = fields

    def _media_url(self, obj, field_name) -> str | None:
        if obj.media_scan_status != MediaScanStatus.CLEAN or not getattr(obj, field_name):
            return None
        return reverse("artists_v2:application-media", args=(obj.public_id, field_name))

    def get_sample_video1(self, obj) -> str | None:
        return self._media_url(obj, "sample_video1")

    def get_sample_video2(self, obj) -> str | None:
        return self._media_url(obj, "sample_video2")

    def get_sample_video3(self, obj) -> str | None:
        return self._media_url(obj, "sample_video3")

    def get_award_image1(self, obj) -> str | None:
        return self._media_url(obj, "award_image1")

    def get_award_image2(self, obj) -> str | None:
        return self._media_url(obj, "award_image2")

    def get_award_image3(self, obj) -> str | None:
        return self._media_url(obj, "award_image3")

    def get_front_id(self, obj) -> str | None:
        return self._media_url(obj, "front_id")

    def get_back_id(self, obj) -> str | None:
        return self._media_url(obj, "back_id")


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
    file = serializers.SerializerMethodField()

    class Meta:
        model = PortfolioItemMedia
        fields = ("public_id", "media_type", "file", "scan_status", "created_at")
        read_only_fields = fields

    def get_file(self, obj) -> str | None:
        if obj.scan_status != MediaScanStatus.CLEAN:
            return None
        return reverse("artists_v2:portfolio-media-download", args=(obj.public_id,))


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
        if media_type == "image":
            validate_and_scan(uploaded, inspect_image)
        elif media_type == "video":
            validate_and_scan(uploaded, inspect_video)
        return attrs

    def create(self, validated_data):
        validated_data["scan_status"] = MediaScanStatus.CLEAN
        validated_data["scanned_at"] = timezone.now()
        return super().create(validated_data)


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

    def validate(self, attrs):
        for field_name in ("award_image1", "award_image2", "award_image3"):
            if attrs.get(field_name):
                validate_and_scan(attrs[field_name], inspect_image)
        return attrs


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
