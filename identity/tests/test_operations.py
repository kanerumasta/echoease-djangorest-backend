from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from identity.models import (
    AccountEmailDelivery,
    AuthenticationEvent,
    AuthenticationSession,
)
from users.models import UserAccount


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    AUTH_EMAIL_DELIVERY_SYNC=True,
)
class AuthenticationOperationsTest(TestCase):
    password = "StrongPassword!123"

    def setUp(self):
        self.user = UserAccount.objects.create_user(
            email="operations@example.com",
            password=self.password,
            first_name="Operations",
            last_name="Member",
            is_verified=True,
        )
        self.client = APIClient()

    def mobile_login(self, password=None):
        return self.client.post(
            "/api/v2/auth/login/",
            {
                "email": self.user.email,
                "password": password or self.password,
                "client_type": "mobile",
            },
            format="json",
        )

    def test_login_success_and_failure_create_privacy_safe_audit_events(self):
        success = self.mobile_login()
        failure = self.mobile_login(password="incorrect-password")

        self.assertEqual(success.status_code, 200)
        self.assertEqual(failure.status_code, 401)
        succeeded = AuthenticationEvent.objects.get(
            event_type=AuthenticationEvent.EventType.LOGIN_SUCCEEDED
        )
        failed = AuthenticationEvent.objects.get(
            event_type=AuthenticationEvent.EventType.LOGIN_FAILED
        )
        self.assertEqual(succeeded.user, self.user)
        self.assertTrue(succeeded.subject_hash)
        self.assertTrue(failed.subject_hash)
        self.assertNotIn(self.user.email, str(failed.metadata))

    def test_authentication_events_are_append_only(self):
        self.mobile_login()
        event = AuthenticationEvent.objects.first()
        event.success = False
        with self.assertRaises(RuntimeError):
            event.save()
        with self.assertRaises(RuntimeError):
            event.delete()
        with self.assertRaises(RuntimeError):
            AuthenticationEvent.objects.filter(id=event.id).update(success=False)

    @patch("identity.delivery.send_account_email_now", side_effect=RuntimeError("SMTP down"))
    def test_failed_email_is_retained_for_retry_without_leaking_error_text(self, _send):
        response = self.client.post(
            "/api/v2/auth/register/",
            {
                "email": "delivery@example.com",
                "first_name": "Delivery",
                "last_name": "Member",
                "password": self.password,
                "password_retype": self.password,
                "client_type": "mobile",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        delivery = AccountEmailDelivery.objects.get()
        self.assertEqual(delivery.status, AccountEmailDelivery.Status.FAILED)
        self.assertEqual(delivery.attempts, 1)
        self.assertEqual(delivery.last_error, "RuntimeError")
        self.assertNotIn("SMTP down", delivery.last_error)

    def test_cleanup_command_removes_only_sessions_past_retention(self):
        old_login = self.mobile_login()
        old_session = AuthenticationSession.objects.get(id=old_login.data["session_id"])
        old_session.revoked_at = timezone.now() - timedelta(days=31)
        old_session.save(update_fields=("revoked_at",))

        current_login = self.mobile_login()
        output = StringIO()
        call_command("cleanup_auth_sessions", stdout=output)

        self.assertFalse(AuthenticationSession.objects.filter(id=old_session.id).exists())
        self.assertTrue(
            AuthenticationSession.objects.filter(id=current_login.data["session_id"]).exists()
        )
        self.assertIn("Removed 1", output.getvalue())
