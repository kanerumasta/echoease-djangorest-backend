from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.db import transaction
from rest_framework import serializers
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field

from .models import AuthenticationSession
from .services import account_status


User = get_user_model()


class ClientTypeSerializer(serializers.Serializer):
    client_type = serializers.ChoiceField(
        choices=("web", "mobile"),
        default="web",
        required=False,
    )


class RegistrationSerializer(ClientTypeSerializer):
    email = serializers.EmailField()
    first_name = serializers.CharField(max_length=255)
    last_name = serializers.CharField(max_length=255)
    password = serializers.CharField(write_only=True, trim_whitespace=False)
    password_retype = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate_email(self, value):
        return value.strip().lower()

    def validate(self, attrs):
        if attrs["password"] != attrs.pop("password_retype"):
            raise serializers.ValidationError({"password_retype": "Passwords do not match."})
        candidate = User(
            email=attrs["email"],
            first_name=attrs["first_name"],
            last_name=attrs["last_name"],
        )
        validate_password(attrs["password"], user=candidate)
        if User.objects.filter(email__iexact=attrs["email"]).exists():
            raise serializers.ValidationError({"email": "Unable to create this account."})
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        validated_data.pop("client_type", None)
        password = validated_data.pop("password")
        return User.objects.create_user(
            password=password,
            is_active=False,
            is_verified=False,
            **validated_data,
        )


class LoginSerializer(ClientTypeSerializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate_email(self, value):
        return value.strip().lower()


class RefreshSerializer(ClientTypeSerializer):
    refresh_token = serializers.CharField(
        required=False,
        allow_blank=False,
        trim_whitespace=False,
        write_only=True,
    )


class LogoutSerializer(RefreshSerializer):
    pass


class TokenActionSerializer(ClientTypeSerializer):
    uid = serializers.CharField()
    token = serializers.CharField(trim_whitespace=False)


class EmailActionSerializer(ClientTypeSerializer):
    email = serializers.EmailField()

    def validate_email(self, value):
        return value.strip().lower()


class PasswordResetConfirmSerializer(TokenActionSerializer):
    new_password = serializers.CharField(write_only=True, trim_whitespace=False)
    new_password_retype = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate(self, attrs):
        if attrs["new_password"] != attrs.pop("new_password_retype"):
            raise serializers.ValidationError(
                {"new_password_retype": "Passwords do not match."}
            )
        return attrs


class PasswordChangeSerializer(serializers.Serializer):
    current_password = serializers.CharField(write_only=True, trim_whitespace=False)
    new_password = serializers.CharField(write_only=True, trim_whitespace=False)
    new_password_retype = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate(self, attrs):
        user = self.context["request"].user
        if not user.check_password(attrs["current_password"]):
            raise serializers.ValidationError(
                {"current_password": "The current password is incorrect."}
            )
        if attrs["new_password"] != attrs.pop("new_password_retype"):
            raise serializers.ValidationError(
                {"new_password_retype": "Passwords do not match."}
            )
        validate_password(attrs["new_password"], user=user)
        return attrs


class AccountSerializer(serializers.ModelSerializer):
    account_status = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = (
            "id",
            "email",
            "first_name",
            "last_name",
            "role",
            "is_verified",
            "account_status",
        )
        read_only_fields = fields

    @extend_schema_field(OpenApiTypes.STR)
    def get_account_status(self, obj):
        return account_status(obj)


class AuthenticationSessionSerializer(serializers.ModelSerializer):
    current = serializers.SerializerMethodField()

    class Meta:
        model = AuthenticationSession
        fields = (
            "id",
            "user_agent",
            "ip_address",
            "created_at",
            "last_used_at",
            "expires_at",
            "current",
        )
        read_only_fields = fields

    @extend_schema_field(OpenApiTypes.BOOL)
    def get_current(self, obj):
        return str(obj.id) == str(self.context.get("current_session_id"))


class DetailSerializer(serializers.Serializer):
    detail = serializers.CharField()


class CSRFResponseSerializer(serializers.Serializer):
    csrf_token = serializers.CharField()


class CredentialResponseSerializer(serializers.Serializer):
    account = AccountSerializer()
    session_id = serializers.UUIDField()
    access_expires_in = serializers.IntegerField()
    access_token = serializers.CharField(required=False)
    refresh_token = serializers.CharField(required=False)
    token_type = serializers.CharField(required=False)
