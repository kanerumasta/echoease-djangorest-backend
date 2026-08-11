from asgiref.sync import async_to_sync
from channels.testing import WebsocketCommunicator
from django.core.cache import cache
from django.test import TestCase, TransactionTestCase
from rest_framework.test import APIClient

from core.asgi import application
from notification.models import Notification
from users.models import UserAccount

from .models import ConversationBlock, ConversationState, Message, WebSocketTicket


class MessagingAPITest(TestCase):
    password = "StrongPassword!123"

    def setUp(self):
        cache.clear()
        self.first = self.user("first@example.com", "First")
        self.second = self.user("second@example.com", "Second")
        self.outsider = self.user("outsider@example.com", "Outsider")
        self.first_client, self.first_login = self.client_for(self.first)
        self.second_client, _ = self.client_for(self.second)
        self.outsider_client, _ = self.client_for(self.outsider)

    def user(self, email, first_name):
        return UserAccount.objects.create_user(
            email=email,
            password=self.password,
            first_name=first_name,
            last_name="Member",
            is_verified=True,
        )

    def client_for(self, user):
        client = APIClient()
        response = client.post(
            "/api/v2/auth/login/",
            {"email": user.email, "password": self.password, "client_type": "mobile"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access_token']}")
        return client, response

    def create_conversation(self):
        response = self.first_client.post(
            "/api/v2/messaging/conversations/",
            {"participant_id": str(self.second.public_id)},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        return response.data["code"]

    def test_conversation_is_owner_scoped_and_pair_is_unique(self):
        code = self.create_conversation()
        duplicate = self.first_client.post(
            "/api/v2/messaging/conversations/",
            {"participant_id": str(self.second.public_id)},
            format="json",
        )
        self.assertEqual(duplicate.status_code, 200)
        self.assertEqual(duplicate.data["code"], code)
        self.assertEqual(self.outsider_client.get(f"/api/v2/messaging/conversations/{code}/").status_code, 404)

    def test_message_is_idempotent_durable_and_block_aware(self):
        code = self.create_conversation()
        url = f"/api/v2/messaging/conversations/{code}/messages/"
        payload = {"content": "Hello there", "idempotency_key": "mobile-001"}
        created = self.first_client.post(url, payload, format="json")
        repeated = self.first_client.post(url, payload, format="json")

        self.assertEqual(created.status_code, 201)
        self.assertEqual(repeated.status_code, 200)
        self.assertEqual(created.data["public_id"], repeated.data["public_id"])
        self.assertEqual(Message.objects.count(), 1)
        mismatched_retry = self.first_client.post(
            url,
            {"content": "Different payload", "idempotency_key": "mobile-001"},
            format="json",
        )
        self.assertEqual(mismatched_retry.status_code, 409)
        notification = Notification.objects.get(user=self.second)
        self.assertEqual(str(notification.chat_message.public_id), created.data["public_id"])
        self.assertNotIn("Hello there", notification.description)

        blocked = self.second_client.post(
            f"/api/v2/messaging/conversations/{code}/block/",
            format="json",
        )
        self.assertEqual(blocked.status_code, 204)
        self.assertEqual(ConversationBlock.objects.count(), 1)
        refused = self.first_client.post(
            url,
            {"content": "Blocked", "idempotency_key": "mobile-002"},
            format="json",
        )
        self.assertEqual(refused.status_code, 403)

    def test_read_marks_only_incoming_messages_and_notification(self):
        code = self.create_conversation()
        first_url = f"/api/v2/messaging/conversations/{code}/messages/"
        self.first_client.post(
            first_url,
            {"content": "Incoming", "idempotency_key": "read-001"},
            format="json",
        )
        self.second_client.post(
            first_url,
            {"content": "My message", "idempotency_key": "read-002"},
            format="json",
        )
        response = self.second_client.post(
            f"/api/v2/messaging/conversations/{code}/read/",
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(Message.objects.get(content="Incoming").is_read)
        self.assertFalse(Message.objects.get(content="My message").is_read)
        self.assertTrue(Notification.objects.get(user=self.second).is_read)
        state = ConversationState.objects.get(user=self.second)
        self.assertIsNotNone(state.read_at)

    def test_ticket_is_short_lived_and_single_use(self):
        response = self.first_client.post("/api/v2/messaging/ws-ticket/", format="json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["expires_in"], 60)
        self.assertNotIn(response.data["ticket"], WebSocketTicket.objects.values_list("token_hash", flat=True))


class MessagingWebSocketTest(TransactionTestCase):
    reset_sequences = True
    password = "StrongPassword!123"

    def setUp(self):
        self.first = UserAccount.objects.create_user(
            email="socket@example.com",
            password=self.password,
            first_name="Socket",
            last_name="Member",
            is_verified=True,
        )
        self.second = UserAccount.objects.create_user(
            email="peer@example.com",
            password=self.password,
            first_name="Peer",
            last_name="Member",
            is_verified=True,
        )
        client = APIClient()
        login = client.post(
            "/api/v2/auth/login/",
            {"email": self.first.email, "password": self.password, "client_type": "mobile"},
            format="json",
        )
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['access_token']}")
        conversation = client.post(
            "/api/v2/messaging/conversations/",
            {"participant_id": str(self.second.public_id)},
            format="json",
        )
        self.code = conversation.data["code"]
        self.ticket = client.post("/api/v2/messaging/ws-ticket/", format="json").data["ticket"]

    def test_ticket_authenticates_once_and_persists_json_message(self):
        async_to_sync(self.websocket_scenario)()

    async def websocket_scenario(self):
        headers = [(b"origin", b"http://testserver")]
        socket = WebsocketCommunicator(
            application,
            f"/ws/chat/{self.code}/?ticket={self.ticket}",
            headers=headers,
        )
        connected, _ = await socket.connect()
        self.assertTrue(connected)
        await socket.send_json_to({"content": "Socket message", "idempotency_key": "socket-1"})
        event = await socket.receive_json_from()
        self.assertEqual(event["type"], "message.created")
        self.assertEqual(event["message"]["content"], "Socket message")
        await socket.disconnect()

        replay = WebsocketCommunicator(
            application,
            f"/ws/chat/{self.code}/?ticket={self.ticket}",
            headers=headers,
        )
        connected_again, close_code = await replay.connect()
        self.assertFalse(connected_again)
        self.assertEqual(close_code, 4401)
