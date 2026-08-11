from django.db.models import Avg, Count, Q
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import AllowAny, BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from artists.models import Artist, PortfolioItem
from booking.models import Booking
from identity.authentication import SessionJWTAuthentication
from media_security.delivery import secure_file_response
from media_security.models import MediaScanStatus
from media_security.services import safe_download_name
from review.models import Review
from review.services import ReviewDomainError, create_review
from users.models import UserAccount

from .models import ContentReport, Dispute, DisputeEvidence, ReputationEvent
from .services import (
    TrustDomainError,
    add_evidence,
    cancel_dispute,
    create_content_report,
    create_dispute,
    moderate_account,
    moderate_portfolio_item,
    resolve_dispute,
    user_is_dispute_participant,
    visible_disputes,
)
from .v2_serializers import (
    AccountModerationActionSerializer,
    AccountModerationCommandSerializer,
    ContentDecisionSerializer,
    ContentReportCreateSerializer,
    ContentReportSerializer,
    DisputeCreateSerializer,
    DisputeResolutionSerializer,
    DisputeSerializerV2,
    EvidenceSerializer,
    EvidenceUploadSerializer,
    ReputationEventSerializer,
    ReviewCreateSerializer,
    ReviewPublicSerializer,
    ReviewSummarySerializer,
)


class TrustPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 50


class TrustAPIView(APIView):
    authentication_classes = [SessionJWTAuthentication]
    permission_classes = [IsAuthenticated]


class IsModerator(BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.is_moderator)


def _dispute_queryset(user):
    return visible_disputes(user).select_related(
        "booking", "opened_by", "subject_user", "moderator", "refund"
    ).prefetch_related("evidences__uploaded_by")


class DisputeListCreateView(TrustAPIView):
    @extend_schema(responses=DisputeSerializerV2(many=True))
    def get(self, request):
        paginator = TrustPagination()
        page = paginator.paginate_queryset(_dispute_queryset(request.user), request)
        return paginator.get_paginated_response(
            DisputeSerializerV2(page, many=True, context={"request": request}).data
        )

    @extend_schema(request=DisputeCreateSerializer, responses={201: DisputeSerializerV2})
    def post(self, request):
        serializer = DisputeCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        booking = get_object_or_404(
            Booking.objects.filter(
                Q(client=request.user) | Q(artist__user=request.user)
            ),
            public_id=serializer.validated_data["booking_id"],
        )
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
            DisputeSerializerV2(dispute, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )


class DisputeDetailView(TrustAPIView):
    @extend_schema(responses={200: DisputeSerializerV2, 404: None})
    def get(self, request, public_id):
        dispute = get_object_or_404(_dispute_queryset(request.user), public_id=public_id)
        return Response(DisputeSerializerV2(dispute, context={"request": request}).data)


class DisputeCancelView(TrustAPIView):
    @extend_schema(request=None, responses={200: DisputeSerializerV2, 409: None})
    def post(self, request, public_id):
        dispute = get_object_or_404(_dispute_queryset(request.user), public_id=public_id)
        try:
            dispute = cancel_dispute(dispute=dispute, actor=request.user)
        except TrustDomainError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        return Response(DisputeSerializerV2(dispute, context={"request": request}).data)


