from rest_framework import serializers
from drf_spectacular.utils import extend_schema_field

from .models import Booking


class BookingCreateSerializer(serializers.Serializer):
    artist_id = serializers.UUIDField()
    rate_id = serializers.UUIDField()
    event_name = serializers.CharField(max_length=100)
    event_date = serializers.DateField()
    start_time = serializers.TimeField()
    end_time = serializers.TimeField()
    venue = serializers.CharField(max_length=255)
    province = serializers.CharField(max_length=255, required=False, allow_blank=True)
    municipality = serializers.CharField(max_length=255, required=False, allow_blank=True)
    barangay = serializers.CharField(max_length=255, required=False, allow_blank=True)
    street = serializers.CharField(max_length=255, required=False, allow_blank=True)
    landmark = serializers.CharField(max_length=255, required=False, allow_blank=True)

    def validate_event_name(self, value):
        cleaned = " ".join(value.split())
        if not cleaned:
            raise serializers.ValidationError("Event name cannot be blank.")
        return cleaned

    def validate(self, attrs):
        if attrs["start_time"] >= attrs["end_time"]:
            raise serializers.ValidationError(
                {"end_time": "End time must be after start time."}
            )
        return attrs


class BookingPartySerializer(serializers.Serializer):
    public_id = serializers.UUIDField()
    display_name = serializers.CharField()


class BookingDetailSerializer(serializers.ModelSerializer):
    artist = serializers.SerializerMethodField()
    client = serializers.SerializerMethodField()
    rate = serializers.SerializerMethodField()
    downpayment_amount = serializers.SerializerMethodField()
    capabilities = serializers.SerializerMethodField()

    class Meta:
        model = Booking
        fields = (
            "public_id",
            "booking_reference",
            "status",
            "artist",
            "client",
            "rate",
            "amount",
            "currency",
            "downpayment_amount",
            "event_name",
            "event_date",
            "start_time",
            "end_time",
            "venue",
            "province",
            "municipality",
            "barangay",
            "street",
            "landmark",
            "decline_reason",
            "cancel_reason",
            "cancelled_by",
            "created_at",
            "updated_at",
            "accepted_at",
            "rejected_at",
            "cancelled_at",
            "completed_at",
            "expires_at",
            "capabilities",
        )
        read_only_fields = fields

    @extend_schema_field(BookingPartySerializer)
    def get_artist(self, obj):
        return {
            "public_id": obj.artist.public_id,
            "display_name": obj.artist.stage_name or obj.artist.user.full_name,
        }

    @extend_schema_field(BookingPartySerializer(allow_null=True))
    def get_client(self, obj):
        if obj.client is None:
            return None
        return {
            "public_id": obj.client.public_id,
            "display_name": obj.client.full_name,
        }

    @extend_schema_field(serializers.DictField)
    def get_rate(self, obj):
        return {
            "name": obj.rate_name_snapshot,
            "description": obj.rate_description_snapshot,
            "amount": obj.amount,
            "currency": obj.currency,
        }

    @extend_schema_field(serializers.DecimalField(max_digits=10, decimal_places=2))
    def get_downpayment_amount(self, obj):
        return obj.calculate_downpayment()

    @extend_schema_field(serializers.DictField)
    def get_capabilities(self, obj):
        request = self.context.get("request")
        user = getattr(request, "user", None)
        is_artist = bool(user and obj.artist.user_id == user.pk)
        is_client = bool(user and obj.client_id == user.pk)
        return {
            "can_decide": is_artist and obj.status == Booking.Status.PENDING,
            "can_cancel": (is_artist or is_client)
            and obj.status
            in (
                Booking.Status.PENDING,
                Booking.Status.AWAITING_DOWNPAYMENT,
                Booking.Status.APPROVED,
            ),
        }


class BookingDecisionSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=("accept", "reject"))
    reason = serializers.CharField(required=False, allow_blank=True, max_length=1000)

    def validate(self, attrs):
        if attrs["decision"] == "reject" and not attrs.get("reason", "").strip():
            raise serializers.ValidationError({"reason": "A rejection reason is required."})
        return attrs


class BookingCancellationSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=1000, allow_blank=False)

    def validate_reason(self, value):
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError("A cancellation reason is required.")
        return cleaned
