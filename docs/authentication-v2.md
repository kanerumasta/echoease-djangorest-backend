# Authentication API v2

The replacement authentication boundary is mounted at `/api/v2/auth/`. It
coexists with the legacy `/api/` authentication routes while web and mobile
clients migrate.

## Security model

- Accounts must be active, verified, not suspended, and not deactivated.
- Access tokens are short-lived JWTs containing a server-side session ID.
- Refresh tokens are opaque random values. Only SHA-256 hashes are stored.
- Every refresh rotates the token. Reuse of an older token revokes its entire
  token family.
- Revoking a session invalidates its access token immediately.
- Browser authentication uses isolated `HttpOnly` cookies and requires CSRF
  validation on unsafe requests.
- Mobile authentication returns bearer credentials and never sets browser
  cookies. Mobile apps must place the refresh token in OS secure storage.
- Authentication responses use `Cache-Control: no-store`.
- Authentication security events are append-only and store a keyed fingerprint
  instead of raw email addresses for failed or anonymous attempts.
- Verification and password-reset mail use a durable outbox with bounded retry,
  so an SMTP outage cannot discard an account action.

## Browser flow

1. `GET /api/v2/auth/csrf/` and retain the `csrftoken` cookie.
2. Send the returned token in `X-CSRFToken` when calling login, refresh, logout,
   or any authenticated unsafe endpoint.
3. Call `POST /api/v2/auth/login/` without `client_type`, or with
   `client_type: "web"`.
4. Send requests with credentials enabled. JavaScript never reads either auth
   token.

The access cookie is scoped to `/api/v2/`. The refresh cookie is scoped to
`/api/v2/auth/`.

## Mobile flow

Set `client_type` to `mobile`. Login and refresh responses contain:

```json
{
  "access_token": "short-lived-jwt",
  "refresh_token": "opaque-random-token",
  "token_type": "Bearer"
}
```

Send the access token as `Authorization: Bearer <access_token>`. Never place
mobile credentials in AsyncStorage or application logs.

## Endpoints

| Method | Route | Purpose |
| --- | --- | --- |
| GET | `/csrf/` | Initialize browser CSRF protection |
| POST | `/register/` | Create an inactive account and send verification |
| POST | `/verify-email/` | Activate a verified account using `uid` and `token` |
| POST | `/verify-email/resend/` | Resend verification without account enumeration |
| POST | `/login/` | Create a device session |
| POST | `/refresh/` | Rotate a refresh token and issue new credentials |
| POST | `/logout/` | Revoke one refresh session |
| GET | `/me/` | Return the minimal authenticated account shape |
| GET | `/sessions/` | List active device sessions |
| DELETE | `/sessions/<uuid>/` | Revoke an owned device session |
| POST | `/sessions/revoke-all/` | Revoke every session for the account |
| POST | `/password/change/` | Change password and revoke all sessions |
| POST | `/password/reset/` | Request a reset without account enumeration |
| POST | `/password/reset/confirm/` | Set a validated password using `uid` and `token` |

## Environment

The following variables control the v2 boundary:

```text
AUTH_V2_ACCESS_COOKIE=ee_v2_access
AUTH_V2_REFRESH_COOKIE=ee_v2_refresh
AUTH_V2_ACCESS_MINUTES=15
AUTH_V2_REFRESH_DAYS=7
AUTH_V2_COOKIE_SECURE=True
AUTH_V2_COOKIE_SAMESITE=Lax
AUTH_V2_FRONTEND_URL=https://app.example.com
```

Production must use HTTPS and `AUTH_V2_COOKIE_SECURE=True`.

Additional operational settings:

```text
AUTH_V2_SESSION_RETENTION_DAYS=30
AUTH_EMAIL_DELIVERY_SYNC=False
AUTH_EMAIL_MAX_ATTEMPTS=5
API_DOCS_ENABLED=False
```

Celery Beat dispatches queued account emails every minute and removes expired
or revoked sessions after their retention window. Operators can also run
`python manage.py cleanup_auth_sessions` manually.

## API contract

In development, Swagger UI is served at `/api/docs/` and the OpenAPI document
at `/api/schema/`. The committed `openapi-v2.yml` contains only the reengineered
v2 surface. Generate and strictly validate it with:

```powershell
python manage.py spectacular --urlconf core.schema_urls --validate --fail-on-warn --file openapi-v2.yml
```

## Database

Apply the session, audit-event, and email-delivery tables with:

```powershell
python manage.py migrate
```

Do not remove the legacy SimpleJWT blacklist tables until all clients have
migrated to v2.
