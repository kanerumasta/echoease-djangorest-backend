from datetime import date, timedelta
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APIClient, APIRequestFactory, APITestCase
from PIL import Image

from .models import Profile, UserAccount
from .serializers import UserAccountSerializer


@override_settings(
    STORAGES={
        "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
        "private": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    }
)
class UserProfileV2APITest(APITestCase):
    def setUp(self):
        self.client = APIClient()
        self.owner = UserAccount.objects.create_user(
            email="owner@example.com",
            password="StrongPassword!123",
            first_name="Profile",
            last_name="Owner",
            is_verified=True,
        )
        self.other = UserAccount.objects.create_user(
            email="other@example.com",
            password="StrongPassword!123",
            first_name="Other",
            last_name="Member",
            is_verified=True,
        )
        self.owner.profile.phone = "+639171234567"
        self.owner.profile.dob = date(1995, 1, 2)
        self.owner.profile.street = "Sensitive Street"
        self.owner.profile.brgy = "Private Barangay"
        self.owner.profile.municipality = "Cebu City"
        self.owner.profile.province = "Cebu"
        self.owner.profile.fb_page = "https://example.com/profile-owner"
        self.owner.profile.save()

    def authenticate_owner(self):
        self.client.force_authenticate(user=self.owner)

    def image_upload(self, name="profile-original.png", content_type="image/png"):
        output = BytesIO()
        Image.new("RGB", (2, 2), "white").save(output, format="PNG")
        return SimpleUploadedFile(name, output.getvalue(), content_type=content_type)

    def test_private_account_shape_excludes_privileged_and_document_fields(self):
        self.authenticate_owner()

        response = self.client.get(reverse("users_v2:me"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["email"], self.owner.email)
        self.assertIn("capabilities", response.data)
        for field in (
            "is_staff",
            "is_superuser",
            "is_suspended",
            "government_id",
            "government_id_back",
            "business_permit",
        ):
            self.assertNotIn(field, response.data)

    def test_account_patch_cannot_elevate_role_or_change_security_state(self):
        self.authenticate_owner()

        response = self.client.patch(
            reverse("users_v2:me"),
            {
                "first_name": "  Updated   Name  ",
                "role": UserAccount.Role.ADMIN,
                "is_staff": True,
                "is_verified": False,
                "email": "attacker@example.com",
                "reputation_score": 999999,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.owner.refresh_from_db()
        self.assertEqual(self.owner.first_name, "Updated Name")
        self.assertEqual(self.owner.role, UserAccount.Role.CLIENT)
        self.assertFalse(self.owner.is_staff)
        self.assertTrue(self.owner.is_verified)
        self.assertEqual(self.owner.email, "owner@example.com")
        self.assertEqual(self.owner.reputation_score, 100)

    def test_account_patch_rejects_blank_name(self):
        self.authenticate_owner()

        response = self.client.patch(
            reverse("users_v2:me"),
            {"first_name": "   "},
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_private_profile_is_owner_only_and_returns_private_fields(self):
        self.authenticate_owner()

        response = self.client.get(reverse("users_v2:my-profile"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["phone"], "+639171234567")
        self.assertEqual(response.data["street"], "Sensitive Street")
        self.client.force_authenticate(user=self.other)
        other_response = self.client.get(reverse("users_v2:my-profile"))
        self.assertNotEqual(other_response.data.get("phone"), self.owner.profile.phone)

    def test_profile_completion_is_server_computed(self):
        self.authenticate_owner()
        self.owner.profile.province = None
        self.owner.profile.municipality = None
        self.owner.profile.is_complete = False
        self.owner.profile.save(
            update_fields=("province", "municipality", "is_complete")
        )

        response = self.client.patch(
            reverse("users_v2:my-profile"),
            {
                "is_complete": True,
                "country": "Philippines",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.owner.profile.refresh_from_db()
        self.assertFalse(self.owner.profile.is_complete)

        response = self.client.patch(
            reverse("users_v2:my-profile"),
            {
                "dob": "1995-01-02",
                "phone": "+639171234567",
                "country": "Philippines",
                "province": "Cebu",
                "municipality": "Cebu City",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["is_complete"])

    def test_profile_rejects_future_birth_date_and_invalid_phone(self):
        self.authenticate_owner()
        future_date = (date.today() + timedelta(days=1)).isoformat()

        response = self.client.patch(
            reverse("users_v2:my-profile"),
            {"dob": future_date, "phone": "not-a-phone"},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("dob", response.data)
        self.assertIn("phone", response.data)

    def test_profile_image_is_decoded_scanned_and_stored_under_an_opaque_name(self):
        self.authenticate_owner()
        invalid = SimpleUploadedFile("fake.png", b"not-an-image", content_type="image/png")
        spoofed = self.client.patch(
            reverse("users_v2:my-profile"),
            {"profile_image": invalid},
            format="multipart",
        )
        self.assertEqual(spoofed.status_code, 400)

        uploaded = self.client.patch(
            reverse("users_v2:my-profile"),
            {"profile_image": self.image_upload()},
            format="multipart",
        )
        self.assertEqual(uploaded.status_code, 200, uploaded.data)
        self.owner.profile.refresh_from_db()
        self.assertTrue(self.owner.profile.profile_image.name.startswith("profiles/"))
        self.assertNotIn("profile-original", self.owner.profile.profile_image.name)

    def test_public_profile_never_exposes_private_identity_or_contact_data(self):
        response = self.client.get(
            reverse("users_v2:public-detail", args=(self.owner.public_id,))
        )

        self.assertEqual(response.status_code, 200)
        serialized = str(response.data)
        for sensitive_value in (
            self.owner.email,
            self.owner.profile.phone,
            "Sensitive Street",
            "Private Barangay",
            "1995-01-02",
        ):
            self.assertNotIn(sensitive_value, serialized)
        self.assertIsNone(response.data["profile"]["location"])
        self.assertIsNone(response.data["profile"]["social_links"])

    def test_location_and_social_links_require_explicit_opt_in(self):
        self.owner.profile.show_location = True
        self.owner.profile.show_social_links = True
        self.owner.profile.save(update_fields=("show_location", "show_social_links"))

        response = self.client.get(
            reverse("users_v2:public-detail", args=(self.owner.public_id,))
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["profile"]["location"]["municipality"], "Cebu City")
        self.assertEqual(
            response.data["profile"]["social_links"]["facebook"],
            self.owner.profile.fb_page,
        )
        self.assertNotIn("street", response.data["profile"]["location"])

    def test_private_or_ineligible_accounts_are_not_publicly_discoverable(self):
        for mutation in (
            lambda: setattr(self.owner.profile, "visibility", Profile.Visibility.PRIVATE),
            lambda: setattr(self.owner, "is_suspended", True),
            lambda: setattr(self.owner, "is_deactivated", True),
            lambda: setattr(self.owner, "is_verified", False),
        ):
            self.owner.profile.visibility = Profile.Visibility.PUBLIC
            self.owner.is_suspended = False
            self.owner.is_deactivated = False
            self.owner.is_verified = True
            mutation()
            self.owner.save()
            self.owner.profile.save()

            response = self.client.get(
                reverse("users_v2:public-detail", args=(self.owner.public_id,))
            )
            self.assertEqual(response.status_code, 404)

    def test_moderation_capability_requires_a_staff_controlled_role(self):
        self.owner.role = UserAccount.Role.MODERATOR
        self.owner.is_staff = False
        self.owner.save(update_fields=("role", "is_staff"))
        self.authenticate_owner()

        response = self.client.get(reverse("users_v2:me"))
        self.assertFalse(response.data["capabilities"]["can_moderate"])

        self.owner.is_staff = True
        self.owner.save(update_fields=("is_staff",))
        response = self.client.get(reverse("users_v2:me"))
        self.assertTrue(response.data["capabilities"]["can_moderate"])

    def test_legacy_nested_serializer_uses_public_allowlist_for_non_owner(self):
        self.owner.government_id = "images/private-government-id.jpg"
        self.owner.business_permit = "images/private-business-permit.jpg"
        self.owner.save(update_fields=("government_id", "business_permit"))
        request = APIRequestFactory().get("/api/users/1")
        request.user = self.other

        data = UserAccountSerializer(
            self.owner,
            context={"request": request},
        ).data

        self.assertNotIn("email", data)
        self.assertNotIn("government_id", data)
        self.assertNotIn("business_permit", data)
        self.assertNotIn("phone", data["profile"])
        self.assertNotIn("dob", data["profile"])
        self.assertNotIn("street", data["profile"])
