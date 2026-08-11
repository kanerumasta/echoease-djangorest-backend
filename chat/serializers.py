from rest_framework import serializers

from .models import Conversation, Message


class PublicChatUserSerializer(serializers.Serializer):
    public_id = serializers.UUIDField()
    display_name = serializers.CharField(source="full_name")


class MessageSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="public_id", read_only=True)
    author = PublicChatUserSerializer(read_only=True)

    class Meta:
        model = Message
        fields = ("id", "author", "content", "created_at", "is_read")
        read_only_fields = fields


class ConversationSerializer(serializers.ModelSerializer):
    user = serializers.SerializerMethodField()
    partner = serializers.SerializerMethodField()
    unread_messages_count = serializers.SerializerMethodField()
    last_message = serializers.SerializerMethodField()
    last_message_time = serializers.SerializerMethodField()

    class Meta:
        model = Conversation
        fields = (
            "code",
            "user",
            "partner",
            "unread_messages_count",
            "last_message",
            "last_message_time",
        )

    def _public_user(self, user):
        return {
            "public_id": str(user.public_id),
            "display_name": user.full_name,
        }

    def get_user(self, obj):
        return self._public_user(self.context["request"].user)

    def get_partner(self, obj):
        user = self.context["request"].user
        partner = obj.participants.exclude(pk=user.pk).first()
        return self._public_user(partner) if partner else None

    def get_unread_messages_count(self, obj):
        user = self.context["request"].user
        return obj.messages.filter(is_read=False, mark_deleted=False).exclude(author=user).count()

    def get_last_message(self, obj):
        return obj.last_message

    def get_last_message_time(self, obj):
        return obj.last_message_time


class ConversationMessagesSerializer(serializers.ModelSerializer):
    messages = MessageSerializer(many=True, read_only=True)

    class Meta:
        model = Conversation
        fields = ("messages",)


class CreateConversationSerializer(serializers.Serializer):
    participant_id = serializers.UUIDField()
