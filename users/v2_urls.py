from django.urls import path

from .v2_views import CurrentProfileView, CurrentUserView, PublicUserDetailView


app_name = "users_v2"

urlpatterns = [
    path("me/", CurrentUserView.as_view(), name="me"),
    path("me/profile/", CurrentProfileView.as_view(), name="my-profile"),
    path("<uuid:public_id>/", PublicUserDetailView.as_view(), name="public-detail"),
]
