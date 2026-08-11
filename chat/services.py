import secrets
from datetime import timedelta

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.db import transaction
from django.utils import timezone

from identity.models import AuthenticationSession
from identity.services import account_can_authenticate
from notification.models import Notification

from .models import (
    Conversation,
    ConversationBlock,
    ConversationState,
    Message,
    WebSocketTicket,
)


class MessagingError(Exception):
    pass


class MessagingConflict(MessagingError):
    pass


class MessagingForbidden(MessagingError):
    pass


def participant_conversations(user):
    archived_ids = ConversationState.objects.filter(
        user=user,
        archived_at__isnull=False,
    ).values("conversation_id")
    return (
        Conversation.objects.filter(participants=user)
        .exclude(pk__in=archived_ids)
        .prefetch_related("participants")
        .distinct()
    )


def require_participant(conversation, user):
    if not conversation.participants.filter(pk=user.pk).exists():
        raise MessagingForbidden("You are not a participant in this conversation.")


@transaction.atomic
def get_or_create_direct_conversation(*, actor, other_user):
    if actor.pk == other_user.pk:
        raise MessagingError("A direct conversation requires another user.")
    if not account_can_authenticate(other_user):
        raise MessagingError("The selected account is unavailable.")
    pair_key = Conversation.direct_pair_key(actor.pk, other_user.pk)
    conversation, created = Conversation.objects.get_or_create(
        pair_key=pair_key,
        defaults={"kind": Conversation.Kind.DIRECT, "created_by": actor},
    )
    if created:
        conversation.participants.add(actor, other_user)
    ConversationState.objects.get_or_create(conversation=conversation, user=actor)
    ConversationState.objects.get_or_create(conversation=conversation, user=other_user)
    ConversationState.objects.filter(
        conversation=conversation,
        user=actor,
    ).update(archived_at=None)
    return conversation


def _message_payload(message):
    return {
        "public_id": str(message.public_id),
        "conversation_id": str(message.conversation_id),
        "author_id": str(message.author.public_id),
        "author_name": message.author.full_name,
        "kind": message.kind,
        "content": message.content,
        "created_at": message.created_at.isoformat(),
        "read_at": message.read_at.isoformat() if message.read_at else None,
    }


def _broadcast_message(message, recipient_ids):
    channel_layer = get_channel_layer()
    if channel_layer is None:
        return
    payload = _message_payload(message)
    async_to_sync(channel_layer.group_send)(
        f"chat_{message.conversation_id}",
        {"type": "chat.message", "message": payload},
    )
    for user_id in recipient_ids:
        async_to_sync(channel_layer.group_send)(
            f"user_{user_id}",
            {
                "type": "notification.event",
                "notification": {
                    "type": "message",
                    "conversation_id": str(message.conversation_id),
                    "message_id": str(message.public_id),
                    "created_at": message.created_at.isoformat(),
                },
            },
        )


@transaction.atomic
def send_message(*, conversation, author, content, idempotency_key):
    conversation = Conversation.objects.select_for_update().get(pk=conversation.pk)
    require_participant(conversation, author)
    if conversation.kind == Conversation.Kind.AI:
        raise MessagingForbidden("AI conversations are not enabled.")
    cleaned = content.strip()
    if not cleaned:
        raise MessagingError("Message content cannot be blank.")
    if len(cleaned) > 4000:
        raise MessagingError("Message content cannot exceed 4000 characters.")
    if (
        not idempotency_key
        or len(idempotency_key) > 64
        or any(character.isspace() for character in idempotency_key)
    ):
        raise MessagingError("A valid idempotency key is required.")
    scoped_key = f"{author.pk}:{idempotency_key}"
    existing = Message.objects.filter(idempotency_key=scoped_key).first()
    if existing:
        if (
            existing.author_id != author.pk
            or existing.conversation_id != conversation.pk
            or existing.content != cleaned
        ):
            raise MessagingConflict("The idempotency key was already used.")
        return existing, False
    if ConversationBlock.objects.filter(conversation=conversation).exists():
        raise MessagingForbidden("Messaging is disabled for this conversation.")

    message = Message.objects.create(
        conversation=conversation,
        author=author,
        content=cleaned,
        idempotency_key=scoped_key,
    )
    conversation.last_message_at = message.created_at
    conversation.save(update_fields=("last_message_at", "updated_at"))
    ConversationState.objects.filter(
        conversation=conversation,
        user=author,
    ).update(archived_at=None)

    recipient_ids = list(
        conversation.participants.exclude(pk=author.pk).values_list("pk", flat=True)
    )
    for recipient_id in recipient_ids:
        Notification.objects.get_or_create(
            event_key=f"chat-message:{message.pk}:{recipient_id}",
            defaults={
                "user_id": recipient_id,
                "notification_type": "message",
                "title": "New message",
                "description": f"{author.full_name or 'Someone'} sent you a message.",
                "chat_message": message,
                "payload": {
                    "conversation_id": str(conversation.pk),
                    "message_id": str(message.public_id),
                },
            },
        )
    transaction.on_commit(lambda: _broadcast_message(message, recipient_ids))
    return message, True


