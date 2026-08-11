from django.contrib.auth import get_user_model
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from identity.authentication import SessionJWTAuthentication
from identity.services import account_can_authenticate

from .models import Conversation, Message
from .services import (
    MessagingConflict,
    MessagingError,
    MessagingForbidden,
    archive_conversation,
    block_conversation,
    get_or_create_direct_conversation,
    issue_websocket_ticket,
    mark_conversation_read,
    participant_conversations,
    send_message,
    unblock_conversation,
)
from .v2_serializers import (
    ConversationCreateSerializer,
    ConversationSerializerV2,
    MarkReadResponseSerializer,
    MessageCreateSerializer,
    MessageSerializerV2,
    WebSocketTicketResponseSerializer,
)


User = get_user_model()


class MessagingPagination(PageNumberPagination):
    page_size = 30
    page_size_query_param = "page_size"
    max_page_size = 100


class AuthenticatedMessagingView(APIView):
    authentication_classes = [SessionJWTAuthentication]
    permission_classes = [IsAuthenticated]

    def conversation(self, user, code):
        return get_object_or_404(
            Conversation.objects.filter(participants=user).prefetch_related("participants"),
            code=code,
        )


class ConversationListCreateView(AuthenticatedMessagingView):
    @extend_schema(responses=ConversationSerializerV2(many=True))
    def get(self, request):
        conversations = participant_conversations(request.user)
        paginator = MessagingPagination()
        page = paginator.paginate_queryset(conversations, request)
        return paginator.get_paginated_response(
            ConversationSerializerV2(
                page,
                many=True,
                context={"request": request},
            ).data
        )

    @extend_schema(
        request=ConversationCreateSerializer,
        responses={200: ConversationSerializerV2, 201: ConversationSerializerV2},
    )
    def post(self, request):
        serializer = ConversationCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        other_user = get_object_or_404(
            User.objects.filter(is_active=True),
            public_id=serializer.validated_data["participant_id"],
        )
        existed = Conversation.objects.filter(
            pair_key=Conversation.direct_pair_key(request.user.pk, other_user.pk)
        ).exists()
        try:
            conversation = get_or_create_direct_conversation(
                actor=request.user,
                other_user=other_user,
            )
        except MessagingError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            ConversationSerializerV2(
                conversation,
                context={"request": request},
            ).data,
            status=status.HTTP_200_OK if existed else status.HTTP_201_CREATED,
        )


class ConversationDetailViewV2(AuthenticatedMessagingView):
    @extend_schema(responses=ConversationSerializerV2)
    def get(self, request, code):
        conversation = self.conversation(request.user, code)
        return Response(
            ConversationSerializerV2(conversation, context={"request": request}).data
        )

    @extend_schema(responses={204: None})
    def delete(self, request, code):
        conversation = self.conversation(request.user, code)
        archive_conversation(conversation=conversation, user=request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MessageListCreateView(AuthenticatedMessagingView):
    @extend_schema(responses=MessageSerializerV2(many=True))
    def get(self, request, code):
        conversation = self.conversation(request.user, code)
        messages = (
            Message.objects.filter(conversation=conversation, mark_deleted=False)
            .select_related("author")
            .order_by("-created_at", "-pk")
        )
        paginator = MessagingPagination()
        page = paginator.paginate_queryset(messages, request)
        return paginator.get_paginated_response(MessageSerializerV2(page, many=True).data)

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "messaging_send"

    @extend_schema(
        request=MessageCreateSerializer,
        responses={200: MessageSerializerV2, 201: MessageSerializerV2},
    )
    def post(self, request, code):
        conversation = self.conversation(request.user, code)
        serializer = MessageCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            message, created = send_message(
                conversation=conversation,
                author=request.user,
                **serializer.validated_data,
            )
        except MessagingForbidden as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except MessagingConflict as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        except MessagingError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            MessageSerializerV2(message).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class ConversationReadView(AuthenticatedMessagingView):
    @extend_schema(request=None, responses=MarkReadResponseSerializer)
    def post(self, request, code):
        conversation = self.conversation(request.user, code)
        marked = mark_conversation_read(conversation=conversation, user=request.user)
        return Response({"marked_read": marked})


class ConversationBlockView(AuthenticatedMessagingView):
    @extend_schema(request=None, responses={204: None})
    def post(self, request, code):
        conversation = self.conversation(request.user, code)
        try:
            block_conversation(conversation=conversation, blocker=request.user)
        except MessagingError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(responses={204: None})
    def delete(self, request, code):
        conversation = self.conversation(request.user, code)
        unblock_conversation(conversation=conversation, blocker=request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)


class WebSocketTicketView(AuthenticatedMessagingView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "websocket_ticket"

    @extend_schema(request=None, responses={201: WebSocketTicketResponseSerializer})
    def post(self, request):
        try:
            ticket = issue_websocket_ticket(
                user=request.user,
                session_id=request.auth.get("sid"),
            )
        except MessagingForbidden as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_401_UNAUTHORIZED)
        return Response(
            {"ticket": ticket, "expires_in": 60},
            status=status.HTTP_201_CREATED,
        )
