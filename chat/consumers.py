import json
from collections import deque
from time import monotonic

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer

from .models import Conversation
from .services import MessagingConflict, MessagingError, MessagingForbidden, send_message


class ChatConsumer(AsyncJsonWebsocketConsumer):
    async def connect(self):
        user = self.scope.get("user")
        if not user or not user.is_authenticated:
            await self.close(code=4401)
            return
        self.room_name = str(self.scope["url_route"]["kwargs"]["room_name"])
        self.room_group_name = f"chat_{self.room_name}"
        self.conversation = await self.get_conversation(self.room_name, user.pk)
        if self.conversation is None:
            await self.close(code=4403)
            return
        self.message_times = deque()
        await self.channel_layer.group_add(self.room_group_name, self.channel_name)
        await self.accept()

    async def disconnect(self, close_code):
        if hasattr(self, "room_group_name"):
            await self.channel_layer.group_discard(
                self.room_group_name,
                self.channel_name,
            )

    async def receive_json(self, content, **kwargs):
        if not isinstance(content, dict):
            await self.send_json({"type": "error", "detail": "A JSON object is required."})
            return
        now = monotonic()
        while self.message_times and self.message_times[0] <= now - 10:
            self.message_times.popleft()
        if len(self.message_times) >= 5:
            await self.send_json({"type": "error", "detail": "Message rate limit exceeded."})
            return
        self.message_times.append(now)

        message_content = content.get("content")
        idempotency_key = content.get("idempotency_key")
        if not isinstance(message_content, str) or not isinstance(idempotency_key, str):
            await self.send_json(
                {"type": "error", "detail": "content and idempotency_key are required."}
            )
            return
        if len(idempotency_key) > 64 or any(char.isspace() for char in idempotency_key):
            await self.send_json({"type": "error", "detail": "Invalid idempotency key."})
            return
        try:
            message, created = await self.persist_message(
                message_content,
                idempotency_key,
            )
        except MessagingForbidden as exc:
            await self.send_json({"type": "error", "detail": str(exc), "code": 403})
            return
        except MessagingConflict as exc:
            await self.send_json({"type": "error", "detail": str(exc), "code": 409})
            return
        except MessagingError as exc:
            await self.send_json({"type": "error", "detail": str(exc), "code": 400})
            return
        if not created:
            await self.send_json(
                {
                    "type": "message.ack",
                    "message_id": str(message.public_id),
                    "created": False,
                }
            )

    async def chat_message(self, event):
        await self.send_json({"type": "message.created", "message": event["message"]})

    @database_sync_to_async
    def get_conversation(self, room_name, user_id):
        return Conversation.objects.filter(code=room_name, participants__id=user_id).first()

    @database_sync_to_async
    def persist_message(self, content, idempotency_key):
        return send_message(
            conversation=self.conversation,
            author=self.scope["user"],
            content=content,
            idempotency_key=idempotency_key,
        )