class EvidenceUploadView(TrustAPIView):
    @extend_schema(request=EvidenceUploadSerializer, responses={201: EvidenceSerializer})
    def post(self, request, public_id):
        dispute = get_object_or_404(_dispute_queryset(request.user), public_id=public_id)
        serializer = EvidenceUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            evidence = add_evidence(
                dispute=dispute,
                uploaded_by=request.user,
                **serializer.validated_data,
            )
        except TrustDomainError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        return Response(
            EvidenceSerializer(evidence, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )


class EvidenceDownloadView(TrustAPIView):
    @extend_schema(responses={(200, "application/octet-stream"): bytes, 404: None})
    def get(self, request, public_id, evidence_id):
        dispute = get_object_or_404(_dispute_queryset(request.user), public_id=public_id)
        evidence = get_object_or_404(
            DisputeEvidence,
            dispute=dispute,
            public_id=evidence_id,
            scan_status=MediaScanStatus.CLEAN,
        )
        return secure_file_response(
            evidence.file,
            filename=safe_download_name(f"evidence-{evidence.public_id}", evidence.file),
        )


class ModerationDisputeListView(APIView):
    authentication_classes = [SessionJWTAuthentication]
    permission_classes = [IsModerator]

    @extend_schema(responses=DisputeSerializerV2(many=True))
    def get(self, request):
        queryset = _dispute_queryset(request.user)
        requested_status = request.query_params.get("status")
        if requested_status:
            if requested_status not in Dispute.Status.values:
                return Response({"detail": "Invalid status filter."}, status=400)
            queryset = queryset.filter(status=requested_status)
        paginator = TrustPagination()
        page = paginator.paginate_queryset(queryset, request)
        return paginator.get_paginated_response(
            DisputeSerializerV2(page, many=True, context={"request": request}).data
        )


class ModerationDisputeResolutionView(APIView):
    authentication_classes = [SessionJWTAuthentication]
    permission_classes = [IsModerator]

    @extend_schema(request=DisputeResolutionSerializer, responses={200: DisputeSerializerV2})
    def post(self, request, public_id):
        serializer = DisputeResolutionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        dispute = get_object_or_404(Dispute, public_id=public_id)
        try:
            dispute = resolve_dispute(
                dispute=dispute,
                moderator=request.user,
                resolution_code=serializer.validated_data["resolution_code"],
                resolution=serializer.validated_data["resolution"],
                penalty_points=serializer.validated_data.get("penalty_points"),
                payment_public_id=serializer.validated_data.get("payment_id"),
                refund_amount=serializer.validated_data.get("refund_amount"),
            )
        except TrustDomainError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        return Response(DisputeSerializerV2(dispute, context={"request": request}).data)


class ContentReportCreateView(TrustAPIView):
    @extend_schema(request=ContentReportCreateSerializer, responses={201: ContentReportSerializer})
    def post(self, request):
        serializer = ContentReportCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        item = get_object_or_404(PortfolioItem, public_id=serializer.validated_data["item_id"])
        try:
            report = create_content_report(
                portfolio_item=item,
                reporter=request.user,
                reason=serializer.validated_data["reason"],
                description=serializer.validated_data.get("description", ""),
            )
        except TrustDomainError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        return Response(ContentReportSerializer(report).data, status=status.HTTP_201_CREATED)


class ModerationContentReportListView(APIView):
    authentication_classes = [SessionJWTAuthentication]
    permission_classes = [IsModerator]

    @extend_schema(responses=ContentReportSerializer(many=True))
    def get(self, request):
        reports = ContentReport.objects.select_related(
            "portfolio_item", "reporter", "moderator"
        )
        paginator = TrustPagination()
        page = paginator.paginate_queryset(reports, request)
        return paginator.get_paginated_response(ContentReportSerializer(page, many=True).data)


class ModerationContentDecisionView(APIView):
    authentication_classes = [SessionJWTAuthentication]
    permission_classes = [IsModerator]

    @extend_schema(request=ContentDecisionSerializer, responses={200: ContentReportSerializer})
    def post(self, request, public_id):
        serializer = ContentDecisionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        report = get_object_or_404(
            ContentReport.objects.select_related("portfolio_item"),
            public_id=public_id,
        )
        try:
            moderate_portfolio_item(
                portfolio_item=report.portfolio_item,
                moderator=request.user,
                decision=serializer.validated_data["decision"],
                note=serializer.validated_data["note"],
            )
        except TrustDomainError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        report.refresh_from_db()
        return Response(ContentReportSerializer(report).data)


class ReputationEventListView(TrustAPIView):
    @extend_schema(responses=ReputationEventSerializer(many=True))
    def get(self, request):
        events = ReputationEvent.objects.filter(user=request.user).select_related(
            "booking", "dispute"
        )
        paginator = TrustPagination()
        page = paginator.paginate_queryset(events, request)
        return paginator.get_paginated_response(ReputationEventSerializer(page, many=True).data)


class AccountModerationView(APIView):
    authentication_classes = [SessionJWTAuthentication]
    permission_classes = [IsModerator]

    @extend_schema(
        request=AccountModerationCommandSerializer,
        responses={201: AccountModerationActionSerializer},
    )
    def post(self, request, public_id):
        serializer = AccountModerationCommandSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        target = get_object_or_404(UserAccount, public_id=public_id)
        try:
            action = moderate_account(
                target_user=target,
                moderator=request.user,
                action=serializer.validated_data["action"],
                reason=serializer.validated_data["reason"],
                idempotency_key=request.headers.get("Idempotency-Key", ""),
            )
        except TrustDomainError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        return Response(
            AccountModerationActionSerializer(action).data,
            status=status.HTTP_201_CREATED,
        )


class ReviewCreateView(TrustAPIView):
    @extend_schema(request=ReviewCreateSerializer, responses={201: ReviewPublicSerializer})
    def post(self, request):
        serializer = ReviewCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        booking = get_object_or_404(
            Booking,
            public_id=serializer.validated_data["booking_id"],
            client=request.user,
        )
        try:
            review = create_review(
                booking=booking,
                client=request.user,
                rating=serializer.validated_data["rating"],
                feedback=serializer.validated_data.get("feedback", ""),
            )
        except ReviewDomainError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        return Response(ReviewPublicSerializer(review).data, status=status.HTTP_201_CREATED)


class ArtistReviewListView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(responses=ReviewPublicSerializer(many=True))
    def get(self, request, public_id):
        artist = get_object_or_404(Artist, public_id=public_id)
        reviews = Review.objects.filter(
            booking__artist=artist,
            is_canonical=True,
        ).select_related("client", "booking")
        paginator = TrustPagination()
        page = paginator.paginate_queryset(reviews, request)
        return paginator.get_paginated_response(ReviewPublicSerializer(page, many=True).data)


class ArtistReviewSummaryView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(responses=ReviewSummarySerializer)
    def get(self, request, public_id):
        artist = get_object_or_404(Artist, public_id=public_id)
        summary = Review.objects.filter(
            booking__artist=artist,
            is_canonical=True,
        ).aggregate(
            average_rating=Avg("rating"), review_count=Count("pk")
        )
        return Response(ReviewSummarySerializer(summary).data)
