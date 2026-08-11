from rest_framework import serializers

from .models import Notification


class NotificationSerializerV2(serializers.ModelSerializer):
    booking_id = serializers.UUIDField(source="booking.public_id", read_only=True)
    message_id = serializers.UUIDField(source="chat_message.public_id", read_only=True)

    class Meta:
        model = Notification
        fields = (
            "public_id",
            "notification_type",
            "title",
            "description",
            "booking_id",
            "message_id",
            "payload",
            "is_read",
            "read_at",
            "created_at",
        )
        read_only_fields = fields


class NotificationReadAllResponseSerializer(serializers.Serializer):
    marked_read = serializers.IntegerField()
