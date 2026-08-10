# Artists, Applications, Rates, and Portfolios API v2

The reengineered artist boundary is mounted at `/api/v2/artists/`. It keeps
application review, public discovery, artist-owned content, and payout data in
separate authorization boundaries.

## Application lifecycle

`under_review` is the only mutable state. An applicant may edit or withdraw an
application while it is under review. A moderator may approve or reject it;
rejection requires a reason. Decisions are transactional and cannot be repeated.

Approval creates one artist and portfolio, copies the approved profile and sample
media, assigns the server-controlled `artist` role, and records the reviewer and
review time. A rejected or withdrawn applicant may submit a new application, but
the database prevents more than one pending application per user.

## Authorization policy

| Capability | Anonymous | Client | Artist owner | Moderator |
| --- | --- | --- | --- | --- |
| Discover active artists and portfolios | Yes | Yes | Yes | Yes |
| Submit/manage own pending application | No | Yes | Yes | No special access |
| Review identity evidence and decide applications | No | No | No | Yes |
| Change artist profile, rates, portfolio, or payout account | No | No | Own only | No |
| Follow an eligible artist | No | Yes | Yes, except self | Yes |

Suspended, deactivated, unverified, inactive, or disabled artists are excluded
from public discovery.

## Endpoints

| Method | Route | Purpose |
| --- | --- | --- |
| GET | `/api/v2/artists/` | Paginated public discovery and search |
| GET | `/api/v2/artists/genres/` | Public genre list |
| GET | `/api/v2/artists/<public-uuid>/` | Public artist detail |
| GET | `/api/v2/artists/<public-uuid>/portfolio/` | Public portfolio |
| POST/DELETE | `/api/v2/artists/<public-uuid>/follow/` | Follow or unfollow |
| GET/POST/PATCH | `/api/v2/artists/application/` | Read, submit, or edit own application |
| POST | `/api/v2/artists/application/withdraw/` | Withdraw own pending application |
| GET | `/api/v2/artists/moderation/applications/` | Moderator review queue |
| POST | `/api/v2/artists/moderation/applications/<public-uuid>/decision/` | Approve or reject |
| GET/PATCH | `/api/v2/artists/me/` | Read or update owned artist profile |
| GET/PUT | `/api/v2/artists/me/payout/` | Read masked payout data or replace it |
| GET/POST | `/api/v2/artists/me/rates/` | List or create owned rates |
| PATCH/DELETE | `/api/v2/artists/me/rates/<public-uuid>/` | Change or delete owned rate |
| GET/POST | `/api/v2/artists/me/portfolio/items/` | List or create portfolio items |
| PATCH/DELETE | `/api/v2/artists/me/portfolio/items/<public-uuid>/` | Change or delete owned item |
| POST | `/api/v2/artists/me/portfolio/media/` | Upload validated image/video media |
| DELETE | `/api/v2/artists/me/portfolio/media/<public-uuid>/` | Delete owned media |

Discovery supports `q`, `genre`, `min_rate`, `max_rate`, `page`, and `page_size`.

## Sensitive data and files

- Public resources use UUIDs and expose a minimal user identity allowlist.
- Applications and identity documents are visible only to their owner or the
  moderation workflow; they never appear in public artist responses.
- Payout account numbers require the current password to replace, are encrypted
  at rest with Fernet, and return only the final four digits.
- `ENCRYPTION_KEY` is mandatory and validated during production startup.
  `DATA_ENCRYPTION_KEY_VERSION` records which key encrypted each value so a future
  controlled rotation can re-encrypt records before the old key is retired.
- Portfolio uploads enforce size, declared MIME type, and file signatures. The
  deployment should also use private/object storage, malware scanning, and a
  separate media domain before accepting untrusted production uploads.

## Migration and compatibility

Migration `artists.0015_secure_artist_domain` generates UUIDs and unique slugs,
backfills missing portfolios, moves legacy payout data into the encrypted payout
table, and then removes the legacy payout columns. Back up the database and
confirm `ENCRYPTION_KEY` before running it in an environment containing payout
data.

Legacy endpoints are contained for compatibility: submissions remain pending,
clients cannot elevate roles, and portfolio/rate/connection mutations are scoped
to the authenticated owner. New clients should use v2 exclusively.
