from django.test import TestCase
from rest_framework.test import APIClient

from users.models import UserAccount

from .models import Notification


class NotificationSecurityTest(TestCase):
    password = "StrongPassword!123"

    def setUp(self):
        self.owner = self.user("owner@example.com", "Owner")
        self.other = self.user("other-notification@example.com", "Other")
        self.owner_client = self.client_for(self.owner)
        self.other_client = self.client_for(self.other)
        self.notification = Notification.objects.create(
            user=self.owner,
            notification_type="admin",
            title="Account update",
            description="A safe notification.",
        )

    def user(self, email, name):
        return UserAccount.objects.create_user(
            email=email,
            password=self.password,
            first_name=name,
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
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access_token']}")
        return client

    def test_detail_read_and_delete_are_owner_scoped(self):
        url = f"/api/v2/notifications/{self.notification.public_id}/"
        self.assertEqual(self.other_client.get(url).status_code, 404)
        self.assertEqual(self.other_client.patch(url, {}, format="json").status_code, 404)
        self.assertEqual(self.other_client.delete(url).status_code, 404)

        response = self.owner_client.patch(url, {}, format="json")
        self.assertEqual(response.status_code, 200)
        self.notification.refresh_from_db()
        self.assertTrue(self.notification.is_read)
        self.assertIsNotNone(self.notification.read_at)
        self.assertEqual(self.owner_client.delete(url).status_code, 204)
        self.notification.refresh_from_db()
        self.assertIsNotNone(self.notification.deleted_at)

    def test_serializer_does_not_expose_owner_or_internal_id(self):
        response = self.owner_client.get("/api/v2/notifications/")
        self.assertEqual(response.status_code, 200)
        item = response.data["results"][0]
        self.assertNotIn("user", item)
        self.assertNotIn("id", item)
        self.assertNotIn("email", str(item).lower())
