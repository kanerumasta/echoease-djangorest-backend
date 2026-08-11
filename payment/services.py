import logging
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from urllib.parse import urlparse

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone

from booking.models import Booking
from notification.models import Notification
from transaction.models import Transaction

from .models import Payment, Refund
from .utils import create_payment_invoice, refund_payment, send_payout


logger = logging.getLogger(__name__)
CENT = Decimal("0.01")
PLATFORM_FEE_RATE = Decimal("0.05")
PAYOUT_PROVIDER_FEE = Decimal("10.00")
CHANNEL_FEE_RATES = {
    "GCASH": Decimal("0.023"),
    "GRABPAY": Decimal("0.02"),
    "PAYMAYA": Decimal("0.018"),
}


class FinancialDomainError(Exception):
    pass


class FinancialIntegrityError(FinancialDomainError):
    pass


def validate_redirect_url(value):
    parsed = urlparse(value or "")
    origin = f"{parsed.scheme}://{parsed.netloc}"
    allowed = {
        f"{configured.scheme}://{configured.netloc}"
        for raw in settings.PAYMENT_REDIRECT_ALLOWED_ORIGINS
        if (configured := urlparse(raw)).scheme and configured.netloc
    }
    if origin not in allowed:
        raise FinancialDomainError("Redirect URL origin is not allowed.")
    return value


def money(value):
    try:
        return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise FinancialIntegrityError("Invalid financial amount.") from exc


def expected_payment_amount(booking, payment_type):
    if booking.amount is None:
        raise FinancialDomainError("The booking has no price snapshot.")
    if payment_type == Payment.Type.DOWNPAYMENT:
        return money(booking.amount * Decimal("0.20"))
    if payment_type == Payment.Type.FINAL_PAYMENT:
        downpayment = Payment.objects.filter(
            booking=booking,
            is_canonical=True,
            payment_type=Payment.Type.DOWNPAYMENT,
            payment_status__in=(
                Payment.Status.PAID,
            ),
        ).first()
        if downpayment is None:
            raise FinancialDomainError("A paid downpayment is required first.")
        return money(booking.amount - downpayment.amount)
    raise FinancialDomainError("Unsupported invoice payment type.")


@transaction.atomic
def prepare_invoice(*, booking, user, payment_type):
    booking = Booking.objects.select_for_update().get(pk=booking.pk)
    if booking.client_id != user.pk:
        raise FinancialDomainError("Only the booking client can create this invoice.")
    if booking.expires_at and booking.expires_at <= timezone.now():
        raise FinancialDomainError("The booking payment window has expired.")
    required_state = {
        Payment.Type.DOWNPAYMENT: Booking.Status.AWAITING_DOWNPAYMENT,
        Payment.Type.FINAL_PAYMENT: Booking.Status.APPROVED,
    }.get(payment_type)
    if required_state is None or booking.status != required_state:
        raise FinancialDomainError("The booking is not ready for this payment type.")

    expected = expected_payment_amount(booking, payment_type)
    payment, created = Payment.objects.get_or_create(
        booking=booking,
        payment_type=payment_type,
        is_canonical=True,
        defaults={
            "user": user,
            "title": f"{payment_type.replace('_', ' ').title()} for {booking.booking_reference}",
            "amount": expected,
            "net_amount": Decimal("0"),
        },
    )
    if not created and payment.amount != expected:
        raise FinancialIntegrityError("Stored payment amount does not match the booking.")
    if payment.payment_status in (
        Payment.Status.PAID,
        Payment.Status.PARTIALLY_REFUNDED,
        Payment.Status.REFUNDED,
    ):
        return payment
    if payment.payment_status in (Payment.Status.FAILED, Payment.Status.EXPIRED):
        payment.payment_status = Payment.Status.PENDING
        payment.save(update_fields=("payment_status", "updated_at"))
    return payment


