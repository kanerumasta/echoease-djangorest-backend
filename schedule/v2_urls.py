from django.urls import path

from .v2_views import (
    PublicCalendarView,
    SchedulePolicyView,
    UnavailableDateDetailView,
    UnavailableDateListView,
    WeeklyAvailabilityDetailView,
    WeeklyAvailabilityListView,
)


app_name = "schedule_v2"

urlpatterns = [
    path("artists/<uuid:public_id>/calendar/", PublicCalendarView.as_view(), name="calendar"),
    path("me/policy/", SchedulePolicyView.as_view(), name="policy"),
    path("me/availability/", WeeklyAvailabilityListView.as_view(), name="availability"),
    path(
        "me/availability/<uuid:public_id>/",
        WeeklyAvailabilityDetailView.as_view(),
        name="availability-detail",
    ),
    path("me/unavailable-dates/", UnavailableDateListView.as_view(), name="unavailable-dates"),
    path(
        "me/unavailable-dates/<uuid:public_id>/",
        UnavailableDateDetailView.as_view(),
        name="unavailable-date-detail",
    ),
]
