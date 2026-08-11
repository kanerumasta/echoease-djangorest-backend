from django.shortcuts import get_object_or_404
from django.db.models import Q
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from booking.models import Booking

from .models import Dispute
from .serializers import (
    DisputeEvidenceSerializer,
    DisputeSerializer,
    SafeDisputeSerializer,
    SafeEvidenceSerializer,
)
from .services import (
    TrustDomainError,
    add_evidence,
    cancel_dispute,
    create_dispute,
    visible_disputes,
)


class DisputeView(APIView):
    def post(self, request, *args, **kwargs):
        serializer = DisputeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        booking = get_object_or_404(Booking, pk=serializer.validated_data["booking"])
        try:
            dispute = create_dispute(
                booking=booking,
                opened_by=request.user,
                reason=serializer.validated_data["reason"],
                description=serializer.validated_data["description"],
            )
        except TrustDomainError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        return Response(
            SafeDisputeSerializer(dispute, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )

    def get(self, request, booking_id):
        booking_scope = Booking.objects.all()
        if not request.user.is_moderator:
            booking_scope = booking_scope.filter(
                Q(client=request.user) | Q(artist__user=request.user)
            )
        booking = get_object_or_404(booking_scope, pk=booking_id)
        disputes = visible_disputes(request.user).filter(booking=booking).select_related(
            "booking", "opened_by", "subject_user", "moderator", "refund"
        ).prefetch_related("evidences__uploaded_by")
        return Response(
            SafeDisputeSerializer(
                disputes,
                many=True,
                context={"request": request},
            ).data
        )


class DisputeEvidenceView(APIView):
    def post(self, request, *args, **kwargs):
        serializer = DisputeEvidenceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        dispute = get_object_or_404(
            visible_disputes(request.user),
            pk=serializer.validated_data.pop("dispute"),
        )
        try:
            evidence = add_evidence(
                dispute=dispute,
                uploaded_by=request.user,
                **serializer.validated_data,
            )
        except TrustDomainError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        return Response(
            SafeEvidenceSerializer(evidence, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )


class DisputeCancelView(APIView):
    def post(self, request, dispute_id, *args, **kwargs):
        dispute = get_object_or_404(visible_disputes(request.user), pk=dispute_id)
        try:
            dispute = cancel_dispute(dispute=dispute, actor=request.user)
        except TrustDomainError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        return Response(
            SafeDisputeSerializer(dispute, context={"request": request}).data,
            status=status.HTTP_200_OK,
        )
