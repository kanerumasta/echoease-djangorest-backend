from decimal import Decimal, InvalidOperation

from django.db.models import Q
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import AllowAny, BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from identity.authentication import SessionJWTAuthentication
from media_security.delivery import secure_file_response
from media_security.models import MediaScanStatus
from media_security.services import safe_download_name

from .models import (
    Artist,
    ArtistApplication,
    ArtistPayoutAccount,
    Genre,
    PortfolioItem,
    PortfolioItemMedia,
    Rate,
)
from .services import ApplicationDecisionError, decide_artist_application
from .v2_serializers import (
    ApplicationDecisionSerializer,
    ArtistApplicationModerationSerializer,
    ArtistApplicationOwnerSerializer,
    ArtistApplicationSubmissionSerializer,
    ArtistPublicSerializer,
    ArtistUpdateSerializer,
    GenreV2Serializer,
    PayoutAccountSerializer,
    PayoutAccountUpdateSerializer,
    PortfolioItemPublicSerializer,
    PortfolioItemWriteSerializer,
    PortfolioMediaPublicSerializer,
    PortfolioMediaUploadSerializer,
    RatePublicSerializer,
    RateWriteSerializer,
)


def public_artists():
    return Artist.objects.filter(
        status=Artist.Status.ACTIVE,
        user__is_active=True,
        user__is_verified=True,
        user__is_deactivated=False,
        user__is_suspended=False,
    ).select_related("user", "user__profile").prefetch_related(
        "genres", "artist_rates"
    )


class IsModerator(BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.is_moderator)


class AuthenticatedArtistAPIView(APIView):
    authentication_classes = [SessionJWTAuthentication]
    permission_classes = [IsAuthenticated]

    def get_artist(self, user):
        return get_object_or_404(Artist.objects.select_related("user"), user=user)


class ArtistPagination(PageNumberPagination):
    page_size = 12
    max_page_size = 50
    page_size_query_param = "page_size"


class GenreListView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(responses=GenreV2Serializer(many=True))
    def get(self, request):
        return Response(GenreV2Serializer(Genre.objects.order_by("name"), many=True).data)