@transaction.atomic
def mark_conversation_read(*, conversation, user):
    require_participant(conversation, user)
    now = timezone.now()
    incoming = Message.objects.filter(conversation=conversation).exclude(author=user)
    marked = incoming.filter(is_read=False).update(is_read=True, read_at=now)
    latest = incoming.order_by("-created_at", "-pk").first()
    state, _ = ConversationState.objects.get_or_create(
        conversation=conversation,
        user=user,
    )
    state.last_read_message = latest
    state.read_at = now
    state.archived_at = None
    state.save(update_fields=("last_read_message", "read_at", "archived_at"))
    Notification.objects.filter(
        user=user,
        chat_message__conversation=conversation,
        is_read=False,
    ).update(is_read=True, read_at=now)
    return marked


@transaction.atomic
def archive_conversation(*, conversation, user):
    require_participant(conversation, user)
    state, _ = ConversationState.objects.get_or_create(
        conversation=conversation,
        user=user,
    )
    state.archived_at = timezone.now()
    state.save(update_fields=("archived_at",))


@transaction.atomic
def block_conversation(*, conversation, blocker):
    require_participant(conversation, blocker)
    blocked = conversation.participants.exclude(pk=blocker.pk).first()
    if blocked is None:
        raise MessagingError("The conversation has no other participant.")
    block, _ = ConversationBlock.objects.get_or_create(
        conversation=conversation,
        blocker=blocker,
        blocked=blocked,
    )
    return block


def unblock_conversation(*, conversation, blocker):
    require_participant(conversation, blocker)
    ConversationBlock.objects.filter(conversation=conversation, blocker=blocker).delete()


@transaction.atomic
def issue_websocket_ticket(*, user, session_id):
    session = AuthenticationSession.objects.filter(
        id=session_id,
        user=user,
        revoked_at__isnull=True,
        expires_at__gt=timezone.now(),
    ).first()
    if session is None or not account_can_authenticate(user):
        raise MessagingForbidden("The authentication session is unavailable.")
    raw_token = secrets.token_urlsafe(32)
    WebSocketTicket.objects.create(
        token_hash=WebSocketTicket.hash_token(raw_token),
        user=user,
        session=session,
        expires_at=timezone.now() + timedelta(seconds=60),
    )
    return raw_token


@transaction.atomic
def consume_websocket_ticket(raw_token):
    if not raw_token or len(raw_token) > 128:
        return None
    ticket = (
        WebSocketTicket.objects.select_for_update()
        .select_related("user", "session")
        .filter(token_hash=WebSocketTicket.hash_token(raw_token))
        .first()
    )
    now = timezone.now()
    if (
        ticket is None
        or ticket.consumed_at is not None
        or ticket.expires_at <= now
        or ticket.session.revoked_at is not None
        or ticket.session.expires_at <= now
        or not account_can_authenticate(ticket.user)
    ):
        return None
    ticket.consumed_at = now
    ticket.save(update_fields=("consumed_at",))
    return ticket.user
