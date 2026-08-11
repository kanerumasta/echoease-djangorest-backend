import uuid

from django.core.paginator import Paginator
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework.views import APIView

from artists.models import Artist
from users.models import UserAccount

from .models import Conversation, Message
from .serializers import ConversationSerializer
from .services import (
    MessagingError,
    MessagingForbidden,
    archive_conversation,
    block_conversation,
    get_or_create_direct_conversation,
    mark_conversation_read,
    participant_conversations,
    send_message,
    unblock_conversation,
)


def _participant_conversation(user, code):
    return get_object_or_404(Conversation.objects.filter(participants=user), code=code)


def _legacy_messages_response(request, conversation):
    messages = conversation.messages.filter(mark_deleted=False).select_related("author").order_by("-created_at", "-pk")
    mark_conversation_read(conversation=conversation, user=request.user)
    paginator = Paginator(messages, 15)
    page_obj = paginator.get_page(request.GET.get("page", 1))
    return {
        "code": str(conversation.code),
        "messages": [
            {
                "id": str(message.public_id),
                "content": message.content,
                "author": {
                    "public_id": str(message.author.public_id),
                    "display_name": message.author.full_name,
                },
                "created_at": message.created_at,
                "is_read": message.is_read,
            }
            for message in reversed(page_obj.object_list)
        ],
        "has_next": page_obj.has_next(),
        "has_previous": page_obj.has_previous(),
        "current_page": page_obj.number,
        "total_pages": paginator.num_pages,
    }


class ConversationsView(APIView):
    def get(self, request):
        conversations = participant_conversations(request.user).exclude(messages__isnull=True)
        return Response(
            ConversationSerializer(
                conversations,
                many=True,
                context={"request": request},
            ).data
        )


class ConversationDetailView(APIView):
    def get(self, request, code):
        conversation = _participant_conversation(request.user, code)
        return Response(ConversationSerializer(conversation, context={"request": request}).data)

    def delete(self, request, code):
        archive_conversation(
            conversation=_participant_conversation(request.user, code),
            user=request.user,
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class ConversationView(APIView):
    def get(self, request, code=None, slug=None):
        if code:
            conversation = _participant_conversation(request.user, code)
        else:
            artist = get_object_or_404(Artist.objects.select_related("user"), slug=slug)
            try:
                conversation = get_or_create_direct_conversation(
                    actor=request.user,
                    other_user=artist.user,
                )
            except MessagingError as exc:
                return JsonResponse({"detail": str(exc)}, status=400)
        return JsonResponse(_legacy_messages_response(request, conversation))


class BlockUserView(APIView):
    def post(self, request, conversation_code, user_id):
        conversation = _participant_conversation(request.user, conversation_code)
        target = get_object_or_404(conversation.participants.exclude(pk=request.user.pk), pk=user_id)
        try:
            block_conversation(conversation=conversation, blocker=request.user)
        except MessagingError as exc:
            return Response({"message": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"message": f"{target.full_name} was blocked."})

    def get(self, request):
        conversations = Conversation.objects.filter(
            participants=request.user,
            blocks__blocker=request.user,
        ).distinct()
        return Response(
            ConversationSerializer(
                conversations,
                context={"request": request},
                many=True,
            ).data
        )


class UnblockUserView(APIView):
    def post(self, request):
        conversation = _participant_conversation(
            request.user,
            request.data.get("conversation_code"),
        )
        target = get_object_or_404(
            conversation.participants.exclude(pk=request.user.pk),
            pk=request.data.get("user_id"),
        )
        unblock_conversation(conversation=conversation, blocker=request.user)
        return Response({"message": f"{target.full_name} was unblocked."})


@api_view(["GET"])
def get_unread_messages_count(request):
    count = Message.objects.filter(
        conversation__participants=request.user,
        is_read=False,
        mark_deleted=False,
    ).exclude(author=request.user).count()
    return Response({"unread_messages_count": count})


@api_view(["POST"])
def set_conversation_read(request, code):
    conversation = _participant_conversation(request.user, code)
    mark_conversation_read(conversation=conversation, user=request.user)
    return Response(status=status.HTTP_204_NO_CONTENT)


class AdminChatSupportView(APIView):
    def _conversation(self, request):
        support = UserAccount.objects.filter(
            is_chat_support=True,
            is_active=True,
            is_suspended=False,
        ).first()
        if support is None:
            return None
        conversation = get_or_create_direct_conversation(
            actor=request.user,
            other_user=support,
        )
        if conversation.kind != Conversation.Kind.SUPPORT:
            conversation.kind = Conversation.Kind.SUPPORT
            conversation.save(update_fields=("kind", "updated_at"))
        return conversation

    def get(self, request):
        conversation = self._conversation(request)
        if conversation is None:
            return Response({"message": "No chat support agent is available."}, status=503)
        return Response(_legacy_messages_response(request, conversation))

    def post(self, request):
        conversation = self._conversation(request)
        if conversation is None:
            return Response({"message": "No chat support agent is available."}, status=503)
        try:
            message, _ = send_message(
                conversation=conversation,
                author=request.user,
                content=request.data.get("content", ""),
                idempotency_key=request.data.get("idempotency_key") or uuid.uuid4().hex,
            )
        except (MessagingError, MessagingForbidden) as exc:
            return Response({"message": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            {
                "id": str(message.public_id),
                "content": message.content,
                "author": {
                    "public_id": str(request.user.public_id),
                    "display_name": request.user.full_name,
                },
                "created_at": message.created_at,
                "is_read": message.is_read,
            },
            status=status.HTTP_201_CREATED,
        )
