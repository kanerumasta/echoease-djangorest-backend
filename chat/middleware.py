from urllib.parse import parse_qs

from channels.db import database_sync_to_async
from channels.middleware import BaseMiddleware
from django.contrib.auth.models import AnonymousUser

from .services import consume_websocket_ticket


@database_sync_to_async
def ticket_user(raw_token):
    return consume_websocket_ticket(raw_token) or AnonymousUser()


class WebSocketTicketAuthMiddleware(BaseMiddleware):
    async def __call__(self, scope, receive, send):
        query = parse_qs(scope.get("query_string", b"").decode("ascii", errors="ignore"))
        values = query.get("ticket", [])
        scope["user"] = await ticket_user(values[0] if len(values) == 1 else None)
        return await super().__call__(scope, receive, send)


# Compatibility import for deployments that still reference the old class name.
TokenAuthMiddleware = WebSocketTicketAuthMiddleware
