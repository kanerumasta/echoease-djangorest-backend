from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from identity.authentication import SessionJWTAuthentication

from .services import (
    delete_notification,
    mark_all_notifications_read,
    mark_notification_read,
    visible_notifications,
)
from .v2_serializers import NotificationReadAllResponseSerializer, NotificationSerializerV2


class NotificationPagination(PageNumberPagination):
    page_size = 30
    page_size_query_param = "page_size"
    max_page_size = 100


class AuthenticatedNotificationView(APIView):
    authentication_classes = [SessionJWTAuthentication]
    permission_classes = [IsAuthenticated]


class NotificationListView(AuthenticatedNotificationView):
    @extend_schema(responses=NotificationSerializerV2(many=True))
    def get(self, request):
        notifications = visible_notifications(request.user).select_related(
            "booking", "chat_message"
        )
        unread = request.query_params.get("unread")
        if unread == "true":
            notifications = notifications.filter(is_read=False)
        elif unread not in (None, "false"):
            return Response(
                {"detail": "unread must be true or false."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        paginator = NotificationPagination()
        page = paginator.paginate_queryset(notifications, request)
        return paginator.get_paginated_response(
            NotificationSerializerV2(page, many=True).data
        )


class NotificationDetailView(AuthenticatedNotificationView):
    def get_object(self, user, public_id):
        return get_object_or_404(visible_notifications(user), public_id=public_id)

    @extend_schema(responses=NotificationSerializerV2)
    def get(self, request, public_id):
        return Response(NotificationSerializerV2(self.get_object(request.user, public_id)).data)

    @extend_schema(request=None, responses=NotificationSerializerV2)
    def patch(self, request, public_id):
        notification = mark_notification_read(self.get_object(request.user, public_id))
        return Response(NotificationSerializerV2(notification).data)

    @extend_schema(responses={204: None})
    def delete(self, request, public_id):
        delete_notification(self.get_object(request.user, public_id))
        return Response(status=status.HTTP_204_NO_CONTENT)


class NotificationReadAllView(AuthenticatedNotificationView):
    @extend_schema(request=None, responses=NotificationReadAllResponseSerializer)
    def post(self, request):
        return Response({"marked_read": mark_all_notifications_read(request.user)})
