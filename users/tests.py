from django.test import TestCase
from unittest.mock import patch
from rest_framework.test import APIRequestFactory
from rest_framework.test import APIClient
from .models import UserAccount, Profile
from .serializers import UserAccountSerializer

class UserAccountModelTest(TestCase):
    def setUp(self):
        # Create a user explicitly
        self.user = UserAccount.objects.create_user(
            email="testuser@example.com",
            password="password123",
            first_name="Test",
            last_name="User",
            role="client",
        )

    def test_user_creation(self):
        self.assertEqual(self.user.email, "testuser@example.com")
        self.assertTrue(self.user.check_password("password123"))
        self.assertEqual(self.user.full_name, "Test User")

    def test_user_roles(self):
        self.assertTrue(self.user.is_client)
        self.assertFalse(self.user.is_artist)

    def test_decrease_reputation(self):
        initial_score = self.user.reputation_score
        self.user.decrease_reputation(20)
        self.assertEqual(self.user.reputation_score, max(initial_score - 20, 0))

    def test_increase_reputation(self):
        initial_score = self.user.reputation_score
        self.user.increase_reputation(10)
        self.assertEqual(self.user.reputation_score, min(initial_score + 10, 100))

    def test_suspend_user(self):
        self.user.suspend()
        self.assertTrue(self.user.is_suspended)

    def test_create_superuser(self):
        admin = UserAccount.objects.create_superuser(
            email="admin@example.com", password="adminpassword", first_name="Admin", last_name="User"
        )
        self.assertTrue(admin.is_superuser)
        self.assertTrue(admin.is_staff)
        self.assertEqual(admin.role, "admin")


class ProfileModelTest(TestCase):
    def setUp(self):
        # Create a user explicitly
        self.user = UserAccount.objects.create_user(
            email="profileuser@example.com",
            password="password123",
            first_name="Profile",
            last_name="User",
        )

        # Ensure no profile exists already for this user (clear the signal)
        Profile.objects.filter(user=self.user).delete()

        # Create a profile explicitly for the test
        self.profile = Profile.objects.create(user=self.user, gender="Male", country="Philippines")

    def test_profile_creation(self):
        self.assertEqual(self.profile.user, self.user)
        self.assertEqual(self.profile.gender, "Male")
        self.assertEqual(self.profile.country, "Philippines")
        self.assertEqual(str(self.profile), f"P-{self.user}")

    def test_profile_is_complete(self):
        self.assertFalse(self.profile.is_complete)
        self.profile.is_complete = True
        self.profile.save()
        self.assertTrue(self.profile.is_complete)


class UserAccountSerializerSecurityTest(TestCase):
    def setUp(self):
        self.user = UserAccount.objects.create_user(
            email="member@example.com",
            password="StrongPassword!123",
            first_name="Regular",
            last_name="Member",
        )

    def test_onboarding_cannot_modify_privileged_account_fields(self):
        request = APIRequestFactory().patch("/api/role-pick")
        request.user = self.user
        serializer = UserAccountSerializer(
            self.user,
            data={
                "category": "event_organizer",
                "is_staff": True,
                "is_verified": True,
                "is_active": False,
                "is_deactivated": True,
                "role": "admin",
                "reputation_score": 999999,
            },
            partial=True,
            context={"request": request},
        )

        self.assertTrue(serializer.is_valid(), serializer.errors)
        serializer.save()
        self.user.refresh_from_db()

        self.assertEqual(self.user.category, "event_organizer")
        self.assertFalse(self.user.is_staff)
        self.assertFalse(self.user.is_verified)
        self.assertTrue(self.user.is_active)
        self.assertFalse(self.user.is_deactivated)
        self.assertEqual(self.user.role, "client")
        self.assertEqual(self.user.reputation_score, 100)


class AuthenticationSecurityTest(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.password = "StrongPassword!123"
        self.user = UserAccount.objects.create_user(
            email="login@example.com",
            password=self.password,
            first_name="Login",
            last_name="Member",
        )

    def test_login_sets_http_only_auth_cookies(self):
        response = self.client.post(
            "/api/jwt/create/",
            {"email": self.user.email, "password": self.password},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.cookies["access"]["httponly"])
        self.assertTrue(response.cookies["refresh"]["httponly"])
        self.assertEqual(response.cookies["access"]["samesite"], "Lax")

    def test_suspended_user_cannot_login(self):
        self.user.is_suspended = True
        self.user.save(update_fields=["is_suspended"])

        response = self.client.post(
            "/api/jwt/create/",
            {"email": self.user.email, "password": self.password},
            format="json",
        )

        self.assertEqual(response.status_code, 401)
        self.assertNotIn("access", response.cookies)

    def test_refresh_rotates_refresh_cookie(self):
        login_response = self.client.post(
            "/api/jwt/create/",
            {"email": self.user.email, "password": self.password},
            format="json",
        )
        old_refresh = login_response.cookies["refresh"].value
        self.client.cookies["refresh"] = old_refresh

        response = self.client.post("/api/jwt/refresh/", {}, format="json")

        self.assertEqual(response.status_code, 200)
        self.assertIn("access", response.cookies)
        self.assertIn("refresh", response.cookies)
        self.assertNotEqual(response.cookies["refresh"].value, old_refresh)

    def test_logout_clears_auth_cookies(self):
        login_response = self.client.post(
            "/api/jwt/create/",
            {"email": self.user.email, "password": self.password},
            format="json",
        )
        self.client.cookies["access"] = login_response.cookies["access"].value
        self.client.cookies["refresh"] = login_response.cookies["refresh"].value

        response = self.client.post("/api/logout/", {}, format="json")

        self.assertEqual(response.status_code, 204)
        self.assertEqual(response.cookies["access"].value, "")
        self.assertEqual(response.cookies["refresh"].value, "")

    def test_change_password_rejects_common_password(self):
        self.client.force_authenticate(self.user)

        response = self.client.post(
            "/api/change-password",
            {"old_password": self.password, "new_password": "password123"},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("new_password", response.data)
