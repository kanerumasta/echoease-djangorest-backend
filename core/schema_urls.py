from django.urls import include, path


urlpatterns = [
    path("api/v2/auth/", include("identity.urls")),
    path("api/v2/users/", include("users.v2_urls")),
    path("api/v2/artists/", include("artists.v2_urls")),
    path("api/v2/schedule/", include("schedule.v2_urls")),
    path("api/v2/bookings/", include("booking.v2_urls")),
    path("api/v2/payments/", include("payment.v2_urls")),
    path("api/v2/trust/", include("dispute.v2_urls")),
]
