# Back-office and operations security

## Capability model

Back-office access is deny-by-default. Setting `is_staff=True` alone grants no console
access.

| Capability | Eligible accounts |
| --- | --- |
| Moderation | Active staff with role `moderator` or `admin` |
| Support conversations | Active staff marked `is_chat_support`, or explicitly granted `access_support_console` |
| Financial reporting | Active staff granted `view_financial_operations` |
| Refund approval | Moderators additionally granted `issue_refunds` |
| Administrator management and audit trail | Active superusers only |

Grant Django permissions through a controlled superuser workflow or deployment data
migration. Do not grant permissions merely by accepting a role name from a request.

## Security guarantees

- All object routes use public UUIDs. Legacy integer identifiers are not routed.
- Capability checks return 403 for authenticated unauthorized accounts and record a denied
  audit event.
- Moderators cannot inspect or moderate staff/superuser accounts; only a superuser can.
- Administrator edit/deactivation only accepts current superuser targets. Self-deactivation
  and deactivation of the final active superuser are rejected.
- Deactivation revokes v2 authentication sessions and preserves the user record.
- Refunds, dispute resolution, account moderation, content moderation, and support messages
  call their existing transactional domain services instead of mutating state directly.
- Support agents can only read conversations assigned to them. Superusers may inspect support
  conversations but cannot send unless they are a participant.
- Evidence and reported media are returned through authenticated, attachment-only download
  responses. Templates do not expose their storage URLs.
- Critical mutations are POST-only and protected by Django CSRF middleware.
- Admin sign-in failures are rate-limited by a keyed HMAC of IP address and submitted account
  identifier; the raw identifier is not stored in the cache key.
- Admin and back-office responses are private/no-store and carry a no-index header.

## Audit data

`BackofficeAuditEvent`, `UserLogs`, and `TransactionLogs` are append-only at the model and
queryset layers. Admin pages expose them as read-only. Back-office events contain public
identifiers, action/outcome, request identifier, source address, user agent, and an allowlisted
metadata object. They must never contain passwords, tokens, message bodies, evidence contents,
provider payloads, or full request bodies.

Audit retention must be defined in the production data-retention policy. Archival or erasure
must be performed through a separately reviewed compliance process, never through the
application admin.

## Production operations

- Set `DJANGO_PRODUCTION=True` so HTTPS redirect, HSTS, secure session cookies, and secure CSRF
  cookies are enabled.
- Production cache uses `REDIS_URL`; all instances must share it for effective login throttling.
- Configure `BACKOFFICE_LOGIN_MAX_ATTEMPTS` and `BACKOFFICE_LOGIN_WINDOW_SECONDS` for the
  organization’s incident-response policy.
- Leave `BACKOFFICE_TRUST_X_FORWARDED_FOR=False` unless a trusted reverse proxy strips incoming
  forwarding headers and writes the authoritative client address.
- Require MFA or identity-provider SSO for superuser and finance operators before production.
  Django's built-in password login alone is not an acceptable production control for these
  roles.
- Alert on repeated authorization denials, login throttling, refund failures, administrator
  lifecycle changes, and audit-write failures.
- Review staff privileges and inactive accounts on a recurring schedule.
