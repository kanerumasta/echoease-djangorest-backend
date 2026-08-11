from django.urls import path

from .v2_views import (
    ConversationBlockView,
    ConversationDetailViewV2,
    ConversationListCreateView,
    ConversationReadView,
    MessageListCreateView,
    WebSocketTicketView,
)


app_name = "chat_v2"

urlpatterns = [
    path("conversations/", ConversationListCreateView.as_view(), name="conversations"),
    path("conversations/<uuid:code>/", ConversationDetailViewV2.as_view(), name="detail"),
    path("conversations/<uuid:code>/messages/", MessageListCreateView.as_view(), name="messages"),
    path("conversations/<uuid:code>/read/", ConversationReadView.as_view(), name="read"),
    path("conversations/<uuid:code>/block/", ConversationBlockView.as_view(), name="block"),
    path("ws-ticket/", WebSocketTicketView.as_view(), name="ws-ticket"),
]
