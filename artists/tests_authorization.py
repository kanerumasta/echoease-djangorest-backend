from rest_framework.test import APITestCase

from users.models import UserAccount

from .models import Artist, ArtistApplication, ConnectionRequest, PortfolioItem, Rate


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

    def test_legacy_portfolio_and_rate_mutations_require_ownership(self):
        artist = Artist.objects.create(user=self.other, stage_name="Protected Artist")
        item = PortfolioItem.objects.create(portfolio=artist.portfolio, title="Protected Item")
        rate = Rate.objects.create(artist=artist, name="Protected Rate", amount="500.00")

        item_response = self.client.put(
            f"/api/artists/portfolio-item/{item.id}",
            {"title": "Hijacked"},
            format="json",
        )
        rate_response = self.client.patch(
            "/api/artists/rates",
            {"id": rate.id, "amount": "1.00"},
            format="json",
        )

        self.assertEqual(item_response.status_code, 403)
        self.assertEqual(rate_response.status_code, 403)
        item.refresh_from_db()
        rate.refresh_from_db()
        self.assertEqual(item.title, "Protected Item")
        self.assertEqual(str(rate.amount), "500.00")

    def test_legacy_portfolio_creation_ignores_caller_supplied_owner(self):
        self.user.role = UserAccount.Role.ARTIST
        self.user.save(update_fields=("role",))
        own_artist = Artist.objects.create(user=self.user, stage_name="Own Artist")
        other_artist = Artist.objects.create(user=self.other, stage_name="Other Artist")

        response = self.client.post(
            "/api/artists/portfolio-item",
            {
                "title": "Owned Item",
                "portfolio": other_artist.portfolio.id,
                "reported": True,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201, response.data)
        item = PortfolioItem.objects.get(title="Owned Item")
        self.assertEqual(item.portfolio, own_artist.portfolio)
        self.assertFalse(item.reported)

    def test_only_connection_receiver_can_accept_legacy_request(self):
        current_artist = Artist.objects.create(user=self.user, stage_name="Current Artist")
        other_artist = Artist.objects.create(user=self.other, stage_name="Other Artist")
        receiver_user = UserAccount.objects.create_user(
            email="receiver@example.com",
            password="StrongPassword!123",
            first_name="Connection",
            last_name="Receiver",
            is_verified=True,
            role=UserAccount.Role.ARTIST,
        )
        receiver = Artist.objects.create(user=receiver_user, stage_name="Receiver")
        connection = ConnectionRequest.objects.create(
            sender=other_artist,
            receiver=receiver,
        )

        response = self.client.patch(
            "/api/artists/connection-requests",
            {"request_id": connection.id, "action": "accept"},
            format="json",
        )

        self.assertEqual(response.status_code, 403)
        connection.refresh_from_db()
        self.assertEqual(connection.status, "pending")
        self.assertNotIn(receiver, current_artist.connections.all())
