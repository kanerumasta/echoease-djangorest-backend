# Users and Profiles API v2

The reengineered user boundary is mounted at `/api/v2/users/`. Authentication
uses the session-backed v2 authentication system.

## Role policy

| Role | Assignment | Authority |
| --- | --- | --- |
| Client | Registration default | Manage their own account/profile and apply as an artist |
| Artist | Approved artist workflow only | Client abilities plus artist-profile management |
| Moderator | Administrator assignment plus `is_staff` | Safety, disputes, reports, and user moderation |
| Administrator | Superuser-controlled assignment | Financial operations and administrator management |

Clients cannot write `role`, staff flags, verification state, suspension state,
email, reputation, or public identifiers through v2 profile APIs.

## Endpoints

| Method | Route | Purpose |
| --- | --- | --- |
| GET | `/api/v2/users/me/` | Private account data and capabilities |
| PATCH | `/api/v2/users/me/` | Update safe account fields |
| GET | `/api/v2/users/me/profile/` | Private contact, address, and preference data |
| PATCH | `/api/v2/users/me/profile/` | Update the authenticated user's profile |
| GET | `/api/v2/users/<public-uuid>/` | Minimal public profile when visibility permits |

## Privacy boundary

- Public URLs use opaque UUIDs rather than sequential database IDs.
- Email, phone, birth date, exact address, identity documents, permits, account
  state, and staff flags never appear in public v2 responses.
- Coarse location and social links are hidden until the owner explicitly opts in.
- Private profiles return only to the authenticated owner.
- Profile completion is calculated server-side and cannot be forced by clients.
- Legacy nested user serializers now use the same public allowlist for non-owners.

## Compatibility containment

Legacy artist submissions now create an `under_review` application. They no
longer create an Artist or elevate the user's role. Application lists are
staff-only, and artist/application edits require ownership or staff authority.

Financial operations, revenue data, and administrator-account management in
the custom admin require a superuser; ordinary staff moderators cannot access
them.
