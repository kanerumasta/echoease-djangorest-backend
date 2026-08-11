from django.urls import path

from .v2_views import NotificationDetailView, NotificationListView, NotificationReadAllView


app_name = "notification_v2"

urlpatterns = [
    path("", NotificationListView.as_view(), name="list"),
    path("read-all/", NotificationReadAllView.as_view(), name="read-all"),
    path("<uuid:public_id>/", NotificationDetailView.as_view(), name="detail"),
]
