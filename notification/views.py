from django.shortcuts import get_object_or_404
from rest_framework import pagination, status
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework.views import APIView

from .serializers import NotificationSerializer
from .services import (
    delete_notification,
    mark_all_notifications_read,
    mark_notification_read,
    visible_notifications,
)


class NotificationPagination(pagination.PageNumberPagination):
    page_size = 6
    page_size_query_param = "page_size"
    max_page_size = 20


class NotificationView(APIView):
    pagination_class = NotificationPagination

    def get(self, request, id=None):
        notifications = visible_notifications(request.user).select_related(
            "booking", "chat_message"
        )
        if id is not None:
            notification = get_object_or_404(notifications, id=id)
            return Response(NotificationSerializer(notification).data)
        if request.GET.get("new", "false").lower() == "true":
            notifications = notifications.filter(is_read=False)
            if request.GET.get("count", "false").lower() == "true":
                return Response({"notifications_count": notifications.count()})
        elif request.GET.get("old", "false").lower() == "true":
            notifications = notifications.filter(is_read=True)
            paginator = self.pagination_class()
            page = paginator.paginate_queryset(notifications, request)
            return paginator.get_paginated_response(NotificationSerializer(page, many=True).data)
        return Response(NotificationSerializer(notifications, many=True).data)

    def patch(self, request, notif_id):
        notification = get_object_or_404(
            visible_notifications(request.user),
            id=notif_id,
        )
        mark_notification_read(notification)
        return Response(status=status.HTTP_204_NO_CONTENT)

    def delete(self, request, notif_id):
        notification = get_object_or_404(
            visible_notifications(request.user),
            id=notif_id,
        )
        delete_notification(notification)
        return Response(status=status.HTTP_204_NO_CONTENT)


class NotificationsView(APIView):
    def get(self, request, *args, **kwargs):
        return Response(NotificationSerializer(visible_notifications(request.user), many=True).data)


@api_view(["POST"])
def mark_all_as_read(request):
    mark_all_notifications_read(request.user)
    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(["POST"])
def clear_all_old_notifications(request):
    for notification in visible_notifications(request.user).filter(is_read=True):
        delete_notification(notification)
    return Response(status=status.HTTP_204_NO_CONTENT)
