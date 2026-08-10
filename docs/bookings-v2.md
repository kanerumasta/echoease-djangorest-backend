# Booking Lifecycle and Pricing API v2

The booking boundary is mounted at `/api/v2/bookings/`. It creates bookings only
from resolved artist availability and treats schedule validation as part of the
write transaction rather than trusting a previously rendered calendar.

## Lifecycle

```text
pending -> awaiting_downpayment -> approved -> completed
   |               |                 |
   +-> rejected    +-------> cancelled <---+
   +-> cancelled   +-------> expired
   +-> expired
```

- A client creates a `pending` request.
- Only the booked artist can accept or reject it. Rejection requires a reason.
- Acceptance moves it to `awaiting_downpayment` and starts a 48-hour payment
  deadline.
- Payment webhooks will move it to `approved`; payout completion will move it to
  `completed`. Those financial transitions remain server-controlled.
- The client or artist may cancel an active unpaid booking with a reason. A paid
  booking is routed to the financial cancellation/refund workflow instead.
- The expiration task locks each due booking and expires both unanswered requests
  and accepted requests whose payment window elapsed.
- Terminal-state decisions are idempotency-safe: repeating them returns a conflict
  and does not create duplicate state changes.

## Creation and conflict safety

Creating a booking locks the artist row before reloading the selected rate and
resolving availability. The request must fit completely inside one resolved
window after unavailable dates, notice periods, booking buffers, and blocking
bookings have been applied. This serializes competing v2 and contained legacy
creates for the same artist.

The database separately enforces time ordering, valid states, positive prices,
and uniqueness for identical active slots. These constraints are a final safety
net; the transactional overlap check also rejects partial overlaps.

## Immutable pricing

The chosen rate amount, name, description, and `PHP` currency are copied into the
booking when it is created. Later changes to the artist's rate cannot alter an
existing booking, refund calculation, downpayment amount, or payment balance.
The downpayment remains 20 percent of the booking snapshot.

## Authorization and privacy

| Capability | Client | Booked artist | Other user |
| --- | --- | --- | --- |
| Create a booking | Yes | Yes, except self-booking | Yes |
| Read booking details | Own booking | Own booking | No |
| Accept or reject | No | Pending own booking only | No |
| Cancel an unpaid active booking | Own booking | Own booking | No |
| Change amount, status, client, or snapshots | No | No | No |

V2 URLs use booking UUIDs. Responses expose only participant UUIDs and display
names—not email addresses, account state, or private profile data. Booking event
and address data is returned only to its participants. Random external booking
references replace predictable sequential references for newly created records.

## Endpoints

| Method | Route | Purpose |
| --- | --- | --- |
| GET/POST | `/api/v2/bookings/` | List participant bookings or create a request |
| GET | `/api/v2/bookings/<booking-uuid>/` | Read participant-only details |
| POST | `/api/v2/bookings/<booking-uuid>/decision/` | Artist accepts or rejects |
| POST | `/api/v2/bookings/<booking-uuid>/cancel/` | Participant cancels an unpaid booking |

Lists accept a validated `status` filter and `role=client|artist`, with bounded
pagination.

## Migration and compatibility

Migration `booking.0018_secure_booking_domain` assigns UUIDs, backfills rate
snapshots and payment deadlines, replaces blank references, adds lifecycle
timestamps and indexes, and expires newer exact duplicate active slots before
installing the uniqueness constraint.

Legacy creation now uses the same transactional availability service and ignores
server-controlled booking fields. Legacy accept/reject endpoints require the
booked artist rather than merely an authenticated user, cancellation lookup is
participant-scoped, sort fields are allowlisted, and invoice creation verifies
booking ownership and payment state.