class PublicArtistListView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(responses=ArtistPublicSerializer(many=True))
    def get(self, request):
        artists = public_artists()
        query = request.query_params.get("q", "").strip()
        if query:
            artists = artists.filter(
                Q(stage_name__icontains=query)
                | Q(user__first_name__icontains=query)
                | Q(user__last_name__icontains=query)
                | Q(genres__name__icontains=query)
            ).distinct()
        genre = request.query_params.get("genre")
        if genre:
            try:
                genre_id = int(genre)
            except (TypeError, ValueError):
                return Response(
                    {"detail": "Genre must be a valid integer ID."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            artists = artists.filter(genres__id=genre_id)
        try:
            minimum = request.query_params.get("min_rate")
            maximum = request.query_params.get("max_rate")
            if minimum is not None:
                artists = artists.filter(artist_rates__amount__gte=Decimal(minimum))
            if maximum is not None:
                artists = artists.filter(artist_rates__amount__lte=Decimal(maximum))
        except InvalidOperation:
            return Response(
                {"detail": "Rate filters must be valid decimal values."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        artists = artists.distinct().order_by("stage_name", "pk")
        paginator = ArtistPagination()
        page = paginator.paginate_queryset(artists, request)
        return paginator.get_paginated_response(
            ArtistPublicSerializer(page, many=True, context={"request": request}).data
        )


class PublicArtistDetailView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(responses={200: ArtistPublicSerializer, 404: None})
    def get(self, request, public_id):
        artist = get_object_or_404(public_artists(), public_id=public_id)
        return Response(ArtistPublicSerializer(artist, context={"request": request}).data)


class CurrentArtistView(AuthenticatedArtistAPIView):
    @extend_schema(responses=ArtistPublicSerializer)
    def get(self, request):
        return Response(
            ArtistPublicSerializer(
                self.get_artist(request.user), context={"request": request}
            ).data
        )

    @extend_schema(request=ArtistUpdateSerializer, responses=ArtistPublicSerializer)
    def patch(self, request):
        artist = self.get_artist(request.user)
        serializer = ArtistUpdateSerializer(artist, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        artist = serializer.save()
        return Response(ArtistPublicSerializer(artist, context={"request": request}).data)


class CurrentApplicationView(AuthenticatedArtistAPIView):
    def latest_application(self, user):
        return ArtistApplication.objects.filter(user=user).first()

    @extend_schema(responses={200: ArtistApplicationOwnerSerializer, 404: None})
    def get(self, request):
        application = self.latest_application(request.user)
        if application is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        return Response(ArtistApplicationOwnerSerializer(application).data)

    @extend_schema(
        request=ArtistApplicationSubmissionSerializer,
        responses={201: ArtistApplicationOwnerSerializer},
    )
    def post(self, request):
        if Artist.objects.filter(user=request.user).exists():
            return Response(
                {"detail": "This account already has an artist profile."},
                status=status.HTTP_409_CONFLICT,
            )
        profile = getattr(request.user, "profile", None)
        if profile is None or not profile.is_complete:
            return Response(
                {"detail": "Complete your profile before applying as an artist."},
                status=status.HTTP_409_CONFLICT,
            )
        if ArtistApplication.objects.filter(
            user=request.user,
            status=ArtistApplication.Status.UNDER_REVIEW,
        ).exists():
            return Response(
                {"detail": "An application is already under review."},
                status=status.HTTP_409_CONFLICT,
            )
        serializer = ArtistApplicationSubmissionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        application = serializer.save(user=request.user)
        return Response(
            ArtistApplicationOwnerSerializer(application).data,
            status=status.HTTP_201_CREATED,
        )

    @extend_schema(
        request=ArtistApplicationSubmissionSerializer,
        responses=ArtistApplicationOwnerSerializer,
    )
    def patch(self, request):
        application = ArtistApplication.objects.filter(
            user=request.user,
            status=ArtistApplication.Status.UNDER_REVIEW,
        ).first()
        if application is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        serializer = ArtistApplicationSubmissionSerializer(
            application,
            data=request.data,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)
        application = serializer.save()
        return Response(ArtistApplicationOwnerSerializer(application).data)


class WithdrawApplicationView(AuthenticatedArtistAPIView):
    @extend_schema(request=None, responses={204: None, 404: None})
    def post(self, request):
        application = ArtistApplication.objects.filter(
            user=request.user,
            status=ArtistApplication.Status.UNDER_REVIEW,
        ).first()
        if application is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        application.status = ArtistApplication.Status.WITHDRAWN
        application.save(update_fields=("status", "updated"))
        return Response(status=status.HTTP_204_NO_CONTENT)


class ModerationApplicationListView(APIView):
    authentication_classes = [SessionJWTAuthentication]
    permission_classes = [IsModerator]

    @extend_schema(responses=ArtistApplicationModerationSerializer(many=True))
    def get(self, request):
        applications = ArtistApplication.objects.filter(
            status=ArtistApplication.Status.UNDER_REVIEW
        ).select_related("user", "id_type").prefetch_related("genres")
        return Response(ArtistApplicationModerationSerializer(applications, many=True).data)


class ModerationApplicationDecisionView(APIView):
    authentication_classes = [SessionJWTAuthentication]
    permission_classes = [IsModerator]

    @extend_schema(
        request=ApplicationDecisionSerializer,
        responses={200: ArtistApplicationModerationSerializer, 409: None},
    )
    def post(self, request, public_id):
        serializer = ApplicationDecisionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        application = get_object_or_404(ArtistApplication, public_id=public_id)
        try:
            application = decide_artist_application(
                application,
                reviewer=request.user,
                decision=serializer.validated_data["decision"],
                reason=serializer.validated_data.get("reason", ""),
            )
        except ApplicationDecisionError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        return Response(ArtistApplicationModerationSerializer(application).data)


class PayoutAccountView(AuthenticatedArtistAPIView):
    @extend_schema(responses=PayoutAccountSerializer)
    def get(self, request):
        self.get_artist(request.user)
        payout = ArtistPayoutAccount.objects.filter(user=request.user).first()
        if payout is None:
            return Response(
                {
                    "configured": False,
                    "channel_code": "",
                    "account_holder_name": "",
                    "account_number_last_four": "",
                    "updated_at": None,
                }
            )
        return Response(PayoutAccountSerializer(payout).data)

    @extend_schema(
        request=PayoutAccountUpdateSerializer,
        responses=PayoutAccountSerializer,
    )
    def put(self, request):
        self.get_artist(request.user)
        serializer = PayoutAccountUpdateSerializer(
            data=request.data,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        payout = ArtistPayoutAccount.objects.filter(user=request.user).first()
        if payout is None:
            payout = ArtistPayoutAccount(user=request.user)
        payout.channel_code = serializer.validated_data["channel_code"]
        payout.account_holder_name = serializer.validated_data["account_holder_name"]
        payout.set_account_number(serializer.validated_data["account_number"])
        return Response(PayoutAccountSerializer(payout).data)


class CurrentRateListView(AuthenticatedArtistAPIView):
    @extend_schema(responses=RatePublicSerializer(many=True))
    def get(self, request):
        return Response(
            RatePublicSerializer(self.get_artist(request.user).artist_rates.all(), many=True).data
        )

    @extend_schema(request=RateWriteSerializer, responses={201: RatePublicSerializer})
    def post(self, request):
        artist = self.get_artist(request.user)
        serializer = RateWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        rate = serializer.save(artist=artist)
        return Response(RatePublicSerializer(rate).data, status=status.HTTP_201_CREATED)


class CurrentRateDetailView(AuthenticatedArtistAPIView):
    def get_rate(self, user, public_id):
        return get_object_or_404(Rate, public_id=public_id, artist__user=user)

    @extend_schema(request=RateWriteSerializer, responses=RatePublicSerializer)
    def patch(self, request, public_id):
        serializer = RateWriteSerializer(
            self.get_rate(request.user, public_id),
            data=request.data,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)
        return Response(RatePublicSerializer(serializer.save()).data)

    @extend_schema(responses={204: None})
    def delete(self, request, public_id):
        self.get_rate(request.user, public_id).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class PublicPortfolioView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(responses=PortfolioItemPublicSerializer(many=True))
    def get(self, request, public_id):
        artist = get_object_or_404(public_artists(), public_id=public_id)
        items = artist.portfolio.items.exclude(
            moderation_status=PortfolioItem.ModerationStatus.REMOVED
        ).prefetch_related("medias").order_by("-created_at", "-pk")
        return Response(
            PortfolioItemPublicSerializer(items, many=True, context={"request": request}).data
        )


class CurrentPortfolioItemListView(AuthenticatedArtistAPIView):
    @extend_schema(responses=PortfolioItemPublicSerializer(many=True))
    def get(self, request):
        artist = self.get_artist(request.user)
        return Response(
            PortfolioItemPublicSerializer(
                artist.portfolio.items.prefetch_related("medias"),
                many=True,
                context={"request": request},
            ).data
        )

    @extend_schema(
        request=PortfolioItemWriteSerializer,
        responses={201: PortfolioItemPublicSerializer},
    )
    def post(self, request):
        artist = self.get_artist(request.user)
        serializer = PortfolioItemWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        item = serializer.save(portfolio=artist.portfolio)
        return Response(
            PortfolioItemPublicSerializer(item, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )


class CurrentPortfolioItemDetailView(AuthenticatedArtistAPIView):
    def get_item(self, user, public_id):
        return get_object_or_404(
            PortfolioItem,
            public_id=public_id,
            portfolio__artist__user=user,
        )

    @extend_schema(
        request=PortfolioItemWriteSerializer,
        responses=PortfolioItemPublicSerializer,
    )
    def patch(self, request, public_id):
        serializer = PortfolioItemWriteSerializer(
            self.get_item(request.user, public_id),
            data=request.data,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)
        return Response(
            PortfolioItemPublicSerializer(
                serializer.save(), context={"request": request}
            ).data
        )

    @extend_schema(responses={204: None})
    def delete(self, request, public_id):
        self.get_item(request.user, public_id).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class PortfolioMediaUploadView(AuthenticatedArtistAPIView):
    @extend_schema(
        request=PortfolioMediaUploadSerializer,
        responses={201: PortfolioMediaPublicSerializer},
    )
    def post(self, request):
        serializer = PortfolioMediaUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        item = get_object_or_404(
            PortfolioItem,
            public_id=serializer.validated_data.pop("item_id"),
            portfolio__artist__user=request.user,
        )
        media = serializer.save(portfolio_item=item)
        return Response(
            PortfolioMediaPublicSerializer(media, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )


class PortfolioMediaDownloadView(APIView):
    authentication_classes = [SessionJWTAuthentication]
    permission_classes = [AllowAny]

    @extend_schema(responses={(200, "application/octet-stream"): bytes, 404: None})
    def get(self, request, public_id):
        media = get_object_or_404(
            PortfolioItemMedia.objects.select_related(
                "portfolio_item__portfolio__artist__user"
            ),
            public_id=public_id,
            scan_status=MediaScanStatus.CLEAN,
        )
        artist = media.portfolio_item.portfolio.artist
        is_owner = bool(
            request.user.is_authenticated and artist.user_id == request.user.pk
        )
        is_public = (
            media.portfolio_item.moderation_status != PortfolioItem.ModerationStatus.REMOVED
            and public_artists().filter(pk=artist.pk).exists()
        )
        if not is_owner and not is_public:
            return Response(status=status.HTTP_404_NOT_FOUND)
        return secure_file_response(
            media.file,
            filename=safe_download_name(f"portfolio-{media.public_id}", media.file),
            inline=True,
        )


class ApplicationMediaDownloadView(AuthenticatedArtistAPIView):
    allowed_fields = {
        "sample_video1", "sample_video2", "sample_video3",
        "award_image1", "award_image2", "award_image3", "front_id", "back_id",
    }

    @extend_schema(responses={(200, "application/octet-stream"): bytes, 404: None})
    def get(self, request, public_id, field_name):
        if field_name not in self.allowed_fields:
            return Response(status=status.HTTP_404_NOT_FOUND)
        application = get_object_or_404(
            ArtistApplication,
            public_id=public_id,
            media_scan_status=MediaScanStatus.CLEAN,
        )
        if application.user_id != request.user.pk and not request.user.is_moderator:
            return Response(status=status.HTTP_404_NOT_FOUND)
        field_file = getattr(application, field_name)
        return secure_file_response(
            field_file,
            filename=safe_download_name(
                f"application-{application.public_id}-{field_name}", field_file
            ),
        )


class PortfolioMediaDeleteView(AuthenticatedArtistAPIView):
    @extend_schema(responses={204: None})
    def delete(self, request, public_id):
        media = get_object_or_404(
            PortfolioItemMedia,
            public_id=public_id,
            portfolio_item__portfolio__artist__user=request.user,
        )
        media.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class FollowArtistView(AuthenticatedArtistAPIView):
    @extend_schema(request=None, responses={204: None})
    def post(self, request, public_id):
        artist = get_object_or_404(public_artists(), public_id=public_id)
        if artist.user_id == request.user.id:
            return Response(
                {"detail": "You cannot follow your own artist profile."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        artist.followers.add(request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(responses={204: None})
    def delete(self, request, public_id):
        artist = get_object_or_404(Artist, public_id=public_id)
        artist.followers.remove(request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)
