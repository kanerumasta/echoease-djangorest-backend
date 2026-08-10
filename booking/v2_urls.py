from django.urls import path

from .v2_views import (
    BookingCancellationView,
    BookingDecisionView,
    BookingDetailViewV2,
    BookingListCreateView,
)


app_name = "booking_v2"

urlpatterns = [
    path("", BookingListCreateView.as_view(), name="list-create"),
    path("<uuid:public_id>/", BookingDetailViewV2.as_view(), name="detail"),
    path("<uuid:public_id>/decision/", BookingDecisionView.as_view(), name="decision"),
    path("<uuid:public_id>/cancel/", BookingCancellationView.as_view(), name="cancel"),
]
