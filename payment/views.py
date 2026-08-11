import json
import logging

from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from booking.models import Booking

from .models import Payment
from .security import require_xendit_webhook_token
from .services import (
    FinancialDomainError,
    FinancialIntegrityError,
    create_or_reuse_invoice,
    prepare_payout,
    process_invoice_event,
    process_payout_event,
    process_refund_event,
    submit_payout,
    validate_redirect_url,
)


logger = logging.getLogger(__name__)


class CreateInvoiceView(APIView):
    def post(self, request):
        if not request.data.get("booking_id") or not request.data.get("redirect_url"):
            return Response(
                {"message": "booking_id and redirect_url are required"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        booking = get_object_or_404(Booking, pk=request.data.get("booking_id"))
        if booking.client_id != request.user.pk:
            return Response(
                {"message": "Only the booking client can create this invoice."},
                status=status.HTTP_403_FORBIDDEN,
            )
        payment_type = request.data.get("payment_type")
        redirect_url = request.data.get("redirect_url")
        if payment_type not in (
            Payment.Type.DOWNPAYMENT,
            Payment.Type.FINAL_PAYMENT,
        ):
            return Response(
                {"message": "Not a valid invoice payment type"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            validate_redirect_url(redirect_url)
        except FinancialDomainError as exc:
            return Response(
                {"message": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            payment = create_or_reuse_invoice(
                booking=booking,
                user=request.user,
                payment_type=payment_type,
                redirect_url=redirect_url,
            )
        except FinancialDomainError as exc:
            return Response(
                {"message": str(exc)},
                status=status.HTTP_409_CONFLICT,
            )
        return Response(
            {
                "payment_id": str(payment.public_id),
                "invoice_url": payment.provider_invoice_url,
                "status": payment.payment_status,
            }
        )


def _json_payload(request):
    try:
        payload = json.loads(request.body)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise FinancialIntegrityError("Invalid JSON payload.") from exc
    if not isinstance(payload, dict):
        raise FinancialIntegrityError("Webhook payload must be an object.")
    return payload


@csrf_exempt
@require_POST
@require_xendit_webhook_token
def invoice_webhook(request):
    try:
        payload = _json_payload(request)
        payment, changed = process_invoice_event(payload)
        # Retry a previously deferred payout on every authenticated replay of the
        # paid final invoice. Provider idempotency prevents duplicate payouts.
        if (
            payment.payment_type == Payment.Type.FINAL_PAYMENT
            and payment.payment_status == Payment.Status.PAID
        ):
            try:
                payout = prepare_payout(payment.booking)
                submit_payout(payout)
            except FinancialDomainError:
                logger.exception(
                    "Payout submission deferred after final payment",
                    extra={"booking_id": payment.booking_id},
                )
        return JsonResponse(
            {"status": "processed" if changed else "already_processed"},
            status=200,
        )
    except FinancialIntegrityError as exc:
        logger.warning("Invoice webhook failed integrity validation")
        return JsonResponse({"error": str(exc)}, status=400)


@csrf_exempt
@require_POST
@require_xendit_webhook_token
def payout_webhook(request):
    try:
        payout, changed = process_payout_event(_json_payload(request))
        return JsonResponse(
            {"status": "processed" if changed else "already_processed"},
            status=200,
        )
    except FinancialIntegrityError as exc:
        logger.warning("Payout webhook failed integrity validation")
        return JsonResponse({"error": str(exc)}, status=400)


@csrf_exempt
@require_POST
@require_xendit_webhook_token
def refund_success_webhook(request):
    try:
        refund, changed = process_refund_event(_json_payload(request), succeeded=True)
        return JsonResponse(
            {"status": "processed" if changed else "already_processed"},
            status=200,
        )
    except FinancialIntegrityError as exc:
        logger.warning("Refund webhook failed integrity validation")
        return JsonResponse({"error": str(exc)}, status=400)


@csrf_exempt
@require_POST
@require_xendit_webhook_token
def refund_failed_webhook(request):
    try:
        refund, changed = process_refund_event(_json_payload(request), succeeded=False)
        return JsonResponse(
            {"status": "processed" if changed else "already_processed"},
            status=200,
        )
    except FinancialIntegrityError as exc:
        logger.warning("Failed-refund webhook failed integrity validation")
        return JsonResponse({"error": str(exc)}, status=400)
