import uuid

from django.db import migrations
from django.utils import timezone


def backfill_messaging(apps, schema_editor):
    Conversation = apps.get_model("chat", "Conversation")
    ConversationBlock = apps.get_model("chat", "ConversationBlock")
    ConversationState = apps.get_model("chat", "ConversationState")
    Message = apps.get_model("chat", "Message")

    orphan_count = Message.objects.filter(conversation__isnull=True).count()
    if orphan_count:
        raise RuntimeError(
            f"Cannot secure messaging: {orphan_count} messages have no conversation. "
            "Assign or remove those rows before retrying the migration."
        )

    used_pairs = set()
    for conversation in Conversation.objects.prefetch_related(
        "participants", "deleted_for", "blocked_users"
    ).iterator(chunk_size=500):
        participant_ids = sorted(conversation.participants.values_list("id", flat=True))
        updates = []
        if len(participant_ids) == 2:
            pair_key = f"direct:{participant_ids[0]}:{participant_ids[1]}"
            if pair_key not in used_pairs:
                conversation.pair_key = pair_key
                used_pairs.add(pair_key)
                updates.append("pair_key")
        last_message = conversation.messages.order_by("-created_at", "-pk").first()
        if last_message:
            conversation.last_message_at = last_message.created_at
            updates.append("last_message_at")
        if updates:
            conversation.save(update_fields=updates)

        for user_id in participant_ids:
            archived = conversation.deleted_for.filter(id=user_id).exists()
            ConversationState.objects.get_or_create(
                conversation_id=conversation.pk,
                user_id=user_id,
                defaults={"archived_at": timezone.now() if archived else None},
            )

        if len(participant_ids) == 2:
            for blocked_id in conversation.blocked_users.values_list("id", flat=True):
                if blocked_id not in participant_ids:
                    continue
                blocker_id = next(value for value in participant_ids if value != blocked_id)
                ConversationBlock.objects.get_or_create(
                    conversation_id=conversation.pk,
                    blocker_id=blocker_id,
                    blocked_id=blocked_id,
                )

    for message in Message.objects.all().iterator():
        updates = []
        if message.public_id is None:
            message.public_id = uuid.uuid4()
            updates.append("public_id")
        if not message.idempotency_key:
            message.idempotency_key = f"legacy-{uuid.uuid4().hex}"
            updates.append("idempotency_key")
        if message.is_read and message.read_at is None:
            message.read_at = message.created_at
            updates.append("read_at")
        if updates:
            message.save(update_fields=updates)


class Migration(migrations.Migration):
    dependencies = [("chat", "0012_conversationblock_conversationstate_websocketticket_and_more")]

    operations = [migrations.RunPython(backfill_messaging, migrations.RunPython.noop)]
