from rest_framework import serializers
from drf_spectacular.utils import extend_schema_field

from .models import Conversation, ConversationBlock, Message


class ConversationCreateSerializer(serializers.Serializer):
    participant_id = serializers.UUIDField()


class ChatPartySerializer(serializers.Serializer):
    public_id = serializers.UUIDField()
    display_name = serializers.CharField()


class MarkReadResponseSerializer(serializers.Serializer):
    marked_read = serializers.IntegerField()


class WebSocketTicketResponseSerializer(serializers.Serializer):
    ticket = serializers.CharField()
    expires_in = serializers.IntegerField()


class MessageCreateSerializer(serializers.Serializer):
    content = serializers.CharField(max_length=4000, trim_whitespace=True)
    idempotency_key = serializers.CharField(max_length=64, trim_whitespace=True)

    def validate_idempotency_key(self, value):
        if not value or any(character.isspace() for character in value):
            raise serializers.ValidationError(
                "Use a non-empty idempotency key without whitespace."
            )
        return value


class MessageSerializerV2(serializers.ModelSerializer):
    author = serializers.SerializerMethodField()

    class Meta:
        model = Message
        fields = (
            "public_id",
            "kind",
            "author",
            "content",
            "created_at",
            "read_at",
        )
        read_only_fields = fields

    @extend_schema_field(ChatPartySerializer)
    def get_author(self, obj):
        return {
            "public_id": obj.author.public_id,
            "display_name": obj.author.full_name,
        }


class ConversationSerializerV2(serializers.ModelSerializer):
    participants = serializers.SerializerMethodField()
    latest_message = serializers.SerializerMethodField()
    unread_count = serializers.SerializerMethodField()
    blocked = serializers.SerializerMethodField()

    class Meta:
        model = Conversation
        fields = (
            "code",
            "kind",
            "participants",
            "latest_message",
            "unread_count",
            "blocked",
            "created_at",
            "last_message_at",
        )
        read_only_fields = fields

    @extend_schema_field(ChatPartySerializer(many=True))
    def get_participants(self, obj):
        return [
            {"public_id": user.public_id, "display_name": user.full_name}
            for user in obj.participants.all()
        ]

    @extend_schema_field(MessageSerializerV2(allow_null=True))
    def get_latest_message(self, obj):
        message = obj.messages.filter(mark_deleted=False).select_related("author").last()
        if message is None:
            return None
        return MessageSerializerV2(message).data

    @extend_schema_field(serializers.IntegerField)
    def get_unread_count(self, obj):
        user = self.context["request"].user
        return obj.messages.filter(is_read=False, mark_deleted=False).exclude(author=user).count()

    @extend_schema_field(serializers.BooleanField)
    def get_blocked(self, obj):
        return ConversationBlock.objects.filter(conversation=obj).exists()
