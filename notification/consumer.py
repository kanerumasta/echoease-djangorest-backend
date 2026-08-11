from channels.generic.websocket import AsyncJsonWebsocketConsumer


class NotificationConsumer(AsyncJsonWebsocketConsumer):
    async def connect(self):
        user = self.scope.get("user")
        if not user or not user.is_authenticated:
            await self.close(code=4401)
            return
        self.group_name = f"user_{user.pk}"
        await self.channel_layer.group_add(self.group_name, self.channel_name)
        await self.accept()

    async def disconnect(self, close_code):
        if hasattr(self, "group_name"):
            await self.channel_layer.group_discard(self.group_name, self.channel_name)

    async def notification_event(self, event):
        await self.send_json(
            {"type": "notification.created", "notification": event["notification"]}
        )

    # Compatibility handlers for existing booking/application event producers.
    async def booking_notification(self, event):
        await self.send_json(
            {
                "type": "notification.created",
                "notification": {
                    "type": event.get("booking_type", "booking"),
                    "booking": event.get("booking"),
                },
            }
        )

    async def message_notification(self, event):
        await self.send_json(
            {
                "type": "notification.created",
                "notification": {"type": "message"},
            }
        )

    async def application_notification(self, event):
        await self._send_legacy("application", event)

    async def connection_notification(self, event):
        await self._send_legacy("connection", event)

    async def refund_notification(self, event):
        await self._send_legacy("refund", event)

    async def _send_legacy(self, event_type, event):
        await self.send_json(
            {
                "type": "notification.created",
                "notification": {
                    "type": event_type,
                    "message": event.get("message", "You have a new notification."),
                },
            }
        )
