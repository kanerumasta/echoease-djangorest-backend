from django.db.models import Q
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from booking.models import Booking
from identity.authentication import SessionJWTAuthentication
from transaction.models import Transaction

from .models import Payment
from .services import (
    FinancialDomainError,
    FinancialIntegrityError,
    create_or_reuse_invoice,
    request_refund,
    validate_redirect_url,
)
from .v2_serializers import (
    InvoiceCreateSerializer,
    InvoicePaymentSerializerV2,
    LedgerEntrySerializer,
    PaymentSerializerV2,
    RefundCreateSerializer,
    RefundSerializerV2,
)


class FinancialPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 50


class FinancialAPIView(APIView):
    authentication_classes = [SessionJWTAuthentication]
    permission_classes = [IsAuthenticated]

    def participant_payments(self, user):
        return Payment.objects.filter(
            Q(booking__client=user) | Q(booking__artist__user=user)
        ).select_related("booking", "user").prefetch_related("refunds")


class IsFinancialAdministrator(BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.is_superuser)


class PaymentListView(FinancialAPIView):
    @extend_schema(responses=PaymentSerializerV2(many=True))
    def get(self, request):
        paginator = FinancialPagination()
        page = paginator.paginate_queryset(self.participant_payments(request.user), request)
        return paginator.get_paginated_response(PaymentSerializerV2(page, many=True).data)


class PaymentDetailView(FinancialAPIView):
    @extend_schema(responses={200: PaymentSerializerV2, 404: None})
    def get(self, request, public_id):
        payment = get_object_or_404(
            self.participant_payments(request.user),
            public_id=public_id,
        )
        return Response(PaymentSerializerV2(payment).data)


class InvoiceCreateViewV2(FinancialAPIView):
    @extend_schema(request=InvoiceCreateSerializer, responses={200: InvoicePaymentSerializerV2})
    def post(self, request):
        serializer = InvoiceCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        booking = get_object_or_404(
            Booking,
            public_id=serializer.validated_data["booking_id"],
            client=request.user,
        )
        try:
            redirect_url = validate_redirect_url(serializer.validated_data["redirect_url"])
            payment = create_or_reuse_invoice(
                booking=booking,
                user=request.user,
                payment_type=serializer.validated_data["payment_type"],
                redirect_url=redirect_url,
            )
        except FinancialDomainError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        return Response(InvoicePaymentSerializerV2(payment).data)


class RefundCreateView(APIView):
    authentication_classes = [SessionJWTAuthentication]
    permission_classes = [IsFinancialAdministrator]

    @extend_schema(request=RefundCreateSerializer, responses={201: RefundSerializerV2})
    def post(self, request, public_id):
        serializer = RefundCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payment = get_object_or_404(Payment, public_id=public_id)
        try:
            refund = request_refund(
                payment=payment,
                amount=serializer.validated_data["amount"],
                reason=serializer.validated_data["reason"],
                requested_by=request.user,
                idempotency_key=request.headers.get("Idempotency-Key", ""),
            )
        except (FinancialDomainError, FinancialIntegrityError) as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        return Response(RefundSerializerV2(refund).data, status=status.HTTP_201_CREATED)


class LedgerListView(FinancialAPIView):
    @extend_schema(responses=LedgerEntrySerializer(many=True))
    def get(self, request):
        entries = Transaction.objects.filter(user=request.user).select_related(
            "booking", "payment", "refund"
        )
        paginator = FinancialPagination()
        page = paginator.paginate_queryset(entries, request)
        return paginator.get_paginated_response(LedgerEntrySerializer(page, many=True).data)


class LedgerDetailView(FinancialAPIView):
    @extend_schema(responses={200: LedgerEntrySerializer, 404: None})
    def get(self, request, public_id):
        entry = get_object_or_404(
            Transaction.objects.select_related("booking", "payment", "refund"),
            public_id=public_id,
            user=request.user,
        )
        return Response(LedgerEntrySerializer(entry).data)
