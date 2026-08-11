from datetime import date
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APITestCase
from PIL import Image

from users.models import UserAccount

from .models import (
    Artist,
    ArtistApplication,
    ArtistPayoutAccount,
    Genre,
    PortfolioItem,
    Rate,
)


@override_settings(
    STORAGES={
        "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
        "private": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    }
)
class ArtistV2WorkflowTest(APITestCase):
    def setUp(self):
        self.password = "StrongPassword!123"
        self.applicant = self.create_user("applicant-v2@example.com")
        self.other = self.create_user("other-v2@example.com")
        self.moderator = self.create_user(
            "moderator-v2@example.com",
            role=UserAccount.Role.MODERATOR,
            is_staff=True,
        )
        self.genre = Genre.objects.create(name="Alternative")

    def create_user(self, email, **extra):
        user = UserAccount.objects.create_user(
            email=email,
            password=self.password,
            first_name=email.split("@")[0],
            last_name="Member",
            is_verified=True,
            **extra,
        )
        return user

    def complete_profile(self, user):
        profile = user.profile
        profile.dob = date(1995, 1, 1)
        profile.phone = "+639171234567"
        profile.country = "Philippines"
        profile.province = "Cebu"
        profile.municipality = "Cebu City"
        profile.save()
        profile.refresh_completion()
        return profile

    def application_payload(self):
        return {
            "stage_name": "New Artist",
            "bio": "A complete artist application.",
            "genres": [self.genre.pk],
            "years_experience": 3,
        }

    def image_upload(self, name="image.png", content_type="image/png"):
        output = BytesIO()
        Image.new("RGB", (2, 2), "white").save(output, format="PNG")
        return SimpleUploadedFile(name, output.getvalue(), content_type=content_type)

    def submit_application(self):
        self.complete_profile(self.applicant)
        self.client.force_authenticate(self.applicant)
        response = self.client.post(
            reverse("artists_v2:application"),
            self.application_payload(),
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        return ArtistApplication.objects.get(user=self.applicant)

    def approve_application(self):
        application = self.submit_application()
        self.client.force_authenticate(self.moderator)
        response = self.client.post(
            reverse(
                "artists_v2:moderation-application-decision",
                args=(application.public_id,),
            ),
            {"decision": "approve"},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        return Artist.objects.get(user=self.applicant)

    def test_incomplete_profile_cannot_submit_application(self):
        self.client.force_authenticate(self.applicant)

        response = self.client.post(
            reverse("artists_v2:application"),
            self.application_payload(),
            format="json",
        )

        self.assertEqual(response.status_code, 409)
        self.assertFalse(ArtistApplication.objects.filter(user=self.applicant).exists())

    def test_submission_does_not_elevate_role(self):
        application = self.submit_application()

        self.applicant.refresh_from_db()
        self.assertEqual(application.status, ArtistApplication.Status.UNDER_REVIEW)
        self.assertEqual(self.applicant.role, UserAccount.Role.CLIENT)
        self.assertFalse(Artist.objects.filter(user=self.applicant).exists())

    def test_non_moderator_cannot_list_or_decide_applications(self):
        application = self.submit_application()
        self.client.force_authenticate(self.other)

        list_response = self.client.get(
            reverse("artists_v2:moderation-applications")
        )
        decision_response = self.client.post(
            reverse(
                "artists_v2:moderation-application-decision",
                args=(application.public_id,),
            ),
            {"decision": "approve"},
            format="json",
        )

        self.assertEqual(list_response.status_code, 403)
        self.assertEqual(decision_response.status_code, 403)

    def test_rejection_requires_reason_and_allows_a_new_application(self):
        application = self.submit_application()
        self.client.force_authenticate(self.moderator)
        missing_reason = self.client.post(
            reverse(
                "artists_v2:moderation-application-decision",
                args=(application.public_id,),
            ),
            {"decision": "reject"},
            format="json",
        )
        self.assertEqual(missing_reason.status_code, 400)

        rejected = self.client.post(
            reverse(
                "artists_v2:moderation-application-decision",
                args=(application.public_id,),
            ),
            {"decision": "reject", "reason": "More evidence is required."},
            format="json",
        )
        self.assertEqual(rejected.status_code, 200)

        self.client.force_authenticate(self.applicant)
        second = self.client.post(
            reverse("artists_v2:application"),
            self.application_payload(),
            format="json",
        )
        self.assertEqual(second.status_code, 201, second.data)
        self.assertEqual(ArtistApplication.objects.filter(user=self.applicant).count(), 2)

    def test_approval_creates_artist_portfolio_and_server_controlled_role(self):
        artist = self.approve_application()

        self.applicant.refresh_from_db()
        self.assertEqual(self.applicant.role, UserAccount.Role.ARTIST)
        self.assertEqual(artist.stage_name, "New Artist")
        self.assertTrue(artist.slug)
        self.assertTrue(hasattr(artist, "portfolio"))
        self.assertIn(self.genre, artist.genres.all())

    def test_review_decision_is_idempotency_safe(self):
        artist = self.approve_application()
        application = ArtistApplication.objects.get(user=self.applicant)

        response = self.client.post(
            reverse(
                "artists_v2:moderation-application-decision",
                args=(application.public_id,),
            ),
            {"decision": "approve"},
            format="json",
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(Artist.objects.filter(user=self.applicant).count(), 1)

    def test_payout_setup_requires_password_and_never_returns_account_number(self):
        artist = self.approve_application()
        self.client.force_authenticate(self.applicant)
        path = reverse("artists_v2:payout")
        payload = {
            "current_password": "wrong-password",
            "channel_code": "PH_BDO",
            "account_holder_name": "Applicant Member",
            "account_number": "123456789012",
        }

        denied = self.client.put(path, payload, format="json")
        self.assertEqual(denied.status_code, 400)
        self.assertFalse(ArtistPayoutAccount.objects.filter(user=self.applicant).exists())

        payload["current_password"] = self.password
        response = self.client.put(path, payload, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["account_number_last_four"], "9012")
        self.assertNotIn("account_number", response.data)
        payout = ArtistPayoutAccount.objects.get(user=self.applicant)
        self.assertNotIn(b"123456789012", bytes(payout.encrypted_account_number))
        self.assertEqual(payout.encryption_key_version, 1)
        self.assertEqual(artist.get_account_number(), "123456789012")

    def test_public_filters_reject_invalid_genre_ids(self):
        response = self.client.get(reverse("artists_v2:list"), {"genre": "not-an-id"})

        self.assertEqual(response.status_code, 400)

    def test_portfolio_upload_rejects_spoofed_content_type(self):
        artist = self.approve_application()
        item = PortfolioItem.objects.create(portfolio=artist.portfolio, title="Demo")
        self.client.force_authenticate(self.applicant)
        fake_image = SimpleUploadedFile(
            "fake.png",
            b"this is not a png",
            content_type="image/png",
        )

        response = self.client.post(
            reverse("artists_v2:portfolio-media-upload"),
            {"item_id": item.public_id, "media_type": "image", "file": fake_image},
            format="multipart",
        )

        self.assertEqual(response.status_code, 400)

    def test_portfolio_media_uses_controlled_delivery_and_moderation_state(self):
        artist = self.approve_application()
        item = PortfolioItem.objects.create(portfolio=artist.portfolio, title="Public demo")
        self.client.force_authenticate(self.applicant)
        uploaded = self.client.post(
            reverse("artists_v2:portfolio-media-upload"),
            {"item_id": item.public_id, "media_type": "image", "file": self.image_upload("original-name.png")},
            format="multipart",
        )
        self.assertEqual(uploaded.status_code, 201, uploaded.data)
        media = item.medias.get()
        self.assertEqual(media.scan_status, "clean")
        self.assertTrue(media.file.name.startswith(f"portfolio/{item.public_id}/"))
        self.assertNotIn("original-name", media.file.name)
        self.assertTrue(uploaded.data["file"].startswith("/api/v2/"))

        self.client.force_authenticate(self.other)
        public_download = self.client.get(uploaded.data["file"])
        self.assertEqual(public_download.status_code, 200)
        self.assertEqual(public_download["Cache-Control"], "private, no-store")

        item.moderation_status = PortfolioItem.ModerationStatus.REMOVED
        item.save(update_fields=("moderation_status",))
        self.assertEqual(self.client.get(uploaded.data["file"]).status_code, 404)


    def test_deleting_portfolio_media_removes_its_blob_after_commit(self):
        artist = self.approve_application()
        item = PortfolioItem.objects.create(portfolio=artist.portfolio, title="Disposable")
        self.client.force_authenticate(self.applicant)
        uploaded = self.client.post(
            reverse("artists_v2:portfolio-media-upload"),
            {"item_id": item.public_id, "media_type": "image", "file": self.image_upload()},
            format="multipart",
        )
        media = item.medias.get()
        stored_name = media.file.name
        storage = media.file.storage
        with self.captureOnCommitCallbacks(execute=True):
            deleted = self.client.delete(
                reverse("artists_v2:portfolio-media-delete", args=(media.public_id,))
            )
        self.assertEqual(uploaded.status_code, 201, uploaded.data)
        self.assertEqual(deleted.status_code, 204)
        self.assertFalse(storage.exists(stored_name))

    def test_application_identity_media_is_owner_and_moderator_only(self):
        self.complete_profile(self.applicant)
        self.client.force_authenticate(self.applicant)
        payload = {**self.application_payload(), "front_id": self.image_upload("passport.png")}
        created = self.client.post(reverse("artists_v2:application"), payload, format="multipart")
        self.assertEqual(created.status_code, 201, created.data)
        application = ArtistApplication.objects.get(user=self.applicant)
        media_url = created.data["front_id"]
        self.assertEqual(application.media_scan_status, "clean")
        self.assertNotIn("passport", application.front_id.name)
        self.assertTrue(media_url.startswith("/api/v2/"))
        self.assertEqual(self.client.get(media_url).status_code, 200)

        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get(media_url).status_code, 404)
        self.client.force_authenticate(self.moderator)
        self.assertEqual(self.client.get(media_url).status_code, 200)

    def test_public_artist_response_excludes_application_identity_and_payout_data(self):
        artist = self.approve_application()

        response = self.client.get(reverse("artists_v2:detail", args=(artist.public_id,)))

        self.assertEqual(response.status_code, 200)
        serialized = str(response.data)
        for field in (
            "front_id",
            "back_id",
            "account_number",
            "channel_code",
            self.applicant.email,
        ):
            self.assertNotIn(field, serialized)

    def test_suspended_artist_is_not_publicly_discoverable(self):
        artist = self.approve_application()
        self.applicant.is_suspended = True
        self.applicant.save(update_fields=("is_suspended",))

        response = self.client.get(reverse("artists_v2:detail", args=(artist.public_id,)))

        self.assertEqual(response.status_code, 404)

    def test_rate_and_portfolio_mutations_are_scoped_to_owner(self):
        artist = self.approve_application()
        rate = Rate.objects.create(artist=artist, name="Show", amount="5000.00")
        item = PortfolioItem.objects.create(
            portfolio=artist.portfolio,
            title="Private Draft",
        )
        self.client.force_authenticate(self.other)

        rate_response = self.client.patch(
            reverse("artists_v2:rate-detail", args=(rate.public_id,)),
            {"amount": "1.00"},
            format="json",
        )
        item_response = self.client.patch(
            reverse("artists_v2:portfolio-item-detail", args=(item.public_id,)),
            {"title": "Hijacked"},
            format="json",
        )

        self.assertEqual(rate_response.status_code, 404)
        self.assertEqual(item_response.status_code, 404)
        rate.refresh_from_db()
        item.refresh_from_db()
        self.assertEqual(str(rate.amount), "5000.00")
        self.assertEqual(item.title, "Private Draft")

    def test_rate_amount_must_be_positive(self):
        self.approve_application()
        self.client.force_authenticate(self.applicant)

        response = self.client.post(
            reverse("artists_v2:rates"),
            {"name": "Invalid", "amount": "0.00"},
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_user_cannot_follow_own_artist_profile(self):
        artist = self.approve_application()
        self.client.force_authenticate(self.applicant)

        response = self.client.post(
            reverse("artists_v2:follow", args=(artist.public_id,))
        )

        self.assertEqual(response.status_code, 400)
