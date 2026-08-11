from django.urls import path

from .v2_views import (
    CurrentApplicationView,
    ApplicationMediaDownloadView,
    CurrentArtistView,
    CurrentPortfolioItemDetailView,
    CurrentPortfolioItemListView,
    CurrentRateDetailView,
    CurrentRateListView,
    FollowArtistView,
    GenreListView,
    ModerationApplicationDecisionView,
    ModerationApplicationListView,
    PayoutAccountView,
    PortfolioMediaDeleteView,
    PortfolioMediaDownloadView,
    PortfolioMediaUploadView,
    PublicArtistDetailView,
    PublicArtistListView,
    PublicPortfolioView,
    WithdrawApplicationView,
)


app_name = "artists_v2"

urlpatterns = [
    path("", PublicArtistListView.as_view(), name="list"),
    path("genres/", GenreListView.as_view(), name="genres"),
    path("application/", CurrentApplicationView.as_view(), name="application"),
    path(
        "application/<uuid:public_id>/media/<str:field_name>/",
        ApplicationMediaDownloadView.as_view(),
        name="application-media",
    ),
    path(
        "application/withdraw/",
        WithdrawApplicationView.as_view(),
        name="application-withdraw",
    ),
    path(
        "moderation/applications/",
        ModerationApplicationListView.as_view(),
        name="moderation-applications",
    ),
    path(
        "moderation/applications/<uuid:public_id>/decision/",
        ModerationApplicationDecisionView.as_view(),
        name="moderation-application-decision",
    ),
    path("me/", CurrentArtistView.as_view(), name="me"),
    path("me/payout/", PayoutAccountView.as_view(), name="payout"),
    path("me/rates/", CurrentRateListView.as_view(), name="rates"),
    path(
        "me/rates/<uuid:public_id>/",
        CurrentRateDetailView.as_view(),
        name="rate-detail",
    ),
    path(
        "me/portfolio/items/",
        CurrentPortfolioItemListView.as_view(),
        name="portfolio-items",
    ),
    path(
        "me/portfolio/items/<uuid:public_id>/",
        CurrentPortfolioItemDetailView.as_view(),
        name="portfolio-item-detail",
    ),
    path(
        "me/portfolio/media/",
        PortfolioMediaUploadView.as_view(),
        name="portfolio-media-upload",
    ),
    path(
        "me/portfolio/media/<uuid:public_id>/",
        PortfolioMediaDeleteView.as_view(),
        name="portfolio-media-delete",
    ),
    path(
        "portfolio/media/<uuid:public_id>/",
        PortfolioMediaDownloadView.as_view(),
        name="portfolio-media-download",
    ),
    path("<uuid:public_id>/", PublicArtistDetailView.as_view(), name="detail"),
    path(
        "<uuid:public_id>/portfolio/",
        PublicPortfolioView.as_view(),
        name="portfolio",
    ),
    path("<uuid:public_id>/follow/", FollowArtistView.as_view(), name="follow"),
]