def create_or_reuse_invoice(*, booking, user, payment_type, redirect_url):
    payment = prepare_invoice(booking=booking, user=user, payment_type=payment_type)
    with transaction.atomic():
        payment = Payment.objects.select_for_update().get(pk=payment.pk)
        if payment.provider_invoice_url:
            return payment
        provider = create_payment_invoice(
            reference_id=payment.payment_reference,
            amount=float(payment.amount),
            customer_email=user.email,
            payment_type=payment.payment_type,
            redirect_url=redirect_url,
        )
        if not provider:
            raise FinancialDomainError("The payment provider could not create an invoice.")
        provider_id = str(provider["invoice_id"])
        conflicting = Payment.objects.filter(payment_id=provider_id).exclude(pk=payment.pk)
        if conflicting.exists():
            raise FinancialIntegrityError("Provider invoice ID is already assigned.")
        payment.payment_id = provider_id
        payment.provider_invoice_url = provider["invoice_url"]
        payment.save(
            update_fields=("payment_id", "provider_invoice_url", "updated_at")
        )
    return payment


def _provider_fee(amount, channel):
    return money(amount * CHANNEL_FEE_RATES.get(channel or "", Decimal("0")))


def _create_payment_ledger_entry(payment):
    return Transaction.objects.get_or_create(
        payment=payment,
        defaults={
            "transaction_type": payment.payment_type,
            "direction": (
                Transaction.Direction.CREDIT
                if payment.payment_type == Payment.Type.PAYOUT
                else Transaction.Direction.DEBIT
            ),
            "user": payment.user,
            "booking": payment.booking,
            "amount": payment.amount,
            "title": payment.title,
        },
    )[0]


@transaction.atomic
def process_invoice_event(payload):
    invoice_id = str(payload.get("id") or "").strip()
    reference = str(payload.get("external_id") or "").strip()
    provider_status = str(payload.get("status") or "").upper()
    if not invoice_id or not reference or not provider_status:
        raise FinancialIntegrityError("Missing required invoice event fields.")

    candidate = Payment.objects.filter(payment_reference=reference).only(
        "pk", "booking_id"
    ).first()
    if candidate is None:
        raise FinancialIntegrityError("Unknown payment reference.")
    booking = Booking.objects.select_for_update().get(pk=candidate.booking_id)
    payment = Payment.objects.select_for_update().get(pk=candidate.pk)
    if payment.payment_id and payment.payment_id != invoice_id:
        raise FinancialIntegrityError("Provider invoice ID does not match the intent.")
    if Payment.objects.filter(payment_id=invoice_id).exclude(pk=payment.pk).exists():
        raise FinancialIntegrityError("Provider invoice ID is already assigned.")
    if payment.payment_type not in (
        Payment.Type.DOWNPAYMENT,
        Payment.Type.FINAL_PAYMENT,
    ):
        raise FinancialIntegrityError("The referenced payment is not an invoice.")

    if provider_status != "PAID":
        mapped = {
            "EXPIRED": Payment.Status.EXPIRED,
            "FAILED": Payment.Status.FAILED,
        }.get(provider_status)
        if mapped and payment.payment_status == Payment.Status.PENDING:
            payment.payment_status = mapped
            payment.save(update_fields=("payment_status", "updated_at"))
        return payment, False

    if payment.payment_status in (
        Payment.Status.PAID,
        Payment.Status.PARTIALLY_REFUNDED,
        Payment.Status.REFUNDED,
    ):
        return payment, False

    received_amount = money(payload.get("amount"))
    if received_amount != payment.amount:
        raise FinancialIntegrityError("Provider amount does not match the expected amount.")

    required_state = (
        Booking.Status.AWAITING_DOWNPAYMENT
        if payment.payment_type == Payment.Type.DOWNPAYMENT
        else Booking.Status.APPROVED
    )
    if booking.status != required_state:
        raise FinancialIntegrityError("Booking state does not allow this payment.")

    channel = str(payload.get("payment_channel") or "").upper()
    if channel not in CHANNEL_FEE_RATES:
        raise FinancialIntegrityError("Provider payment channel is not supported.")
    fee = _provider_fee(received_amount, channel)
    payment.payment_id = invoice_id
    payment.payment_status = Payment.Status.PAID
    payment.net_amount = received_amount - fee
    payment.processing_fee = fee
    payment.payment_method = payload.get("payment_method") or ""
    payment.payer_channel = channel
    payment.payer_email = payload.get("payer_email") or None
    payment.paid_at = timezone.now()
    payment.save(
        update_fields=(
            "payment_id",
            "payment_status",
            "net_amount",
            "processing_fee",
            "payment_method",
            "payer_channel",
            "payer_email",
            "paid_at",
            "updated_at",
        )
    )
    _create_payment_ledger_entry(payment)

    if payment.payment_type == Payment.Type.DOWNPAYMENT:
        booking.status = Booking.Status.APPROVED
        booking.state_changed_at = timezone.now()
        booking.save(update_fields=("status", "state_changed_at", "updated_at"))
        Notification.objects.create(
            user=booking.artist.user,
            notification_type="downpayment_paid",
            title="Downpayment received",
            description=f"Booking {booking.booking_reference} is confirmed.",
            booking=booking,
        )
    return payment, True


