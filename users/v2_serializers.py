import re

from rest_framework import serializers
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field

from identity.services import account_status

from .models import Profile, UserAccount
from .policies import account_capabilities


ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}
MAX_PROFILE_IMAGE_BYTES = 5 * 1024 * 1024


def _clean_name(value):
    cleaned = " ".join(value.split())
    if not cleaned:
        raise serializers.ValidationError("This field cannot be blank.")
    if any(ord(character) < 32 for character in cleaned):
        raise serializers.ValidationError("Control characters are not allowed.")
    return cleaned


class CapabilitiesSerializer(serializers.Serializer):
    can_apply_as_artist = serializers.BooleanField()
    can_manage_artist_profile = serializers.BooleanField()
    can_moderate = serializers.BooleanField()
    can_access_admin = serializers.BooleanField()


class PublicLocationSerializer(serializers.Serializer):
    country = serializers.CharField(allow_null=True)
    province = serializers.CharField(allow_null=True)
    municipality = serializers.CharField(allow_null=True)


class PublicSocialLinksSerializer(serializers.Serializer):
    facebook = serializers.CharField(allow_null=True)


class PrivateAccountSerializer(serializers.ModelSerializer):
    account_status = serializers.SerializerMethodField()
    profile_complete = serializers.SerializerMethodField()
    capabilities = serializers.SerializerMethodField()

    class Meta:
        model = UserAccount
        fields = (
            "public_id",
            "email",
            "first_name",
            "last_name",
            "role",
            "category",
            "joined",
            "account_status",
            "profile_complete",
            "capabilities",
        )
        read_only_fields = fields

    @extend_schema_field(OpenApiTypes.STR)
    def get_account_status(self, obj):
        return account_status(obj)

    @extend_schema_field(OpenApiTypes.BOOL)
    def get_profile_complete(self, obj):
        profile = getattr(obj, "profile", None)
        return bool(profile and profile.is_complete)

    @extend_schema_field(CapabilitiesSerializer)
    def get_capabilities(self, obj):
        return account_capabilities(obj)


class AccountUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = UserAccount
        fields = ("first_name", "last_name", "category")
        extra_kwargs = {
            "first_name": {"required": False, "allow_blank": False},
            "last_name": {"required": False, "allow_blank": False},
        }

    def validate_first_name(self, value):
        return _clean_name(value)

    def validate_last_name(self, value):
        return _clean_name(value)


class PrivateProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = Profile
        fields = (
            "profile_image",
            "bio",
            "dob",
            "gender",
            "phone",
            "country",
            "province",
            "municipality",
            "brgy",
            "street",
            "zipcode",
            "nationality",
            "language",
            "fb_page",
            "visibility",
            "show_location",
            "show_social_links",
            "is_complete",
            "updated_at",
        )
        read_only_fields = ("is_complete", "updated_at")
        extra_kwargs = {
            "dob": {"required": False, "allow_null": True},
        }

    def validate_profile_image(self, value):
        if value.size > MAX_PROFILE_IMAGE_BYTES:
            raise serializers.ValidationError("Profile images must be 5 MB or smaller.")
        content_type = getattr(value, "content_type", None)
        if content_type and content_type not in ALLOWED_IMAGE_TYPES:
            raise serializers.ValidationError("Use a JPEG, PNG, or WebP image.")
        return value

    def validate_phone(self, value):
        if not value:
            return value
        normalized = re.sub(r"[\s().-]", "", value)
        if not re.fullmatch(r"\+?[1-9]\d{7,14}", normalized):
            raise serializers.ValidationError("Enter a valid international phone number.")
        return normalized

    def validate_bio(self, value):
        return value.strip()

    def update(self, instance, validated_data):
        instance = super().update(instance, validated_data)
        instance.refresh_completion()
        return instance


class PublicProfileSerializer(serializers.ModelSerializer):
    location = serializers.SerializerMethodField()
    social_links = serializers.SerializerMethodField()

    class Meta:
        model = Profile
        fields = (
            "profile_image",
            "bio",
            "language",
            "location",
            "social_links",
        )

    @extend_schema_field(PublicLocationSerializer)
    def get_location(self, obj):
        if not obj.show_location:
            return None
        return {
            "country": obj.country,
            "province": obj.province,
            "municipality": obj.municipality,
        }

    @extend_schema_field(PublicSocialLinksSerializer)
    def get_social_links(self, obj):
        if not obj.show_social_links:
            return None
        return {"facebook": obj.fb_page}


class PublicAccountSerializer(serializers.ModelSerializer):
    display_name = serializers.CharField(source="full_name", read_only=True)
    profile = PublicProfileSerializer(read_only=True)

    class Meta:
        model = UserAccount
        fields = (
            "public_id",
            "display_name",
            "role",
            "business_name",
            "production_page",
            "business_image",
            "reputation_score",
            "joined",
            "profile",
        )
        read_only_fields = fields
