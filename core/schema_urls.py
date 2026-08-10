from django.urls import include, path


urlpatterns = [
    path("api/v2/auth/", include("identity.urls")),
]
