from django.test import TestCase, override_settings
from django.contrib.auth import get_user_model
from booking.models import Booking
from artists.models import Artist, Rate
from payment.models import Payment, Refund
from decimal import Decimal
from django.utils import timezone
from datetime import timedelta,date

USER = get_user_model()

class PaymentRefundTestCase(TestCase):
    def setUp(self):
        # Create artist and client users
        self.client_user = USER.objects.create_user(email="aasdfas@gmail.com", password="asdfas", first_name="Long", last_name="Mejia")
        self.artist_user = USER.objects.create_user(email="artistuser@gmail.com", password="testpassword", first_name="John", last_name="Cena")


        # Create Artist and Rate for Booking
        self.artist = Artist.objects.create(user=self.artist_user, stage_name="Artist Name")
        self.rate = Rate.objects.create(artist=self.artist, name="Test Rate", amount=100.00)

        # Create a Booking
        start_time = timezone.now() + timedelta(days=1)
        end_time = start_time + timedelta(hours=2)
        self.booking = Booking.objects.create(
            artist=self.artist,
            client=self.client_user,
            rate=self.rate,
            amount=self.rate.amount,
            start_time=start_time,
            end_time=end_time,
            event_date=date.today()  # Ensure event_date is set properly
        )

        # Create a Payment for the Booking
        self.payment = Payment.objects.create(
            user=self.client_user,
            title="Test Payment",
            payment_reference="REF12345",
            payment_status="completed",
            booking=self.booking,
            amount=Decimal("100.00"),
            net_amount=Decimal("95.00"),
            payment_type="final_payment",
        )

    def test_create_payment(self):
        self.assertEqual(self.payment.booking, self.booking)
        self.assertEqual(self.payment.amount, Decimal("100.00"))
        self.assertEqual(self.payment.payment_status, "completed")

    def test_create_refund(self):
        # Create a refund
        refund = Refund.objects.create(
            payment=self.payment,
            refund_id="REFUND12345",
            amount=Decimal("50.00"),
            reason="Overpayment",
        )

        self.assertEqual(refund.payment, self.payment)
        self.assertEqual(refund.amount, Decimal("50.00"))
        self.assertEqual(refund.reason, "Overpayment")


@override_settings(XENDIT_WEBHOOK_TOKEN="expected-callback-token")
class XenditWebhookSecurityTest(TestCase):
    endpoint = "/api/payments/invoice_webhook"

    def test_missing_or_invalid_callback_token_is_rejected(self):
        missing = self.client.post(
            self.endpoint,
            data="{}",
            content_type="application/json",
        )
        invalid = self.client.post(
            self.endpoint,
            data="{}",
            content_type="application/json",
            HTTP_X_CALLBACK_TOKEN="incorrect-token",
        )

        self.assertEqual(missing.status_code, 403)
        self.assertEqual(invalid.status_code, 403)

    def test_valid_callback_token_reaches_payload_validation(self):
        response = self.client.post(
            self.endpoint,
            data="{}",
            content_type="application/json",
            HTTP_X_CALLBACK_TOKEN="expected-callback-token",
        )
        self.assertEqual(response.status_code, 400)

    @override_settings(XENDIT_WEBHOOK_TOKEN=None)
    def test_missing_server_configuration_fails_closed(self):
        response = self.client.post(
            self.endpoint,
            data="{}",
            content_type="application/json",
            HTTP_X_CALLBACK_TOKEN="anything",
        )
        self.assertEqual(response.status_code, 503)
