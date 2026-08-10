from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from artists.models import Artist, Rate
from booking.models import Booking
from users.models import UserAccount

from .models import Availability, SchedulePolicy, UnavailableDate
from .services import day_number, resolved_windows_for_date


class ScheduleV2Test(APITestCase):
    def setUp(self):
        self.password = "StrongPassword!123"
        self.owner = self.create_user("schedule-owner@example.com", role="artist")
        self.other_owner = self.create_user("other-artist@example.com", role="artist")
        self.client_user = self.create_user("schedule-client@example.com")
        self.artist = Artist.objects.create(user=self.owner, stage_name="Schedule Owner")
        self.other_artist = Artist.objects.create(
            user=self.other_owner,
            stage_name="Other Artist",
        )
        self.rate = Rate.objects.create(
            artist=self.artist,
            name="Performance",
            amount=Decimal("5000.00"),
        )
        self.target_date = date.today() + timedelta(days=14)

    def create_user(self, email, **extra):
        return UserAccount.objects.create_user(
            email=email,
            password=self.password,
            first_name="Schedule",
            last_name="Member",
            is_verified=True,
            **extra,
        )

    def create_window(self, start="09:00", end="17:00"):
        self.client.force_authenticate(self.owner)
        response = self.client.post(
            reverse("schedule_v2:availability"),
            {
                "artist": self.other_artist.pk,
                "day_of_week": day_number(self.target_date),
                "start_time": start,
                "end_time": end,
                "is_enabled": True,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        return Availability.objects.get(public_id=response.data["public_id"])

    def test_artist_payload_cannot_create_rules_for_another_artist(self):
        window = self.create_window()

        self.assertEqual(window.artist, self.artist)
        self.assertFalse(self.other_artist.availabilities.exists())

    def test_overlapping_weekly_windows_are_rejected(self):
        self.create_window("09:00", "13:00")
        self.client.force_authenticate(self.owner)

        response = self.client.post(
            reverse("schedule_v2:availability"),
            {
                "day_of_week": day_number(self.target_date),
                "start_time": "12:00",
                "end_time": "15:00",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_schedule_mutations_are_scoped_to_owner(self):
        window = self.create_window()
        self.client.force_authenticate(self.other_owner)

        changed = self.client.patch(
            reverse("schedule_v2:availability-detail", args=(window.public_id,)),
            {"start_time": "01:00"},
            format="json",
        )
        deleted = self.client.delete(
            reverse("schedule_v2:availability-detail", args=(window.public_id,))
        )

        self.assertEqual(changed.status_code, 404)
        self.assertEqual(deleted.status_code, 404)
        window.refresh_from_db()
        self.assertEqual(window.start_time, time(9))

    def test_invalid_policy_timezone_is_rejected(self):
        self.client.force_authenticate(self.owner)

        response = self.client.patch(
            reverse("schedule_v2:policy"),
            {"timezone": "Mars/Olympus"},
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_public_calendar_subtracts_booking_and_buffer_without_leaking_booking(self):
        self.create_window()
        policy = self.artist.schedule_policy
        policy.minimum_notice_hours = 0
        policy.buffer_minutes = 30
        policy.save()
        Booking.objects.create(
            artist=self.artist,
            client=self.client_user,
            rate=self.rate,
            event_name="Private Event",
            event_date=self.target_date,
            start_time=time(12),
            end_time=time(14),
            status="approved",
        )

        response = self.client.get(
            reverse("schedule_v2:calendar", args=(self.artist.public_id,)),
            {"from": self.target_date.isoformat(), "days": 1},
        )

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(
            response.data["days"][0]["windows"],
            [
                {"start_time": "09:00:00", "end_time": "11:30:00"},
                {"start_time": "14:30:00", "end_time": "17:00:00"},
            ],
        )
        self.assertNotIn("Private Event", str(response.data))

    def test_cancelled_booking_does_not_block_calendar(self):
        self.create_window()
        self.artist.schedule_policy.minimum_notice_hours = 0
        self.artist.schedule_policy.save()
        Booking.objects.create(
            artist=self.artist,
            client=self.client_user,
            rate=self.rate,
            event_name="Cancelled Event",
            event_date=self.target_date,
            start_time=time(12),
            end_time=time(14),
            status="cancelled",
        )

        windows = resolved_windows_for_date(self.artist, self.target_date)

        self.assertEqual(windows, [{"start_time": time(9), "end_time": time(17)}])

    def test_unavailable_date_overrides_weekly_windows_and_reason_is_private(self):
        self.create_window()
        self.client.force_authenticate(self.owner)
        blocked = self.client.post(
            reverse("schedule_v2:unavailable-dates"),
            {"date": self.target_date, "reason": "Private family matter"},
            format="json",
        )
        self.assertEqual(blocked.status_code, 201, blocked.data)

        calendar = self.client.get(
            reverse("schedule_v2:calendar", args=(self.artist.public_id,)),
            {"from": self.target_date, "days": 1},
        )

        self.assertEqual(calendar.status_code, 200)
        self.assertEqual(calendar.data["days"][0]["windows"], [])
        self.assertNotIn("Private family matter", str(calendar.data))

        duplicate = self.client.post(
            reverse("schedule_v2:unavailable-dates"),
            {"date": self.target_date, "reason": "Duplicate"},
            format="json",
        )
        self.assertEqual(duplicate.status_code, 409)

    def test_inactive_artist_calendar_is_not_public(self):
        self.artist.status = Artist.Status.INACTIVE
        self.artist.save(update_fields=("status",))

        response = self.client.get(
            reverse("schedule_v2:calendar", args=(self.artist.public_id,)),
            {"from": self.target_date, "days": 1},
        )

        self.assertEqual(response.status_code, 404)

    def test_calendar_range_is_bounded(self):
        response = self.client.get(
            reverse("schedule_v2:calendar", args=(self.artist.public_id,)),
            {"from": self.target_date, "days": 32},
        )

        self.assertEqual(response.status_code, 400)

        overflow = self.client.get(
            reverse("schedule_v2:calendar", args=(self.artist.public_id,)),
            {"from": "9999-12-31", "days": 2},
        )
        self.assertEqual(overflow.status_code, 400)

    def test_minimum_notice_trims_a_window(self):
        target = date(2026, 8, 11)
        Availability.objects.create(
            artist=self.artist,
            day_of_week=day_number(target),
            start_time=time(9),
            end_time=time(17),
        )
        policy = self.artist.schedule_policy
        policy.minimum_notice_hours = 2
        policy.save()
        simulated_now = datetime(2026, 8, 11, 10, tzinfo=ZoneInfo(policy.timezone))

        windows = resolved_windows_for_date(
            self.artist,
            target,
            now=simulated_now,
        )

        self.assertEqual(windows, [{"start_time": time(12), "end_time": time(17)}])


class LegacyScheduleAuthorizationTest(APITestCase):
    def setUp(self):
        self.owner = UserAccount.objects.create_user(
            email="legacy-schedule@example.com",
            password="StrongPassword!123",
            first_name="Legacy",
            last_name="Artist",
            role=UserAccount.Role.ARTIST,
            is_verified=True,
        )
        self.other = UserAccount.objects.create_user(
            email="legacy-other@example.com",
            password="StrongPassword!123",
            first_name="Other",
            last_name="Artist",
            role=UserAccount.Role.ARTIST,
            is_verified=True,
        )
        self.artist = Artist.objects.create(user=self.owner, stage_name="Legacy")
        self.other_artist = Artist.objects.create(user=self.other, stage_name="Other")

    def test_legacy_create_ignores_spoofed_artist_and_delete_requires_owner(self):
        self.client.force_authenticate(self.owner)
        created = self.client.post(
            "/api/schedule/availabilities",
            {
                "artist": self.other_artist.pk,
                "day_of_week": 1,
                "start_time": "09:00",
                "end_time": "12:00",
            },
            format="json",
        )
        self.assertEqual(created.status_code, 200, created.data)
        window = Availability.objects.get()
        self.assertEqual(window.artist, self.artist)

        self.client.force_authenticate(self.other)
        denied = self.client.delete(f"/api/schedule/availabilities/{window.pk}")

        self.assertEqual(denied.status_code, 404)
        self.assertTrue(Availability.objects.filter(pk=window.pk).exists())