@transaction.atomic
def prepare_payout(booking):
    booking = Booking.objects.select_for_update().select_related("artist__user").get(
        pk=booking.pk
    )
    existing_payout = Payment.objects.filter(
        booking=booking,
        payment_type=Payment.Type.PAYOUT,
        is_canonical=True,
    ).first()
    if booking.status != Booking.Status.APPROVED:
        if booking.status == Booking.Status.COMPLETED and existing_payout:
            return existing_payout
        raise FinancialDomainError("The booking is not ready for payout.")
    incoming = list(
        Payment.objects.select_for_update().filter(
            booking=booking,
            is_canonical=True,
            payment_type__in=(Payment.Type.DOWNPAYMENT, Payment.Type.FINAL_PAYMENT),
            payment_status=Payment.Status.PAID,
        )
    )
    if {payment.payment_type for payment in incoming} != {
        Payment.Type.DOWNPAYMENT,
        Payment.Type.FINAL_PAYMENT,
    }:
        raise FinancialDomainError("Both booking payments must be paid before payout.")
    if Refund.objects.filter(
        payment__in=incoming,
        status__in=(Refund.Status.PENDING, Refund.Status.SUCCEEDED),
    ).exists():
        raise FinancialDomainError("Refund activity must be reconciled before payout.")
    platform_fee = money(booking.amount * PLATFORM_FEE_RATE)
    payout_amount = money(
        sum((payment.net_amount for payment in incoming), Decimal("0"))
        - platform_fee
        - PAYOUT_PROVIDER_FEE
    )
    if payout_amount <= 0:
        raise FinancialIntegrityError("Calculated payout must be positive.")
    payout, created = Payment.objects.get_or_create(
        booking=booking,
        payment_type=Payment.Type.PAYOUT,
        is_canonical=True,
        defaults={
            "user": booking.artist.user,
            "title": f"Payout for {booking.booking_reference}",
            "amount": payout_amount,
            "net_amount": payout_amount,
            "processing_fee": sum(
                (payment.processing_fee for payment in incoming), PAYOUT_PROVIDER_FEE
            ),
            "echoease_fee": platform_fee,
        },
    )
    if not created and payout.amount != payout_amount:
        raise FinancialIntegrityError("Stored payout amount does not reconcile.")
    return payout


@transaction.atomic
def prepare_compensation_payout(*, booking, amount):
    booking = Booking.objects.select_for_update().select_related("artist__user").get(
        pk=booking.pk
    )
    if booking.status != Booking.Status.APPROVED:
        raise FinancialDomainError("Only an approved booking can issue compensation.")
    payout_amount = money(amount)
    if payout_amount <= 0:
        raise FinancialDomainError("Compensation must be greater than zero.")
    payout, created = Payment.objects.get_or_create(
        booking=booking,
        payment_type=Payment.Type.PAYOUT,
        is_canonical=True,
        defaults={
            "user": booking.artist.user,
            "title": f"Cancellation compensation for {booking.booking_reference}",
            "amount": payout_amount,
            "net_amount": payout_amount,
        },
    )
    if not created and (
        payout.amount != payout_amount
        or not (payout.title or "").startswith("Cancellation compensation")
    ):
        raise FinancialIntegrityError("An incompatible payout already exists.")
    return payout


def submit_payout(payout):
    if payout.payment_status == Payment.Status.PAID or payout.payment_id:
        return payout
    response = send_payout(
        booking_id=payout.booking_id,
        amount=payout.amount,
        channel_code=payout.booking.artist.channel_code,
        reference_id=payout.payment_reference,
        idempotency_key=payout.idempotency_key,
    )
    if response is None:
        raise FinancialDomainError("The payout provider could not accept the payout.")
    provider_id = getattr(response, "id", None)
    if provider_id:
        payout.payment_id = str(provider_id)
        payout.save(update_fields=("payment_id", "updated_at"))
    return payout


