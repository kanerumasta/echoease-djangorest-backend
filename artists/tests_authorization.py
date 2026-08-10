from rest_framework.test import APITestCase

from users.models import UserAccount

from .models import Artist, ArtistApplication


class ArtistRoleBoundaryTest(APITestCase):
    def setUp(self):
        self.user = UserAccount.objects.create_user(
            email="applicant@example.com",
            password="StrongPassword!123",
            first_name="Artist",
            last_name="Applicant",
            is_verified=True,
        )
        self.other = UserAccount.objects.create_user(
            email="existing-artist@example.com",
            password="StrongPassword!123",
            first_name="Existing",
            last_name="Artist",
            is_verified=True,
            role=UserAccount.Role.ARTIST,
        )
        self.client.force_authenticate(user=self.user)

    def test_application_stays_under_review_and_does_not_elevate_role(self):
        response = self.client.post(
            "/api/artists/applications/",
            {
                "stage_name": "Pending Artist",
                "bio": "An application awaiting moderation.",
                "genres": [],
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        application = ArtistApplication.objects.get(user=self.user)
        self.assertEqual(application.status, "under_review")
        self.assertFalse(Artist.objects.filter(user=self.user).exists())
        self.user.refresh_from_db()
        self.assertEqual(self.user.role, UserAccount.Role.CLIENT)

    def test_non_staff_user_cannot_list_all_applications(self):
        ArtistApplication.objects.create(user=self.other, stage_name="Private Application")

        response = self.client.get("/api/artists/applications/")

        self.assertEqual(response.status_code, 403)

    def test_duplicate_pending_application_is_rejected(self):
        ArtistApplication.objects.create(user=self.user, stage_name="First Application")

        response = self.client.post(
            "/api/artists/applications/",
            {"stage_name": "Second Application", "genres": []},
            format="json",
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(ArtistApplication.objects.filter(user=self.user).count(), 1)

    def test_user_cannot_modify_another_users_artist_record(self):
        artist = Artist.objects.create(user=self.other, stage_name="Protected Artist")

        response = self.client.patch(
            "/api/artists/",
            {"artist_id": artist.id, "stage_name": "Hijacked"},
            format="json",
        )

        self.assertEqual(response.status_code, 403)
        artist.refresh_from_db()
        self.assertEqual(artist.stage_name, "Protected Artist")
