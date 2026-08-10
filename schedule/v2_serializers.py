from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from rest_framework import serializers

from .models import Availability, SchedulePolicy, UnavailableDate


class SchedulePolicySerializer(serializers.ModelSerializer):
    class Meta:
        model = SchedulePolicy
        fields = (
            "public_id",
            "timezone",
            "minimum_notice_hours",
            "maximum_advance_days",
            "buffer_minutes",
            "updated_at",
        )
        read_only_fields = ("public_id", "updated_at")

    def validate_timezone(self, value):
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise serializers.ValidationError("Use a valid IANA timezone.") from exc
        return value


class WeeklyAvailabilitySerializer(serializers.ModelSerializer):
    day_name = serializers.CharField(source="get_day_of_week_display", read_only=True)

    class Meta:
        model = Availability
        fields = (
            "public_id",
            "day_of_week",
            "day_name",
            "start_time",
            "end_time",
            "is_enabled",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("public_id", "day_name", "created_at", "updated_at")

    def validate(self, attrs):
        instance = self.instance
        start = attrs.get("start_time", getattr(instance, "start_time", None))
        end = attrs.get("end_time", getattr(instance, "end_time", None))
        if start is not None and end is not None and start >= end:
            raise serializers.ValidationError(
                {"end_time": "End time must be after start time."}
            )
        return attrs


class UnavailableDateSerializerV2(serializers.ModelSerializer):
    class Meta:
        model = UnavailableDate
        fields = ("public_id", "date", "reason", "created_at")
        read_only_fields = ("public_id", "created_at")


class ResolvedWindowSerializer(serializers.Serializer):
    start_time = serializers.TimeField()
    end_time = serializers.TimeField()


class ResolvedDaySerializer(serializers.Serializer):
    date = serializers.DateField()
    windows = ResolvedWindowSerializer(many=True)


class PublicCalendarSerializer(serializers.Serializer):
    artist_id = serializers.UUIDField()
    timezone = serializers.CharField()
    minimum_notice_hours = serializers.IntegerField()
    maximum_advance_days = serializers.IntegerField()
    buffer_minutes = serializers.IntegerField()
    days = ResolvedDaySerializer(many=True)
