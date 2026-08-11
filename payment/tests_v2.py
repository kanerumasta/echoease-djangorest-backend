import json
from datetime import date, time, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from artists.models import Artist, Rate
from booking.models import Booking
from transaction.models import Transaction
from users.models import UserAccount

from .models import Payment, Refund
from .services import (
    FinancialDomainError,
    FinancialIntegrityError,
    create_or_reuse_invoice,
    prepare_compensation_payout,
    prepare_payout,
    process_invoice_event,
    process_payout_event,
    process_refund_event,
    request_refund,
)


@override_settings(XENDIT_WEBHOOK_TOKEN="expected-callback-token")
class FinancialV2WorkflowTest(APITestCase):
    def setUp(self):
        self.password = "StrongPassword!123"
        self.client_user = self.create_user("finance-client@example.com")
        self.other_user = self.create_user("finance-other@example.com")
        self.artist_user = self.create_user(
            "finance-artist@example.com",
            role=UserAccount.Role.ARTIST,
        )
        self.admin = self.create_user(
            "finance-admin@example.com",
            role=UserAccount.Role.ADMIN,
            is_staff=True,
            is_superuser=True,
        )
        self.artist = Artist.objects.create(user=self.artist_user, stage_name="Finance Artist")
        self.rate = Rate.objects.create(
            artist=self.artist,
            name="Performance",
            amount=Decimal("5000.00"),
        )
        self.booking = Booking.objects.create(
            artist=self.artist,
            client=self.client_user,
            rate=self.rate,
            event_name="Finance Event",
            event_date=date.today() + timedelta(days=10),
            start_time=time(10),
            end_time=time(12),
            status=Booking.Status.AWAITING_DOWNPAYMENT,
            expires_at=timezone.now() + timedelta(days=2),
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

    @patch("payment.services.create_payment_invoice")
    def create_intent(self, provider, payment_type=Payment.Type.DOWNPAYMENT):
        provider.return_value = {
            "invoice_id": f"invoice-{payment_type}",
            "invoice_url": f"https://provider.example/{payment_type}",
        }
        return create_or_reuse_invoice(
            booking=self.booking,
            user=self.client_user,
            payment_type=payment_type,
            redirect_url="http://localhost:3000/payments/return",
        )

    @patch("payment.services.create_payment_invoice")
    def test_invoice_creation_uses_server_amount_and_reuses_intent(self, provider):
        provider.return_value = {
            "invoice_id": "invoice-downpayment",
            "invoice_url": "https://provider.example/invoice",
        }

        first = create_or_reuse_invoice(
            booking=self.booking,
            user=self.client_user,
            payment_type=Payment.Type.DOWNPAYMENT,
            redirect_url="http://localhost:3000/return",
        )
        second = create_or_reuse_invoice(
            booking=self.booking,
            user=self.client_user,
            payment_type=Payment.Type.DOWNPAYMENT,
            redirect_url="http://localhost:3000/return",
        )

        self.assertEqual(first.pk, second.pk)
        self.assertEqual(first.amount, Decimal("1000.00"))
        self.assertEqual(provider.call_count, 1)
        self.assertEqual(Payment.objects.count(), 1)

    def test_invoice_webhook_is_amount_checked_and_replay_safe(self):
        payment = self.create_intent()
        payload = {
            "id": payment.payment_id,
            "external_id": payment.payment_reference,
            "status": "PAID",
            "amount": "1000.00",
            "payment_channel": "GCASH",
            "payment_method": "EWALLET",
            "payer_email": self.client_user.email,
        }

        first, first_changed = process_invoice_event(payload)
        second, second_changed = process_invoice_event(payload)

        first.refresh_from_db()
        self.booking.refresh_from_db()
        self.assertTrue(first_changed)
        self.assertFalse(second_changed)
        self.assertEqual(first.payment_status, Payment.Status.PAID)
        self.assertEqual(first.processing_fee, Decimal("23.00"))
        self.assertEqual(first.net_amount, Decimal("977.00"))
        self.assertEqual(self.booking.status, Booking.Status.APPROVED)
        self.assertEqual(Transaction.objects.filter(payment=payment).count(), 1)

    def test_invoice_webhook_rejects_amount_tampering(self):
        payment = self.create_intent()

        with self.assertRaises(FinancialIntegrityError):
            process_invoice_event(
                {
                    "id": payment.payment_id,
                    "external_id": payment.payment_reference,
                    "status": "PAID",
                    "amount": "1.00",
                }
            )

        payment.refresh_from_db()
        self.assertEqual(payment.payment_status, Payment.Status.PENDING)
        self.assertFalse(Transaction.objects.exists())

    def test_payout_is_server_calculated_and_replay_safe(self):
        downpayment = Payment.objects.create(
            user=self.client_user,
            booking=self.booking,
            payment_type=Payment.Type.DOWNPAYMENT,
            payment_status=Payment.Status.PAID,
            amount=Decimal("1000.00"),
            net_amount=Decimal("980.00"),
        )
        self.booking.status = Booking.Status.APPROVED
        self.booking.save(update_fields=("status", "updated_at"))
        Payment.objects.create(
            user=self.client_user,
            booking=self.booking,
            payment_type=Payment.Type.FINAL_PAYMENT,
            payment_status=Payment.Status.PAID,
            amount=Decimal("4000.00"),
            net_amount=Decimal("3920.00"),
        )
        payout = prepare_payout(self.booking)
        self.assertEqual(payout.amount, Decimal("4640.00"))
        payload = {
            "data": {
                "id": "provider-payout-1",
                "reference_id": payout.payment_reference,
                "status": "SUCCEEDED",
                "amount": "4640.00",
            }
        }

        _, first_changed = process_payout_event(payload)
        _, second_changed = process_payout_event(payload)

        self.booking.refresh_from_db()
        self.assertTrue(first_changed)
        self.assertFalse(second_changed)
        self.assertEqual(self.booking.status, Booking.Status.COMPLETED)
        self.assertEqual(Transaction.objects.filter(payment=payout).count(), 1)

    def test_payout_is_blocked_while_a_refund_is_unreconciled(self):
        downpayment = Payment.objects.create(
            user=self.client_user,
            booking=self.booking,
            payment_type=Payment.Type.DOWNPAYMENT,
            payment_status=Payment.Status.PAID,
            amount=Decimal("1000.00"),
            net_amount=Decimal("980.00"),
        )
        Payment.objects.create(
            user=self.client_user,
            booking=self.booking,
            payment_type=Payment.Type.FINAL_PAYMENT,
            payment_status=Payment.Status.PAID,
            amount=Decimal("4000.00"),
            net_amount=Decimal("3920.00"),
        )
        Refund.objects.create(
            payment=downpayment,
            requested_by=self.admin,
            amount=Decimal("100.00"),
            reason="Pending reconciliation",
        )

        with self.assertRaises(FinancialDomainError):
            prepare_payout(self.booking)

    @patch("payment.views.submit_payout")
    def test_final_invoice_replay_retries_a_deferred_payout(self, submit):
        Payment.objects.create(
            user=self.client_user,
            booking=self.booking,
            payment_type=Payment.Type.DOWNPAYMENT,
            payment_status=Payment.Status.PAID,
            amount=Decimal("1000.00"),
            net_amount=Decimal("980.00"),
        )
        final_payment = Payment.objects.create(
            user=self.client_user,
            booking=self.booking,
            payment_type=Payment.Type.FINAL_PAYMENT,
            payment_status=Payment.Status.PAID,
            payment_id="paid-final-invoice",
            amount=Decimal("4000.00"),
            net_amount=Decimal("3920.00"),
        )
        self.booking.status = Booking.Status.APPROVED
        self.booking.save(update_fields=("status", "updated_at"))

        response = self.client.post(
            "/api/payments/invoice_webhook",
            data=json.dumps(
                {
                    "id": final_payment.payment_id,
                    "external_id": final_payment.payment_reference,
                    "status": "PAID",
                    "amount": "4000.00",
                }
            ),
            content_type="application/json",
            HTTP_X_CALLBACK_TOKEN="expected-callback-token",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "already_processed")
        submit.assert_called_once()

    def test_cancellation_compensation_is_ledgered_without_completing_booking(self):
        self.booking.status = Booking.Status.APPROVED
        self.booking.save(update_fields=("status", "updated_at"))
        payout = prepare_compensation_payout(
            booking=self.booking,
            amount=Decimal("950.00"),
        )
        self.booking.cancel(cancelled_by=Booking.CancelledBy.CLIENT)

        _, changed = process_payout_event(
            {
                "data": {
                    "id": "compensation-payout-1",
                    "reference_id": payout.payment_reference,
                    "status": "SUCCEEDED",
                    "amount": "950.00",
                }
            }
        )

        self.booking.refresh_from_db()
        self.assertTrue(changed)
        self.assertEqual(self.booking.status, Booking.Status.CANCELLED)
        self.assertFalse(self.booking.is_completed)
        self.assertEqual(Transaction.objects.filter(payment=payout).count(), 1)

    @patch("payment.services.refund_payment")
    def test_refund_request_and_callback_are_idempotent(self, provider):
        provider.return_value = SimpleNamespace(id="provider-refund-1")
        payment = Payment.objects.create(
            user=self.client_user,
            booking=self.booking,
            payment_type=Payment.Type.DOWNPAYMENT,
            payment_status=Payment.Status.PAID,
            payment_id="provider-invoice-1",
            amount=Decimal("1000.00"),
            net_amount=Decimal("980.00"),
        )
        first = request_refund(
            payment=payment,
            amount=Decimal("400.00"),
            reason="Approved partial refund",
            requested_by=self.admin,
            idempotency_key="refund-command-1",
        )
        second = request_refund(
            payment=payment,
            amount=Decimal("400.00"),
            reason="Approved partial refund",
            requested_by=self.admin,
            idempotency_key="refund-command-1",
        )
        event = {
            "data": {
                "id": "provider-refund-1",
                "amount": "400.00",
                "metadata": {"refund_public_id": str(first.public_id)},
            }
        }

        _, first_changed = process_refund_event(event, succeeded=True)
        _, second_changed = process_refund_event(event, succeeded=True)

        payment.refresh_from_db()
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(provider.call_count, 1)
        self.assertTrue(first_changed)
        self.assertFalse(second_changed)
        self.assertEqual(payment.payment_status, Payment.Status.PARTIALLY_REFUNDED)
        self.assertEqual(Transaction.objects.filter(refund=first).count(), 1)

    @patch("payment.services.refund_payment")
    def test_refund_cannot_exceed_paid_amount(self, provider):
        provider.return_value = SimpleNamespace(id="refund-1")
        payment = Payment.objects.create(
            user=self.client_user,
            booking=self.booking,
            payment_type=Payment.Type.DOWNPAYMENT,
            payment_status=Payment.Status.PAID,
            payment_id="invoice-1",
            amount=Decimal("1000.00"),
            net_amount=Decimal("980.00"),
        )

        with self.assertRaises(FinancialDomainError):
            request_refund(
                payment=payment,
                amount=Decimal("1000.01"),
                reason="Too much",
                requested_by=self.admin,
                idempotency_key="too-much",
            )

    def test_payment_api_hides_provider_and_payer_secrets(self):
        payment = Payment.objects.create(
            user=self.client_user,
            booking=self.booking,
            payment_type=Payment.Type.DOWNPAYMENT,
            payment_status=Payment.Status.PAID,
            payment_id="secret-provider-id",
            payer_email=self.client_user.email,
            amount=Decimal("1000.00"),
            net_amount=Decimal("980.00"),
        )
        self.client.force_authenticate(self.client_user)

        response = self.client.get(reverse("payment_v2:detail", args=(payment.public_id,)))

        self.assertEqual(response.status_code, 200)
        serialized = str(response.data)
        self.assertNotIn("secret-provider-id", serialized)
        self.assertNotIn(self.client_user.email, serialized)
        self.assertNotIn(payment.idempotency_key, serialized)

    def test_ledger_entries_are_private_and_immutable(self):
        payment = Payment.objects.create(
            user=self.client_user,
            booking=self.booking,
            payment_type=Payment.Type.DOWNPAYMENT,
            payment_status=Payment.Status.PAID,
            amount=Decimal("1000.00"),
            net_amount=Decimal("980.00"),
        )
        entry = Transaction.objects.create(
            payment=payment,
            transaction_type=Transaction.Type.DOWNPAYMENT,
            direction=Transaction.Direction.DEBIT,
            user=self.client_user,
            booking=self.booking,
            amount=payment.amount,
        )
        self.client.force_authenticate(self.other_user)
        self.assertEqual(
            self.client.get(reverse("payment_v2:ledger-detail", args=(entry.public_id,))).status_code,
            404,
        )
        entry.title = "Tampered"
        with self.assertRaises(ValidationError):
            entry.save()
        with self.assertRaises(ValidationError):
            entry.delete()

    def test_non_admin_cannot_request_refund(self):
        payment = Payment.objects.create(
            user=self.client_user,
            booking=self.booking,
            payment_type=Payment.Type.DOWNPAYMENT,
            payment_status=Payment.Status.PAID,
            amount=Decimal("1000.00"),
            net_amount=Decimal("980.00"),
        )
        self.client.force_authenticate(self.client_user)

        response = self.client.post(
            reverse("payment_v2:refund-create", args=(payment.public_id,)),
            {"amount": "100.00", "reason": "Unauthorized"},
            format="json",
            HTTP_IDEMPOTENCY_KEY="unauthorized-refund",
        )

        self.assertEqual(response.status_code, 403)