@transaction.atomic
def process_payout_event(payload):
    data = payload.get("data") or {}
    reference = str(data.get("reference_id") or "").strip()
    provider_status = str(data.get("status") or "").upper()
    if not reference or not provider_status:
        raise FinancialIntegrityError("Missing required payout event fields.")
    candidate = Payment.objects.filter(
        payment_reference=reference,
        payment_type=Payment.Type.PAYOUT,
    ).only("pk", "booking_id").first()
    if candidate is None:
        raise FinancialIntegrityError("Unknown payout reference.")
    booking = Booking.objects.select_for_update().get(pk=candidate.booking_id)
    payout = Payment.objects.select_for_update().get(pk=candidate.pk)
    if provider_status != "SUCCEEDED":
        if provider_status in ("FAILED", "CANCELLED") and payout.payment_status == Payment.Status.PENDING:
            payout.payment_status = Payment.Status.FAILED
            payout.save(update_fields=("payment_status", "updated_at"))
        return payout, False
    if payout.payment_status == Payment.Status.PAID:
        return payout, False
    if money(data.get("amount")) != payout.amount:
        raise FinancialIntegrityError("Provider payout amount does not match.")

    provider_id = str(data.get("id") or "").strip()
    if payout.payment_id and provider_id and payout.payment_id != provider_id:
        raise FinancialIntegrityError("Provider payout ID does not match the payout.")
    if provider_id and Payment.objects.filter(payment_id=provider_id).exclude(pk=payout.pk).exists():
        raise FinancialIntegrityError("Provider payout ID is already assigned.")

    payout.payment_status = Payment.Status.PAID
    payout.payment_id = provider_id or payout.payment_id
    payout.paid_at = timezone.now()
    payout.save(update_fields=("payment_status", "payment_id", "paid_at", "updated_at"))
    _create_payment_ledger_entry(payout)
    if booking.status == Booking.Status.APPROVED:
        booking.status = Booking.Status.COMPLETED
        booking.is_completed = True
        booking.completed_at = timezone.now()
        booking.state_changed_at = booking.completed_at
        booking.save(
            update_fields=(
                "status",
                "is_completed",
                "completed_at",
                "state_changed_at",
                "updated_at",
            )
        )
        from dispute.models import ReputationEvent
        from dispute.services import adjust_reputation

        adjust_reputation(
            user=booking.artist.user,
            delta=5,
            source=ReputationEvent.Source.BOOKING_COMPLETION,
            reason=f"Completed booking {booking.booking_reference}",
            idempotency_key=f"booking-{booking.public_id}-completion-reputation",
            booking=booking,
        )
    Notification.objects.create(
        user=booking.artist.user,
        notification_type="dibursement_received",
        title="Payout received",
        description=f"Payout for booking {booking.booking_reference} was completed.",
        booking=booking,
    )
    return payout, True


