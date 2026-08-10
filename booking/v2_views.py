from django.db.models import Q
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from artists.models import Rate
from artists.v2_views import public_artists
from identity.authentication import SessionJWTAuthentication

from .models import Booking
from .services import (
    BookingConflictError,
    BookingDomainError,
    cancel_booking,
    create_booking,
    decide_booking,
)
from .v2_serializers import (
    BookingCancellationSerializer,
    BookingCreateSerializer,
    BookingDecisionSerializer,
    BookingDetailSerializer,
)


class BookingPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 50


class AuthenticatedBookingView(APIView):
    authentication_classes = [SessionJWTAuthentication]
    permission_classes = [IsAuthenticated]

    def participant_bookings(self, user):
        return Booking.objects.filter(
            Q(client=user) | Q(artist__user=user)
        ).select_related("client", "artist__user", "rate")


class BookingListCreateView(AuthenticatedBookingView):
    @extend_schema(
        parameters=[
            OpenApiParameter("status", str, description="Filter by one booking status."),
            OpenApiParameter(
                "role",
                str,
                description="Filter participation as client or artist.",
                enum=("client", "artist"),
            ),
        ],
        responses=BookingDetailSerializer(many=True),
    )
    def get(self, request):
        bookings = self.participant_bookings(request.user)
        status_filter = request.query_params.get("status")
        if status_filter:
            if status_filter not in Booking.Status.values:
                return Response(
                    {"detail": "Unknown booking status."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            bookings = bookings.filter(status=status_filter)
        role = request.query_params.get("role")
        if role == "client":
            bookings = bookings.filter(client=request.user)
        elif role == "artist":
            bookings = bookings.filter(artist__user=request.user)
        elif role:
            return Response(
                {"detail": "Role must be client or artist."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        paginator = BookingPagination()
        page = paginator.paginate_queryset(bookings, request)
        return paginator.get_paginated_response(
            BookingDetailSerializer(page, many=True, context={"request": request}).data
        )

    @extend_schema(
        request=BookingCreateSerializer,
        responses={201: BookingDetailSerializer, 409: None},
    )
    def post(self, request):
        serializer = BookingCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        artist_id = data.pop("artist_id")
        rate_id = data.pop("rate_id")
        artist = get_object_or_404(public_artists(), public_id=artist_id)
        rate = get_object_or_404(Rate, public_id=rate_id, artist=artist)
        try:
            booking = create_booking(
                client=request.user,
                artist=artist,
                rate=rate,
                booking_data=data,
            )
        except BookingConflictError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        except BookingDomainError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            BookingDetailSerializer(booking, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )


class BookingDetailViewV2(AuthenticatedBookingView):
    @extend_schema(responses={200: BookingDetailSerializer, 404: None})
    def get(self, request, public_id):
        booking = get_object_or_404(
            self.participant_bookings(request.user),
            public_id=public_id,
        )
        return Response(
            BookingDetailSerializer(booking, context={"request": request}).data
        )


class BookingDecisionView(AuthenticatedBookingView):
    @extend_schema(
        request=BookingDecisionSerializer,
        responses={200: BookingDetailSerializer, 409: None},
    )
    def post(self, request, public_id):
        serializer = BookingDecisionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        booking = get_object_or_404(
            Booking.objects.select_related("artist__user", "client"),
            public_id=public_id,
            artist__user=request.user,
        )
        try:
            booking = decide_booking(
                booking=booking,
                actor=request.user,
                decision=serializer.validated_data["decision"],
                reason=serializer.validated_data.get("reason", ""),
            )
        except (BookingDomainError, BookingConflictError) as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        return Response(
            BookingDetailSerializer(booking, context={"request": request}).data
        )


class BookingCancellationView(AuthenticatedBookingView):
    @extend_schema(
        request=BookingCancellationSerializer,
        responses={200: BookingDetailSerializer, 409: None},
    )
    def post(self, request, public_id):
        serializer = BookingCancellationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        booking = get_object_or_404(
            self.participant_bookings(request.user),
            public_id=public_id,
        )
        try:
            booking = cancel_booking(
                booking=booking,
                actor=request.user,
                reason=serializer.validated_data["reason"],
            )
        except BookingDomainError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        return Response(
            BookingDetailSerializer(booking, context={"request": request}).data
        )
