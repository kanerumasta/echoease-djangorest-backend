# Messaging and notifications v2

## Security model

- REST endpoints use the revocable `SessionJWTAuthentication` session model.
- Conversation lookups are always scoped to the authenticated participant.
- Direct conversations have a stable pair key, preventing duplicate rooms.
- Message bodies and ownership are immutable. Each send requires an idempotency key.
- A block by either participant disables new sends until the blocker removes it.
- Archiving is per participant; it never deletes the other participant's history.
- Notifications are durable, owner-scoped, soft-deleted, and serialize only an explicit
  allowlist. Chat notifications do not copy message bodies.
- WebSocket connections require an allowed Origin and a 60-second, single-use ticket tied
  to an active authentication session. Raw JWTs are never placed in WebSocket URLs.

## REST flow

1. Create or retrieve a direct conversation with
   `POST /api/v2/messaging/conversations/` and a user `participant_id`.
2. Send with `POST /api/v2/messaging/conversations/{code}/messages/`:

   ```json
   {
     "content": "Hello",
     "idempotency_key": "device-generated-unique-key"
   }
   ```

3. Use a fresh idempotency key for each logical message. Retrying the same request with the
   same key returns the original message without creating another notification.
4. Mark incoming messages read with
   `POST /api/v2/messaging/conversations/{code}/read/`.
5. Read durable notification state from `GET /api/v2/notifications/`. Clients must resync
   through HTTP after reconnecting because WebSocket delivery is intentionally best-effort.

## WebSocket flow

1. While authenticated, call `POST /api/v2/messaging/ws-ticket/`.
2. Within 60 seconds, connect to one socket using the returned ticket:
   - Chat: `wss://host/ws/chat/{conversation-code}/?ticket={ticket}`
   - Notifications: `wss://host/ws/notification/?ticket={ticket}`
3. Obtain a separate ticket for every socket or reconnect attempt.
4. Send chat frames as JSON with `content` and `idempotency_key`. The connection allows five
   send attempts per ten seconds; the REST API has a configurable per-user throttle.

## AI extension boundary

The schema reserves `Conversation.kind = ai` and `Message.kind = assistant`, but AI sending
is disabled. A future AI module must use a dedicated service identity, explicit user consent,
redaction, retention controls, model/vendor audit metadata, and an allowlisted context builder.
Private conversations must never be used as implicit model context or training data.

## Operations

- Production uses Redis for the channel layer; all application instances must share it.
- Run Celery beat so expired WebSocket tickets are removed by
  `chat.tasks.cleanup_websocket_tickets`.
- Configure `API_MESSAGING_SEND_RATE` and `API_WEBSOCKET_TICKET_RATE` for the expected load.
- Track 401/403/429 WebSocket and REST outcomes, notification delivery lag, Redis failures,
  and message-send error rates. Never log message content or ticket values.
