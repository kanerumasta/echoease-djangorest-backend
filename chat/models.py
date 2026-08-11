import hashlib
import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class Conversation(models.Model):
    class Kind(models.TextChoices):
        DIRECT = "direct", "Direct"
        SUPPORT = "support", "Support"
        AI = "ai", "AI assistant"

    code = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    kind = models.CharField(max_length=16, choices=Kind.choices, default=Kind.DIRECT)
    pair_key = models.CharField(max_length=80, unique=True, null=True, blank=True)
    participants = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        related_name="conversations",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="created_conversations",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(default=timezone.now, editable=False)
    updated_at = models.DateTimeField(auto_now=True)
    last_message_at = models.DateTimeField(null=True, blank=True, db_index=True)

    # Retained during the v1 compatibility window. V2 uses ConversationState and
    # ConversationBlock, whose ownership semantics are explicit.
    deleted_for = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        related_name="deleted_conversations",
        blank=True,
    )
    blocked_users = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True)

    class Meta:
        ordering = ("-last_message_at", "-created_at")

    def __str__(self):
        return str(self.code)

    @property
    def last_message(self):
        last_msg = self.messages.order_by("-created_at", "-pk").first()
        return last_msg.content if last_msg else ""

    @property
    def last_message_time(self):
        last_msg = self.messages.order_by("-created_at", "-pk").first()
        if last_msg:
            return timezone.localtime(last_msg.created_at).strftime("%I:%M %p")
        return ""

    @staticmethod
    def direct_pair_key(first_user_id, second_user_id):
        low, high = sorted((int(first_user_id), int(second_user_id)))
        return f"direct:{low}:{high}"


class ConversationState(models.Model):
    conversation = models.ForeignKey(
        Conversation,
        related_name="participant_states",
        on_delete=models.CASCADE,
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="conversation_states",
        on_delete=models.CASCADE,
    )
    last_read_message = models.ForeignKey(
        "Message",
        related_name="read_states",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    read_at = models.DateTimeField(null=True, blank=True)
    archived_at = models.DateTimeField(null=True, blank=True, db_index=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("conversation", "user"),
                name="chat_unique_participant_state",
            )
        ]


class ConversationBlock(models.Model):
    conversation = models.ForeignKey(
        Conversation,
        related_name="blocks",
        on_delete=models.CASCADE,
    )
    blocker = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="conversation_blocks_created",
        on_delete=models.CASCADE,
    )
    blocked = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="conversation_blocks_received",
        on_delete=models.CASCADE,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("conversation", "blocker", "blocked"),
                name="chat_unique_conversation_block",
            ),
            models.CheckConstraint(
                condition=~models.Q(blocker=models.F("blocked")),
                name="chat_cannot_block_self",
            ),
        ]


class Message(models.Model):
    class Kind(models.TextChoices):
        USER = "user", "User"
        SYSTEM = "system", "System"
        ASSISTANT = "assistant", "AI assistant"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    conversation = models.ForeignKey(
        Conversation,
        related_name="messages",
        on_delete=models.PROTECT,
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="sent_messages",
    )
    kind = models.CharField(max_length=16, choices=Kind.choices, default=Kind.USER)
    content = models.TextField(max_length=4000)
    idempotency_key = models.CharField(max_length=100, unique=True)
    is_read = models.BooleanField(default=False)
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    mark_deleted = models.BooleanField(default=False)

    class Meta:
        ordering = ("created_at", "pk")
        indexes = [
            models.Index(
                fields=("conversation", "created_at"),
                name="chat_message_timeline_idx",
            ),
            models.Index(
                fields=("conversation", "is_read"),
                name="chat_message_unread_idx",
            ),
        ]

    def save(self, *args, **kwargs):
        if self._state.adding and not self.idempotency_key:
            self.idempotency_key = f"legacy-{uuid.uuid4().hex}"
        if not self._state.adding:
            original = type(self).objects.filter(pk=self.pk).values(
                "conversation_id", "author_id", "kind", "content", "idempotency_key"
            ).first()
            immutable = ("conversation_id", "author_id", "kind", "content", "idempotency_key")
            if original and any(original[field] != getattr(self, field) for field in immutable):
                raise RuntimeError("Message identity and content are immutable")
        return super().save(*args, **kwargs)


class WebSocketTicket(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    token_hash = models.CharField(max_length=64, unique=True, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="websocket_tickets",
        on_delete=models.CASCADE,
    )
    session = models.ForeignKey(
        "identity.AuthenticationSession",
        related_name="websocket_tickets",
        on_delete=models.CASCADE,
    )
    expires_at = models.DateTimeField(db_index=True)
    consumed_at = models.DateTimeField(null=True, blank=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    @staticmethod
    def hash_token(token):
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    @property
    def is_usable(self):
        return self.consumed_at is None and self.expires_at > timezone.now()
