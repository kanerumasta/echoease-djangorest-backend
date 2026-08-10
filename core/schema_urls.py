from django.urls import include, path


urlpatterns = [
    path("api/v2/auth/", include("identity.urls")),
    path("api/v2/users/", include("users.v2_urls")),
]
