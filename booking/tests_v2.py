from datetime import date, time, timedelta
from decimal import Decimal

from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from artists.models import Artist, Rate
from payment.models import Payment
from schedule.models import Availability
from schedule.services import day_number
from users.models import UserAccount

from .models import Booking
from .tasks import expire_bookings


class BookingV2WorkflowTest(APITestCase):
    def setUp(self):
        self.password = "StrongPassword!123"
        self.artist_user = self.create_user(
            "booking-artist@example.com",
            role=UserAccount.Role.ARTIST,
        )
        self.client_user = self.create_user("booking-client@example.com")
        self.other_client = self.create_user("booking-other@example.com")
        self.artist = Artist.objects.create(
            user=self.artist_user,
            stage_name="Booking Artist",
        )
        self.rate = Rate.objects.create(
            artist=self.artist,
            name="Live performance",
            description="Two-hour performance",
            amount=Decimal("5000.00"),
        )
        self.target_date = date.today() + timedelta(days=14)
        self.artist.schedule_policy.minimum_notice_hours = 0
        self.artist.schedule_policy.buffer_minutes = 0
        self.artist.schedule_policy.save()
        Availability.objects.create(
            artist=self.artist,
            day_of_week=day_number(self.target_date),
            start_time=time(9),
            end_time=time(18),
        )

    def create_user(self, email, **extra):
        return UserAccount.objects.create_user(
            email=email,
            password=self.password,
            first_name=email.split("@")[0],
            last_name="Member",
            is_verified=True,
            **extra,
        )

    def payload(self, **overrides):
        payload = {
            "artist_id": self.artist.public_id,
            "rate_id": self.rate.public_id,
            "event_name": "Startup Launch",
            "event_date": self.target_date,
            "start_time": "10:00",
            "end_time": "12:00",
            "venue": "Launch Hall",
            "province": "Cebu",
            "municipality": "Cebu City",
        }
        payload.update(overrides)
        return payload

    def create_booking(self, user=None, **overrides):
        self.client.force_authenticate(user or self.client_user)
        response = self.client.post(
            reverse("booking_v2:list-create"),
            self.payload(**overrides),
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        return Booking.objects.get(public_id=response.data["public_id"])

    def test_creation_snapshots_price_and_uses_unguessable_identifiers(self):
        booking = self.create_booking()
        self.rate.amount = Decimal("9000.00")
        self.rate.name = "Changed rate"
        self.rate.save()
        booking.status = Booking.Status.AWAITING_DOWNPAYMENT
        booking.save(update_fields=("status", "updated_at"))
        booking.refresh_from_db()

        self.assertEqual(booking.amount, Decimal("5000.00"))
        self.assertEqual(booking.rate_name_snapshot, "Live performance")
        self.assertTrue(booking.public_id)
        self.assertTrue(booking.booking_reference.startswith("EE-"))
        self.assertNotEqual(booking.booking_reference, f"BKG{booking.pk:06d}")

    def test_booking_outside_availability_is_rejected(self):
        self.client.force_authenticate(self.client_user)

        response = self.client.post(
            reverse("booking_v2:list-create"),
            self.payload(start_time="19:00", end_time="20:00"),
            format="json",
        )

        self.assertEqual(response.status_code, 409)
        self.assertFalse(Booking.objects.exists())

    def test_overlapping_booking_is_rejected_but_adjacent_booking_is_allowed(self):
        self.create_booking()
        self.client.force_authenticate(self.other_client)

        overlap = self.client.post(
            reverse("booking_v2:list-create"),
            self.payload(start_time="11:00", end_time="13:00"),
            format="json",
        )
        adjacent = self.client.post(
            reverse("booking_v2:list-create"),
            self.payload(start_time="12:00", end_time="14:00"),
            format="json",
        )

        self.assertEqual(overlap.status_code, 409)
        self.assertEqual(adjacent.status_code, 201, adjacent.data)

    def test_rate_must_belong_to_selected_artist(self):
        other_artist_user = self.create_user(
            "second-booking-artist@example.com",
            role=UserAccount.Role.ARTIST,
        )
        other_artist = Artist.objects.create(user=other_artist_user, stage_name="Second")
        other_rate = Rate.objects.create(
            artist=other_artist,
            name="Other",
            amount=Decimal("100.00"),
        )
        self.client.force_authenticate(self.client_user)

        response = self.client.post(
            reverse("booking_v2:list-create"),
            self.payload(rate_id=other_rate.public_id),
            format="json",
        )

        self.assertEqual(response.status_code, 404)

    def test_artist_cannot_book_self(self):
        self.client.force_authenticate(self.artist_user)

        response = self.client.post(
            reverse("booking_v2:list-create"),
            self.payload(),
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_only_artist_can_accept_and_transition_is_idempotency_safe(self):
        booking = self.create_booking()
        path = reverse("booking_v2:decision", args=(booking.public_id,))
        self.client.force_authenticate(self.client_user)
        denied = self.client.post(path, {"decision": "accept"}, format="json")
        self.assertEqual(denied.status_code, 404)

        self.client.force_authenticate(self.artist_user)
        accepted = self.client.post(path, {"decision": "accept"}, format="json")
        repeated = self.client.post(path, {"decision": "accept"}, format="json")

        self.assertEqual(accepted.status_code, 200, accepted.data)
        self.assertEqual(accepted.data["status"], Booking.Status.AWAITING_DOWNPAYMENT)
        self.assertEqual(repeated.status_code, 409)

    def test_rejection_requires_reason(self):
        booking = self.create_booking()
        self.client.force_authenticate(self.artist_user)

        response = self.client.post(
            reverse("booking_v2:decision", args=(booking.public_id,)),
            {"decision": "reject"},
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_detail_and_cancellation_are_participant_scoped(self):
        booking = self.create_booking()
        detail_path = reverse("booking_v2:detail", args=(booking.public_id,))
        cancel_path = reverse("booking_v2:cancel", args=(booking.public_id,))
        self.client.force_authenticate(self.other_client)

        self.assertEqual(self.client.get(detail_path).status_code, 404)
        self.assertEqual(
            self.client.post(cancel_path, {"reason": "Attack"}, format="json").status_code,
            404,
        )

        self.client.force_authenticate(self.client_user)
        cancelled = self.client.post(
            cancel_path,
            {"reason": "Plans changed"},
            format="json",
        )
        self.assertEqual(cancelled.status_code, 200, cancelled.data)
        self.assertEqual(cancelled.data["status"], Booking.Status.CANCELLED)

    def test_paid_booking_requires_financial_cancellation_workflow(self):
        booking = self.create_booking()
        booking.status = Booking.Status.APPROVED
        booking.save(update_fields=("status", "updated_at"))
        Payment.objects.create(
            user=self.client_user,
            booking=booking,
            payment_status="paid",
            amount=Decimal("1000.00"),
            net_amount=Decimal("980.00"),
            payment_type="downpayment",
        )
        self.client.force_authenticate(self.client_user)

        response = self.client.post(
            reverse("booking_v2:cancel", args=(booking.public_id,)),
            {"reason": "Cancel after paying"},
            format="json",
        )

        self.assertEqual(response.status_code, 409)
        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.Status.APPROVED)

    def test_booking_response_does_not_expose_party_email(self):
        booking = self.create_booking()
        self.client.force_authenticate(self.client_user)

        response = self.client.get(reverse("booking_v2:detail", args=(booking.public_id,)))

        self.assertEqual(response.status_code, 200)
        self.assertNotIn(self.client_user.email, str(response.data))
        self.assertNotIn(self.artist_user.email, str(response.data))

    def test_expiration_task_uses_explicit_deadline_and_state_transition(self):
        booking = self.create_booking()
        booking.expires_at = timezone.now() - timedelta(minutes=1)
        booking.save(update_fields=("expires_at", "updated_at"))

        expire_bookings()

        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.Status.EXPIRED)
        self.assertTrue(booking.is_expired)

    def test_other_user_cannot_create_payment_invoice_for_booking(self):
        booking = self.create_booking()
        booking.status = Booking.Status.AWAITING_DOWNPAYMENT
        booking.save(update_fields=("status", "updated_at"))
        self.client.force_authenticate(self.other_client)

        response = self.client.post(
            "/api/payments/create-invoice",
            {
                "booking_id": booking.pk,
                "payment_type": "downpayment",
                "redirect_url": "http://localhost:3000/return",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 403)

    def test_payment_invoice_rejects_untrusted_redirect_origin(self):
        booking = self.create_booking()
        booking.status = Booking.Status.AWAITING_DOWNPAYMENT
        booking.save(update_fields=("status", "updated_at"))
        self.client.force_authenticate(self.client_user)

        response = self.client.post(
            "/api/payments/create-invoice",
            {
                "booking_id": booking.pk,
                "payment_type": "downpayment",
                "redirect_url": "https://attacker.example/return",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)


class LegacyBookingAuthorizationTest(APITestCase):
    def setUp(self):
        self.artist_user = UserAccount.objects.create_user(
            email="legacy-booking-artist@example.com",
            password="StrongPassword!123",
            first_name="Legacy",
            last_name="Artist",
            role=UserAccount.Role.ARTIST,
            is_verified=True,
        )
        self.client_user = UserAccount.objects.create_user(
            email="legacy-booking-client@example.com",
            password="StrongPassword!123",
            first_name="Legacy",
            last_name="Client",
            is_verified=True,
        )
        self.attacker = UserAccount.objects.create_user(
            email="legacy-booking-attacker@example.com",
            password="StrongPassword!123",
            first_name="Legacy",
            last_name="Attacker",
            is_verified=True,
        )
        self.artist = Artist.objects.create(user=self.artist_user, stage_name="Legacy")
        self.rate = Rate.objects.create(
            artist=self.artist,
            name="Legacy rate",
            amount=Decimal("1000.00"),
        )
        self.booking = Booking.objects.create(
            artist=self.artist,
            client=self.client_user,
            rate=self.rate,
            event_name="Legacy event",
            event_date=date.today() + timedelta(days=10),
            start_time=time(10),
            end_time=time(12),
        )

    def test_non_artist_cannot_accept_or_reject_legacy_booking(self):
        self.client.force_authenticate(self.attacker)

        accepted = self.client.patch(f"/api/bookings/{self.booking.pk}/confirm")
        rejected = self.client.patch(
            f"/api/bookings/{self.booking.pk}/reject",
            {"reason": "Malicious"},
            format="json",
        )

        self.assertEqual(accepted.status_code, 404)
        self.assertEqual(rejected.status_code, 404)
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.status, Booking.Status.PENDING)
