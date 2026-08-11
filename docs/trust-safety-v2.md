# Trust and Safety API v2

The trust boundary is mounted at `/api/v2/trust/`. It covers booking disputes,
private evidence, reviews, reputation history, content reports, and moderator
actions. User identity and the opposing party are always derived from the
authenticated user and booking; clients cannot submit either value.

## Dispute lifecycle

```text
open -> under_review -> escalated -> resolved
  |
  +-> cancelled (opener only, before review)
```

- Only the booking client or booked artist can open a dispute.
- The booking must be approved, cancelled, or completed.
- Each party can open at most one canonical dispute per booking.
- Participants can read only disputes in which they are the opener or subject.
- Only the opener can cancel, and only while the dispute is still open.
- Moderator resolution is terminal and replay-safe. Resolution actions include no
  action, warning, reputation penalty, suspension, partial refund, and full refund.
- Refund decisions call the secured financial refund command. A dispute stores the
  refund UUID, while payment status changes only after the authenticated provider
  callback succeeds.

## Evidence privacy

Evidence accepts only signature-matched JPEG, PNG, WebP, or PDF files up to 10 MB.
Files receive random storage names under the dispute UUID. API responses do not
expose the storage path. Downloads pass through a participant-or-moderator
authorization check and use attachment disposition.

Production object storage must keep the evidence bucket private and allow access
only through the backend or short-lived signed URLs. Do not configure
`dispute_evidences/` as a publicly listable prefix.

## Reviews and reputation

- Only the booking client can review a completed booking.
- One canonical, immutable review is allowed per booking.
- Rating is constrained to 1 through 5 in both validation and the database.
- An active dispute blocks review publication until it is resolved.
- Public review responses expose only author UUID and display name, never email,
  account flags, identity documents, or profile contact data.
- Reputation changes create immutable `ReputationEvent` records with an
  idempotency key, actor/source, reason, applied delta, and resulting score.
- Scores are clamped to 0 through 100. Successful normal booking payouts create a
  single completion event; cancellation compensation does not.

## Content and account moderation

Content reporting records reporter, reason, description, item, and timestamps.
Reporting does not automatically hide public content, preventing report abuse from
becoming a censorship mechanism. A moderator can dismiss the reports or soft-remove
the item. Removed content is excluded from public portfolio endpoints without
destroying evidence needed for appeals.

Warnings, suspensions, and unsuspensions require a moderator, reason, and
idempotency key. Each action is immutable and records both actor and target.
Non-superuser moderators cannot act on staff accounts or themselves.

## Main endpoints

| Method | Route | Access |
| --- | --- | --- |
| GET/POST | `/api/v2/trust/disputes/` | Participant |
| GET | `/api/v2/trust/disputes/<uuid>/` | Participant or moderator |
| POST | `/api/v2/trust/disputes/<uuid>/cancel/` | Opener |
| POST | `/api/v2/trust/disputes/<uuid>/evidence/` | Participant or moderator |
| GET | `/api/v2/trust/disputes/<uuid>/evidence/<uuid>/download/` | Participant or moderator |
| POST | `/api/v2/trust/reviews/` | Booking client |
| GET | `/api/v2/trust/artists/<uuid>/reviews/` | Public |
| GET | `/api/v2/trust/artists/<uuid>/reviews/summary/` | Public |
| POST | `/api/v2/trust/reports/` | Authenticated user |
| GET | `/api/v2/trust/reputation/` | Event owner |
| GET | `/api/v2/trust/moderation/disputes/` | Moderator |
| POST | `/api/v2/trust/moderation/disputes/<uuid>/resolve/` | Moderator |
| GET | `/api/v2/trust/moderation/reports/` | Moderator |
| POST | `/api/v2/trust/moderation/reports/<uuid>/decision/` | Moderator |
| POST | `/api/v2/trust/moderation/accounts/<uuid>/actions/` | Moderator |

## Migration and compatibility

Apply migrations in this order:

1. `artists.0016_secure_content_moderation`
2. `dispute.0011_secure_trust_domain`
3. `dispute.0012_account_moderation_actions`
4. `review.0003_secure_reviews`

Historical disputes and evidence receive UUIDs and derived participants. Legacy
duplicate disputes and reviews remain preserved as non-canonical records rather
than being deleted. Legacy dispute, review, report, refund-resolution, reputation,
and account-moderation endpoints now delegate to the same secured services.
