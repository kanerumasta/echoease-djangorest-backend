from datetime import date, time, timedelta
from decimal import Decimal
from io import BytesIO
from io import StringIO
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APITestCase
from PIL import Image

from artists.models import Artist, PortfolioItem, Rate
from booking.models import Booking
from payment.models import Payment
from users.models import UserAccount

from .models import AccountModerationAction, ContentReport, Dispute, ReputationEvent


@override_settings(
    STORAGES={
        "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
        "private": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    }
)
class TrustSafetyV2Test(APITestCase):
    password = "StrongPassword!123"

    def setUp(self):
        self.client_user = self.create_user("trust-client@example.com")
        self.other_user = self.create_user("trust-other@example.com")
        self.artist_user = self.create_user(
            "trust-artist@example.com", role=UserAccount.Role.ARTIST
        )
        self.moderator = self.create_user(
            "trust-moderator@example.com",
            role=UserAccount.Role.MODERATOR,
            is_staff=True,
        )
        self.artist = Artist.objects.create(
            user=self.artist_user,
            stage_name="Trust Artist",
            status=Artist.Status.ACTIVE,
        )
        self.rate = Rate.objects.create(
            artist=self.artist,
            name="Performance",
            amount=Decimal("5000.00"),
        )
        self.booking = self.create_booking()

    def create_user(self, email, **extra):
        return UserAccount.objects.create_user(
            email=email,
            password=self.password,
            first_name=email.split("@")[0],
            last_name="Member",
            is_verified=True,
            **extra,
        )

    def image_upload(self, name="proof.png", content_type="image/png"):
        output = BytesIO()
        Image.new("RGB", (2, 2), "white").save(output, format="PNG")
        return SimpleUploadedFile(name, output.getvalue(), content_type=content_type)

    def create_booking(self, **overrides):
        values = {
            "artist": self.artist,
            "client": self.client_user,
            "rate": self.rate,
            "event_name": "Trust Event",
            "event_date": date.today() - timedelta(days=1),
            "start_time": time(10),
            "end_time": time(12),
            "status": Booking.Status.COMPLETED,
            "is_completed": True,
        }
        values.update(overrides)
        return Booking.objects.create(**values)

    def open_dispute(self, user=None, booking=None):
        self.client.force_authenticate(user or self.client_user)
        return self.client.post(
            reverse("trust_v2:disputes"),
            {
                "booking_id": str((booking or self.booking).public_id),
                "reason": Dispute.Reason.PERFORMANCE_QUALITY,
                "description": "The delivered performance did not match our agreement.",
                "opened_by": str(self.other_user.public_id),
                "subject_user": str(self.other_user.public_id),
            },
            format="json",
        )

    def test_dispute_identity_is_derived_and_nonparticipants_are_rejected(self):
        denied = self.open_dispute(user=self.other_user)
        created = self.open_dispute()

        self.assertEqual(denied.status_code, 404)
        self.assertEqual(created.status_code, 201, created.data)
        dispute = Dispute.objects.get()
        self.assertEqual(dispute.opened_by, self.client_user)
        self.assertEqual(dispute.subject_user, self.artist_user)
        self.assertEqual(dispute.dispute_type, Dispute.Party.CLIENT)

    def test_dispute_read_and_cancel_are_participant_scoped(self):
        created = self.open_dispute()
        dispute_id = created.data["public_id"]
        self.client.force_authenticate(self.other_user)
        self.assertEqual(
            self.client.get(reverse("trust_v2:dispute-detail", args=(dispute_id,))).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(reverse("trust_v2:dispute-cancel", args=(dispute_id,))).status_code,
            404,
        )
        self.client.force_authenticate(self.client_user)
        cancelled = self.client.post(reverse("trust_v2:dispute-cancel", args=(dispute_id,)))
        self.assertEqual(cancelled.status_code, 200)
        self.assertEqual(cancelled.data["status"], Dispute.Status.CANCELLED)

    def test_only_one_dispute_per_booking_party(self):
        self.assertEqual(self.open_dispute().status_code, 201)
        self.assertEqual(self.open_dispute().status_code, 409)

    def test_evidence_is_signature_checked_and_private(self):
        dispute_id = self.open_dispute().data["public_id"]
        upload_url = reverse("trust_v2:evidence-upload", args=(dispute_id,))
        invalid = SimpleUploadedFile("fake.png", b"not-an-image", content_type="image/png")
        rejected = self.client.post(
            upload_url,
            {"media_type": "image", "file": invalid},
            format="multipart",
        )
        self.assertEqual(rejected.status_code, 400)

        valid = self.image_upload()
        uploaded = self.client.post(
            upload_url,
            {"media_type": "image", "file": valid},
            format="multipart",
        )
        self.assertEqual(uploaded.status_code, 201, uploaded.data)
        evidence = self.booking.disputes.get().evidences.get()
        self.assertEqual(evidence.scan_status, "clean")
        self.assertTrue(evidence.file.name.startswith("disputes/"))
        self.assertNotIn("proof", evidence.file.name)
        own_download = self.client.get(uploaded.data["download_url"])
        self.assertEqual(own_download.status_code, 200)
        self.assertEqual(own_download["Cache-Control"], "private, no-store")
        self.assertEqual(own_download["X-Content-Type-Options"], "nosniff")
        self.client.force_authenticate(self.other_user)
        self.assertEqual(self.client.get(uploaded.data["download_url"]).status_code, 404)

    def test_quarantined_evidence_is_not_downloadable(self):
        dispute_id = self.open_dispute().data["public_id"]
        dispute = self.booking.disputes.get()
        evidence = dispute.evidences.create(
            uploaded_by=self.client_user,
            media_type="image",
            file=self.image_upload(),
        )
        self.assertEqual(evidence.scan_status, "pending")
        response = self.client.get(
            reverse("trust_v2:evidence-download", args=(dispute_id, evidence.public_id))
        )
        self.assertEqual(response.status_code, 404)

    def test_backfill_scanner_rejects_invalid_quarantined_content(self):
        self.open_dispute()
        dispute = self.booking.disputes.get()
        evidence = dispute.evidences.create(
            uploaded_by=self.client_user,
            media_type="image",
            file=SimpleUploadedFile("spoof.png", b"not-an-image", content_type="image/png"),
        )
        call_command("scan_pending_media", limit=10, stdout=StringIO(), stderr=StringIO())
        evidence.refresh_from_db()
        self.assertEqual(evidence.scan_status, "rejected")

    def test_reviews_require_client_completed_booking_and_are_immutable(self):
        url = reverse("trust_v2:review-create")
        payload = {
            "booking_id": str(self.booking.public_id),
            "rating": 5,
            "feedback": "A great and professional performance.",
            "client": str(self.other_user.public_id),
        }
        self.client.force_authenticate(self.other_user)
        self.assertEqual(self.client.post(url, payload, format="json").status_code, 404)
        self.client.force_authenticate(self.client_user)
        created = self.client.post(url, payload, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        self.assertNotIn(self.client_user.email, str(created.data))
        self.assertEqual(self.client.post(url, payload, format="json").status_code, 409)

    def test_active_dispute_blocks_review(self):
        self.open_dispute()
        self.client.force_authenticate(self.client_user)
        response = self.client.post(
            reverse("trust_v2:review-create"),
            {"booking_id": str(self.booking.public_id), "rating": 1},
            format="json",
        )
        self.assertEqual(response.status_code, 409)

    def test_moderator_penalty_is_a_single_audited_event(self):
        dispute_id = self.open_dispute().data["public_id"]
        url = reverse("trust_v2:moderation-dispute-resolve", args=(dispute_id,))
        payload = {
            "resolution_code": Dispute.Resolution.REPUTATION_PENALTY,
            "resolution": "Evidence confirmed a material breach of the booking agreement.",
            "penalty_points": 10,
        }
        self.client.force_authenticate(self.other_user)
        self.assertEqual(self.client.post(url, payload, format="json").status_code, 403)
        self.client.force_authenticate(self.moderator)
        resolved = self.client.post(url, payload, format="json")
        replay = self.client.post(url, payload, format="json")

        self.artist_user.refresh_from_db()
        self.assertEqual(resolved.status_code, 200, resolved.data)
        self.assertEqual(replay.status_code, 409)
        self.assertEqual(self.artist_user.reputation_score, 90)
        self.assertEqual(ReputationEvent.objects.count(), 1)

    @patch("payment.services.refund_payment")
    def test_refund_resolution_uses_financial_command(self, provider):
        provider.return_value.id = "trust-refund-1"
        payment = Payment.objects.create(
            user=self.client_user,
            booking=self.booking,
            payment_type=Payment.Type.DOWNPAYMENT,
            payment_status=Payment.Status.PAID,
            payment_id="trust-invoice-1",
            amount=Decimal("1000.00"),
            net_amount=Decimal("980.00"),
        )
        dispute_id = self.open_dispute().data["public_id"]
        self.client.force_authenticate(self.moderator)
        response = self.client.post(
            reverse("trust_v2:moderation-dispute-resolve", args=(dispute_id,)),
            {
                "resolution_code": Dispute.Resolution.PARTIAL_REFUND,
                "resolution": "A partial refund was approved based on the supplied evidence.",
                "payment_id": str(payment.public_id),
                "refund_amount": "200.00",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIsNotNone(response.data["refund_id"])
        provider.assert_called_once()

    def test_content_reports_are_audited_and_cannot_be_self_reported(self):
        item = PortfolioItem.objects.create(
            portfolio=self.artist.portfolio,
            title="Reported work",
        )
        url = reverse("trust_v2:report-create")
        payload = {"item_id": str(item.public_id), "reason": "spam"}
        self.client.force_authenticate(self.artist_user)
        self.assertEqual(self.client.post(url, payload, format="json").status_code, 409)
        self.client.force_authenticate(self.other_user)
        created = self.client.post(url, payload, format="json")
        duplicate = self.client.post(url, payload, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        self.assertEqual(duplicate.status_code, 409)
        item.refresh_from_db()
        self.assertEqual(item.moderation_status, PortfolioItem.ModerationStatus.UNDER_REVIEW)

        self.client.force_authenticate(self.moderator)
        decision = self.client.post(
            reverse("trust_v2:moderation-report-decision", args=(created.data["public_id"],)),
            {"decision": "remove", "note": "The content violated the anti-spam policy."},
            format="json",
        )
        item.refresh_from_db()
        self.assertEqual(decision.status_code, 200, decision.data)
        self.assertEqual(item.moderation_status, PortfolioItem.ModerationStatus.REMOVED)
        self.assertEqual(ContentReport.objects.get().status, ContentReport.Status.ACTIONED)

    def test_account_moderation_requires_privilege_and_is_idempotent(self):
        url = reverse(
            "trust_v2:moderation-account-action",
            args=(self.other_user.public_id,),
        )
        payload = {
            "action": AccountModerationAction.Action.WARNING,
            "reason": "A verified policy violation requires a formal warning.",
        }
        self.client.force_authenticate(self.client_user)
        self.assertEqual(self.client.post(url, payload, format="json").status_code, 403)
        self.client.force_authenticate(self.moderator)
        first = self.client.post(
            url,
            payload,
            format="json",
            HTTP_IDEMPOTENCY_KEY="warning-command-1",
        )
        replay = self.client.post(
            url,
            payload,
            format="json",
            HTTP_IDEMPOTENCY_KEY="warning-command-1",
        )

        self.other_user.refresh_from_db()
        self.assertEqual(first.status_code, 201, first.data)
        self.assertEqual(replay.status_code, 201, replay.data)
        self.assertEqual(self.other_user.warnings, 1)
        self.assertEqual(AccountModerationAction.objects.count(), 1)
