from django.urls import path

from .v2_views import (
    AccountModerationView,
    ArtistReviewListView,
    ArtistReviewSummaryView,
    ContentReportCreateView,
    DisputeCancelView,
    DisputeDetailView,
    DisputeListCreateView,
    EvidenceDownloadView,
    EvidenceUploadView,
    ModerationContentDecisionView,
    ModerationContentReportListView,
    ModerationDisputeListView,
    ModerationDisputeResolutionView,
    ReputationEventListView,
    ReviewCreateView,
)


app_name = "trust_v2"

urlpatterns = [
    path("disputes/", DisputeListCreateView.as_view(), name="disputes"),
    path("disputes/<uuid:public_id>/", DisputeDetailView.as_view(), name="dispute-detail"),
    path("disputes/<uuid:public_id>/cancel/", DisputeCancelView.as_view(), name="dispute-cancel"),
    path("disputes/<uuid:public_id>/evidence/", EvidenceUploadView.as_view(), name="evidence-upload"),
    path(
        "disputes/<uuid:public_id>/evidence/<uuid:evidence_id>/download/",
        EvidenceDownloadView.as_view(),
        name="evidence-download",
    ),
    path("reviews/", ReviewCreateView.as_view(), name="review-create"),
    path("artists/<uuid:public_id>/reviews/", ArtistReviewListView.as_view(), name="artist-reviews"),
    path(
        "artists/<uuid:public_id>/reviews/summary/",
        ArtistReviewSummaryView.as_view(),
        name="artist-review-summary",
    ),
    path("reports/", ContentReportCreateView.as_view(), name="report-create"),
    path("reputation/", ReputationEventListView.as_view(), name="reputation-events"),
    path(
        "moderation/accounts/<uuid:public_id>/actions/",
        AccountModerationView.as_view(),
        name="moderation-account-action",
    ),
    path("moderation/disputes/", ModerationDisputeListView.as_view(), name="moderation-disputes"),
    path(
        "moderation/disputes/<uuid:public_id>/resolve/",
        ModerationDisputeResolutionView.as_view(),
        name="moderation-dispute-resolve",
    ),
    path(
        "moderation/reports/",
        ModerationContentReportListView.as_view(),
        name="moderation-reports",
    ),
    path(
        "moderation/reports/<uuid:public_id>/decision/",
        ModerationContentDecisionView.as_view(),
        name="moderation-report-decision",
    ),
]