def request_refund(*, payment, amount, reason, requested_by, idempotency_key):
    idempotency_key = (idempotency_key or "").strip()
    if not idempotency_key or len(idempotency_key) > 64:
        raise FinancialDomainError("A valid Idempotency-Key header is required.")
    cleaned_reason = (reason or "").strip()
    if not cleaned_reason or len(cleaned_reason) > 1000:
        raise FinancialDomainError("Refund reason must contain 1 to 1000 characters.")
    with transaction.atomic():
        booking = Booking.objects.select_for_update().get(pk=payment.booking_id)
        payment = Payment.objects.select_for_update().get(pk=payment.pk)
        if payment.payment_status not in (
            Payment.Status.PAID,
            Payment.Status.PARTIALLY_REFUNDED,
        ):
            raise FinancialDomainError("Only a paid payment can be refunded.")
        if Payment.objects.filter(
            booking=booking,
            payment_type=Payment.Type.PAYOUT,
            is_canonical=True,
        ).exists():
            raise FinancialDomainError(
                "A payout already exists; this refund requires manual reconciliation."
            )
        requested_amount = money(amount)
        already_requested = payment.refunds.filter(
            status__in=(Refund.Status.PENDING, Refund.Status.SUCCEEDED)
        ).aggregate(total=Sum("amount"))["total"] or Decimal("0")
        if requested_amount <= 0 or already_requested + requested_amount > payment.amount:
            raise FinancialDomainError("Refund amount exceeds the refundable balance.")
        refund, created = Refund.objects.get_or_create(
            idempotency_key=idempotency_key,
            defaults={
                "payment": payment,
                "requested_by": requested_by,
                "amount": requested_amount,
                "reason": cleaned_reason,
            },
        )
        if not created and (
            refund.payment_id != payment.pk
            or refund.amount != requested_amount
            or refund.reason != cleaned_reason
        ):
            raise FinancialIntegrityError("Idempotency key was reused with different data.")
    if refund.refund_id or refund.status == Refund.Status.SUCCEEDED:
        return refund
    provider = refund_payment(
        amount=refund.amount,
        invoice_id=payment.payment_id,
        payment_id=payment.pk,
        reason="CANCELLATION",
        idempotency_key=refund.idempotency_key,
        metadata={"refund_public_id": str(refund.public_id)},
    )
    if not provider:
        raise FinancialDomainError("The refund provider could not accept the request.")
    provider_id = getattr(provider, "id", None)
    if provider_id:
        refund.refund_id = str(provider_id)
        refund.save(update_fields=("refund_id", "updated_at"))
    return refund


@transaction.atomic
def process_refund_event(payload, *, succeeded):
    data = payload.get("data") or {}
    metadata = data.get("metadata") or {}
    public_id = metadata.get("refund_public_id")
    if not public_id:
        raise FinancialIntegrityError("Refund event has no internal reference.")
    candidate = Refund.objects.filter(public_id=public_id).values(
        "pk", "payment_id", "payment__booking_id"
    ).first()
    if candidate is None:
        raise FinancialIntegrityError("Unknown refund reference.")
    booking = Booking.objects.select_for_update().get(
        pk=candidate["payment__booking_id"]
    )
    payment = Payment.objects.select_for_update().get(pk=candidate["payment_id"])
    refund = Refund.objects.select_for_update().get(pk=candidate["pk"])
    if money(data.get("amount")) != refund.amount:
        raise FinancialIntegrityError("Provider refund amount does not match.")
    provider_id = str(data.get("id") or "").strip()
    if refund.refund_id and provider_id and refund.refund_id != provider_id:
        raise FinancialIntegrityError("Provider refund ID does not match the refund.")
    if provider_id and Refund.objects.filter(refund_id=provider_id).exclude(pk=refund.pk).exists():
        raise FinancialIntegrityError("Provider refund ID is already assigned.")
    if not succeeded:
        if refund.status == Refund.Status.PENDING:
            refund.status = Refund.Status.FAILED
            refund.save(update_fields=("status", "updated_at"))
        return refund, False
    if refund.status == Refund.Status.SUCCEEDED:
        return refund, False

    refund.status = Refund.Status.SUCCEEDED
    refund.refund_id = provider_id or refund.refund_id
    refund.completed_at = timezone.now()
    refund.save(update_fields=("status", "refund_id", "completed_at", "updated_at"))
    Transaction.objects.get_or_create(
        refund=refund,
        defaults={
            "payment": None,
            "transaction_type": Transaction.Type.REFUND,
            "direction": Transaction.Direction.CREDIT,
            "user": refund.payment.user,
            "booking": refund.payment.booking,
            "amount": refund.amount,
            "title": f"Refund for {refund.payment.payment_reference}",
        },
    )
    succeeded_total = payment.refunds.filter(
        status=Refund.Status.SUCCEEDED
    ).aggregate(total=Sum("amount"))["total"] or Decimal("0")
    payment.is_refunded = succeeded_total >= payment.amount
    payment.payment_status = (
        Payment.Status.REFUNDED
        if payment.is_refunded
        else Payment.Status.PARTIALLY_REFUNDED
    )
    payment.save(
        update_fields=("is_refunded", "payment_status", "updated_at")
    )
    if payment.user_id:
        Notification.objects.create(
            user=payment.user,
            notification_type="refund_received",
            title="Refund completed",
            description=(
                f"A refund of PHP {refund.amount} for booking "
                f"{booking.booking_reference} was completed."
            ),
            booking=booking,
        )
    return refund, True
