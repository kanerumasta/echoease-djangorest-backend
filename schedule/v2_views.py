from datetime import date, timedelta
from zoneinfo import ZoneInfo

from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from artists.models import Artist
from artists.v2_views import public_artists
from identity.authentication import SessionJWTAuthentication

from .models import Availability, SchedulePolicy, UnavailableDate
from .services import (
    create_weekly_window,
    policy_for,
    resolved_windows_for_date,
    update_weekly_window,
)
from .v2_serializers import (
    PublicCalendarSerializer,
    SchedulePolicySerializer,
    UnavailableDateSerializerV2,
    WeeklyAvailabilitySerializer,
)


class AuthenticatedArtistScheduleView(APIView):
    authentication_classes = [SessionJWTAuthentication]
    permission_classes = [IsAuthenticated]

    def get_artist(self, user):
        return get_object_or_404(Artist.objects.select_related("user"), user=user)


class PublicCalendarView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(
        parameters=[
            OpenApiParameter("from", date, description="First date; defaults to today."),
            OpenApiParameter("days", int, description="Number of days, from 1 through 31."),
        ],
        responses=PublicCalendarSerializer,
    )
    def get(self, request, public_id):
        artist = get_object_or_404(public_artists(), public_id=public_id)
        policy = policy_for(artist)
        raw_start = request.query_params.get("from")
        try:
            start_date = (
                date.fromisoformat(raw_start)
                if raw_start
                else timezone.now().astimezone(ZoneInfo(policy.timezone)).date()
            )
        except ValueError:
            return Response(
                {"detail": "The from parameter must use YYYY-MM-DD."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            day_count = int(request.query_params.get("days", 14))
        except (TypeError, ValueError):
            day_count = 0
        if not 1 <= day_count <= 31:
            return Response(
                {"detail": "Days must be an integer from 1 through 31."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            requested_dates = [
                start_date + timedelta(days=index) for index in range(day_count)
            ]
        except OverflowError:
            return Response(
                {"detail": "The requested calendar range is invalid."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        payload = {
            "artist_id": artist.public_id,
            "timezone": policy.timezone,
            "minimum_notice_hours": policy.minimum_notice_hours,
            "maximum_advance_days": policy.maximum_advance_days,
            "buffer_minutes": policy.buffer_minutes,
            "days": [
                {
                    "date": target,
                    "windows": resolved_windows_for_date(artist, target),
                }
                for target in requested_dates
            ],
        }
        return Response(PublicCalendarSerializer(payload).data)


class SchedulePolicyView(AuthenticatedArtistScheduleView):
    def get_policy(self, artist):
        policy, _ = SchedulePolicy.objects.get_or_create(artist=artist)
        return policy

    @extend_schema(responses=SchedulePolicySerializer)
    def get(self, request):
        return Response(SchedulePolicySerializer(self.get_policy(self.get_artist(request.user))).data)

    @extend_schema(request=SchedulePolicySerializer, responses=SchedulePolicySerializer)
    def patch(self, request):
        policy = self.get_policy(self.get_artist(request.user))
        serializer = SchedulePolicySerializer(policy, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        policy = serializer.save()
        return Response(SchedulePolicySerializer(policy).data)


class WeeklyAvailabilityListView(AuthenticatedArtistScheduleView):
    @extend_schema(responses=WeeklyAvailabilitySerializer(many=True))
    def get(self, request):
        artist = self.get_artist(request.user)
        return Response(WeeklyAvailabilitySerializer(artist.availabilities.all(), many=True).data)

    @extend_schema(
        request=WeeklyAvailabilitySerializer,
        responses={201: WeeklyAvailabilitySerializer},
    )
    def post(self, request):
        artist = self.get_artist(request.user)
        serializer = WeeklyAvailabilitySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        window = create_weekly_window(
            artist=artist,
            validated_data=dict(serializer.validated_data),
        )
        return Response(
            WeeklyAvailabilitySerializer(window).data,
            status=status.HTTP_201_CREATED,
        )


class WeeklyAvailabilityDetailView(AuthenticatedArtistScheduleView):
    def get_window(self, user, public_id):
        return get_object_or_404(
            Availability.objects.select_related("artist"),
            public_id=public_id,
            artist__user=user,
        )

    @extend_schema(request=WeeklyAvailabilitySerializer, responses=WeeklyAvailabilitySerializer)
    def patch(self, request, public_id):
        window = self.get_window(request.user, public_id)
        serializer = WeeklyAvailabilitySerializer(window, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        window = update_weekly_window(
            window=window,
            validated_data=dict(serializer.validated_data),
        )
        return Response(WeeklyAvailabilitySerializer(window).data)

    @extend_schema(responses={204: None})
    def delete(self, request, public_id):
        self.get_window(request.user, public_id).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class UnavailableDateListView(AuthenticatedArtistScheduleView):
    @extend_schema(responses=UnavailableDateSerializerV2(many=True))
    def get(self, request):
        artist = self.get_artist(request.user)
        return Response(
            UnavailableDateSerializerV2(artist.unavailable_dates.all(), many=True).data
        )

    @extend_schema(
        request=UnavailableDateSerializerV2,
        responses={201: UnavailableDateSerializerV2, 409: None},
    )
    def post(self, request):
        artist = self.get_artist(request.user)
        serializer = UnavailableDateSerializerV2(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                Artist.objects.select_for_update().get(pk=artist.pk)
                blocked = serializer.save(artist=artist)
        except IntegrityError:
            return Response(
                {"detail": "This date is already unavailable."},
                status=status.HTTP_409_CONFLICT,
            )
        return Response(
            UnavailableDateSerializerV2(blocked).data,
            status=status.HTTP_201_CREATED,
        )


class UnavailableDateDetailView(AuthenticatedArtistScheduleView):
    @extend_schema(responses={204: None})
    def delete(self, request, public_id):
        blocked = get_object_or_404(
            UnavailableDate,
            public_id=public_id,
            artist__user=request.user,
        )
        blocked.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
