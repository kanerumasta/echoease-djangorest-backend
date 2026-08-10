from django.contrib.auth.tokens import default_token_generator
from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from rest_framework.test import APIClient

from identity.models import AuthenticationSession
from users.models import UserAccount


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    AUTH_EMAIL_DELIVERY_SYNC=True,
)
class AuthenticationAPITest(TestCase):
    password = "StrongPassword!123"

    def setUp(self):
        cache.clear()
        self.user = UserAccount.objects.create_user(
            email="member@example.com",
            password=self.password,
            first_name="Echo",
            last_name="Member",
            is_verified=True,
        )
        self.mobile = APIClient()

    def csrf_web_client(self):
        client = APIClient(enforce_csrf_checks=True)
        response = client.get("/api/v2/auth/csrf/")
        self.assertEqual(response.status_code, 200)
        return client, response.data["csrf_token"]

    def mobile_login(self, client=None, **overrides):
        client = client or self.mobile
        payload = {
            "email": self.user.email,
            "password": self.password,
            "client_type": "mobile",
            **overrides,
        }
        return client.post("/api/v2/auth/login/", payload, format="json")

    def test_registration_requires_verification(self):
        response = self.mobile.post(
            "/api/v2/auth/register/",
            {
                "email": "new@example.com",
                "first_name": "New",
                "last_name": "Member",
                "password": self.password,
                "password_retype": self.password,
                "client_type": "mobile",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        created = UserAccount.objects.get(email="new@example.com")
        self.assertFalse(created.is_active)
        self.assertFalse(created.is_verified)
        self.assertEqual(len(mail.outbox), 1)

        login = self.mobile.post(
            "/api/v2/auth/login/",
            {
                "email": created.email,
                "password": self.password,
                "client_type": "mobile",
            },
            format="json",
        )
        self.assertEqual(login.status_code, 401)

    def test_email_verification_activates_account(self):
        user = UserAccount.objects.create_user(
            email="pending@example.com",
            password=self.password,
            first_name="Pending",
            last_name="Member",
            is_active=False,
            is_verified=False,
        )
        response = self.mobile.post(
            "/api/v2/auth/verify-email/",
            {
                "uid": urlsafe_base64_encode(force_bytes(user.pk)),
                "token": default_token_generator.make_token(user),
            },
            format="json",
        )

        self.assertEqual(response.status_code, 204)
        user.refresh_from_db()
        self.assertTrue(user.is_active)
        self.assertTrue(user.is_verified)

    def test_web_login_requires_csrf(self):
        client = APIClient(enforce_csrf_checks=True)
        response = client.post(
            "/api/v2/auth/login/",
            {"email": self.user.email, "password": self.password},
            format="json",
        )
        self.assertEqual(response.status_code, 403)

    def test_web_login_sets_isolated_http_only_cookies_without_returning_tokens(self):
        client, csrf_token = self.csrf_web_client()
        response = client.post(
            "/api/v2/auth/login/",
            {"email": self.user.email, "password": self.password},
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("ee_v2_access", response.cookies)
        self.assertIn("ee_v2_refresh", response.cookies)
        self.assertTrue(response.cookies["ee_v2_access"]["httponly"])
        self.assertTrue(response.cookies["ee_v2_refresh"]["httponly"])
        self.assertNotIn("access_token", response.data)
        self.assertNotIn("refresh_token", response.data)

    def test_mobile_login_returns_bearer_tokens_without_cookies(self):
        response = self.mobile_login()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["token_type"], "Bearer")
        self.assertIn("access_token", response.data)
        self.assertIn("refresh_token", response.data)
        self.assertNotIn("ee_v2_access", response.cookies)
        self.assertNotIn("ee_v2_refresh", response.cookies)

    def test_authentication_failures_are_generic_for_account_states(self):
        invalid_password = self.mobile_login(password="incorrect-password")
        self.assertEqual(invalid_password.status_code, 401)

        self.user.is_suspended = True
        self.user.save(update_fields=("is_suspended",))
        suspended = self.mobile_login()
        self.assertEqual(suspended.status_code, 401)
        self.assertEqual(suspended.data["detail"], invalid_password.data["detail"])

    def test_refresh_rotation_and_reuse_detection_revoke_the_token_family(self):
        login = self.mobile_login()
        original_refresh = login.data["refresh_token"]
        original_expiry = AuthenticationSession.objects.get(
            id=login.data["session_id"]
        ).expires_at
        rotated = self.mobile.post(
            "/api/v2/auth/refresh/",
            {"client_type": "mobile", "refresh_token": original_refresh},
            format="json",
        )
        self.assertEqual(rotated.status_code, 200)
        replacement_refresh = rotated.data["refresh_token"]
        self.assertNotEqual(replacement_refresh, original_refresh)
        self.assertEqual(
            AuthenticationSession.objects.get(id=rotated.data["session_id"]).expires_at,
            original_expiry,
        )

        reuse = self.mobile.post(
            "/api/v2/auth/refresh/",
            {"client_type": "mobile", "refresh_token": original_refresh},
            format="json",
        )
        self.assertEqual(reuse.status_code, 401)

        replacement = self.mobile.post(
            "/api/v2/auth/refresh/",
            {"client_type": "mobile", "refresh_token": replacement_refresh},
            format="json",
        )
        self.assertEqual(replacement.status_code, 401)
        self.assertFalse(
            AuthenticationSession.objects.filter(revoked_at__isnull=True).exists()
        )

    def test_logout_revokes_access_immediately(self):
        login = self.mobile_login()
        access = login.data["access_token"]
        logout = self.mobile.post(
            "/api/v2/auth/logout/",
            {
                "client_type": "mobile",
                "refresh_token": login.data["refresh_token"],
            },
            format="json",
        )
        self.assertEqual(logout.status_code, 204)

        me = self.mobile.get(
            "/api/v2/auth/me/",
            HTTP_AUTHORIZATION=f"Bearer {access}",
        )
        self.assertEqual(me.status_code, 401)

    def test_account_response_excludes_sensitive_documents_and_privilege_flags(self):
        login = self.mobile_login()
        me = self.mobile.get(
            "/api/v2/auth/me/",
            HTTP_AUTHORIZATION=f"Bearer {login.data['access_token']}",
        )

        self.assertEqual(me.status_code, 200)
        self.assertEqual(
            set(me.data),
            {
                "id",
                "email",
                "first_name",
                "last_name",
                "role",
                "is_verified",
                "account_status",
            },
        )

    def test_user_cannot_revoke_another_users_session(self):
        other = UserAccount.objects.create_user(
            email="other@example.com",
            password=self.password,
            first_name="Other",
            last_name="Member",
            is_verified=True,
        )
        other_client = APIClient()
        other_login = other_client.post(
            "/api/v2/auth/login/",
            {
                "email": other.email,
                "password": self.password,
                "client_type": "mobile",
            },
            format="json",
        )
        own_login = self.mobile_login()

        response = self.mobile.delete(
            f"/api/v2/auth/sessions/{other_login.data['session_id']}/",
            HTTP_AUTHORIZATION=f"Bearer {own_login.data['access_token']}",
        )
        self.assertEqual(response.status_code, 404)

    def test_password_change_revokes_all_sessions(self):
        first = self.mobile_login()
        second = self.mobile_login(client=APIClient())
        new_password = "EvenStrongerPassword!456"
        changed = self.mobile.post(
            "/api/v2/auth/password/change/",
            {
                "current_password": self.password,
                "new_password": new_password,
                "new_password_retype": new_password,
            },
            format="json",
            HTTP_AUTHORIZATION=f"Bearer {first.data['access_token']}",
        )
        self.assertEqual(changed.status_code, 204)
        self.assertFalse(
            AuthenticationSession.objects.filter(revoked_at__isnull=True).exists()
        )

        old_access = self.mobile.get(
            "/api/v2/auth/me/",
            HTTP_AUTHORIZATION=f"Bearer {second.data['access_token']}",
        )
        self.assertEqual(old_access.status_code, 401)

    def test_password_reset_response_does_not_enumerate_accounts(self):
        existing = self.mobile.post(
            "/api/v2/auth/password/reset/",
            {"email": self.user.email, "client_type": "mobile"},
            format="json",
        )
        missing = self.mobile.post(
            "/api/v2/auth/password/reset/",
            {"email": "missing@example.com", "client_type": "mobile"},
            format="json",
        )

        self.assertEqual(existing.status_code, 202)
        self.assertEqual(missing.status_code, 202)
        self.assertEqual(existing.data, missing.data)
