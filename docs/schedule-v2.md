# Availability and Scheduling API v2

The scheduling boundary is mounted at `/api/v2/schedule/`. Artists manage their
own scheduling policy, reusable weekly windows, and private blackout-date reasons.
Clients receive only resolved bookable windows for publicly eligible artists.

## Scheduling rules

- Days use the existing convention: Sunday is `0`, Monday is `1`, through
  Saturday as `6`.
- Weekly windows must start before they end and cannot overlap another window for
  that artist and day. Cross-midnight windows should be entered as two windows.
- An unavailable date overrides every weekly or legacy recurring window.
- Pending, awaiting-downpayment, and approved bookings remove their occupied time
  from public results. Cancelled, rejected, completed, and expired bookings do not.
- Booking buffers are applied before and after blocked bookings.
- Minimum notice is applied in the artist's IANA timezone and may trim the first
  available window.
- Dates beyond the artist's maximum advance window return no availability.
- Public calendar requests are limited to 31 days to bound query and response cost.

## Authorization policy

| Capability | Anonymous/client | Artist owner | Other artist |
| --- | --- | --- | --- |
| Read resolved public calendar | Yes | Yes | Yes |
| Read or change schedule policy | No | Own only | No |
| Create, update, or delete weekly windows | No | Own only | No |
| Read blackout reasons | No | Own only | No |
| Create or delete blackout dates | No | Own only | No |

Inactive, suspended, deactivated, unverified, and disabled artist accounts do not
have a public calendar. Public responses do not expose booking details, blackout
reasons, database IDs, or the identity of a client who occupies a time range.

## Endpoints

| Method | Route | Purpose |
| --- | --- | --- |
| GET | `/api/v2/schedule/artists/<artist-uuid>/calendar/` | Resolve public availability |
| GET/PATCH | `/api/v2/schedule/me/policy/` | Read or change owned scheduling policy |
| GET/POST | `/api/v2/schedule/me/availability/` | List or create weekly windows |
| PATCH/DELETE | `/api/v2/schedule/me/availability/<window-uuid>/` | Change or delete an owned window |
| GET/POST | `/api/v2/schedule/me/unavailable-dates/` | List or create owned blackout dates |
| DELETE | `/api/v2/schedule/me/unavailable-dates/<date-uuid>/` | Delete an owned blackout date |

The public calendar accepts `from=YYYY-MM-DD` and `days=1..31` and defaults to
14 days beginning on the artist's current local date.

## Concurrency and booking integration

Schedule mutations lock the artist row before conflict checks, preventing two
concurrent writes from both passing validation. Database constraints separately
enforce valid time ordering, exact-window uniqueness, and one blackout per date.

The calendar resolver is the source of truth for availability reads. The upcoming
booking-domain phase must call the same resolver inside a transaction and lock the
artist before creating a booking; a calendar response alone is not a reservation.

## Migration and compatibility

Migration `schedule.0002_secure_schedule_domain` assigns UUIDs, creates schedule
policies for existing artists, removes semantically duplicate legacy rows, and
adds database constraints. Legacy mutation endpoints now ignore caller-supplied
artist IDs and scope updates/deletes to the authenticated artist owner. Existing
authenticated legacy reads remain available while clients migrate to v2.
