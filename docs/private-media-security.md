# Private media and upload security

## Classification

| Media | Classification | Storage | Delivery |
| --- | --- | --- | --- |
| Profile and business images | Public after account visibility checks | Public storage, opaque keys | Existing public profile APIs |
| Artist award images | Public after artist visibility checks | Public storage, opaque keys | Artist APIs |
| Portfolio images and videos | Moderated public content | Private storage | Controlled portfolio endpoint; removed and unscanned media returns 404 |
| Artist application samples and awards | Confidential review material | Private storage | Application owner or moderator only |
| Artist application identity documents | Restricted identity data | Private storage | Application owner or moderator only; forced download |
| Account IDs, permits, and verification documents | Restricted identity data | Private storage | No general API delivery endpoint |
| Dispute evidence | Restricted trust-and-safety data | Private storage | Dispute participants or authorized moderators only |

`MEDIA_URL` serves only the public storage root in development. `PRIVATE_MEDIA_ROOT`
must never be mounted by a web server, CDN, or static-file route.

## Upload invariants

- Object keys are random UUID values and never retain an original filename.
- JPEG, PNG, and WebP images are decoded with Pillow and constrained by byte and
  pixel limits. SVG is not accepted.
- PDF evidence requires a PDF header and an EOF marker. Portfolio/application
  video accepts MP4 or WebM signatures only.
- Client MIME values must agree with detected content when they are available.
- The configured malware scanner must return `clean`, `infected`, or `error`.
  Infected files and scanner failures fail closed.
- Application, portfolio, and dispute records expose media only in the `clean`
  scan state. `pending`, `rejected`, and `error` are quarantine states.
- File responses use `nosniff`, sandboxed content, private/no-store caching, and
  safe server-generated download names.
- Replaced and deleted database records schedule blob cleanup after transaction
  commit.
- Declared oversized request bodies are rejected before upload parsing. Production
  ingress must also enforce the same limit for chunked requests and slow uploads.

## Scanner adapter contract

Set `MEDIA_MALWARE_SCANNER` to an importable callable:

```python
def scan(file_object):
    # Stream file_object to ClamAV or the cloud scanning service.
    return "clean"  # or "infected" / "error"
```

The included `media_security.scanners.allow_validated_upload` adapter exists for
development only. Production settings refuse to start with it. Scanner adapters
must use timeouts, authenticate to the scanning service, avoid logging file
contents, and treat every ambiguous result as `error`.

## Deployment and legacy-file migration

1. Back up the database and both media stores.
2. Configure `PRIVATE_MEDIA_STORAGE_BACKEND` and ensure its bucket/directory has
   no public access. Keep public and private credentials/buckets separate.
3. Configure a real `MEDIA_MALWARE_SCANNER` and all size limits.
4. Apply database migrations.
5. Run a read-only inventory:

   ```bash
   python manage.py migrate_private_media --limit 100000
   ```

6. In a maintenance window, copy the legacy blobs, update database keys, and
   remove the old public copies. Do not omit `--delete-source`, because leftover
   legacy public objects remain reachable by anyone who knows their old key:

   ```bash
   python manage.py migrate_private_media --apply --delete-source --limit 100000
   ```

7. Scan all migrated/quarantined records. Retry transient scanner errors only
   after the scanner is healthy:

   ```bash
   python manage.py scan_pending_media --limit 100000
   python manage.py scan_pending_media --retry-errors --limit 100000
   ```

8. Verify that pending/error counts are zero, rejected objects cannot be
   downloaded, and the private storage origin is unreachable without backend
   credentials.

For S3-compatible production storage, install and pin the chosen backend, set
the public/private storage backend variables and their JSON options (for example,
distinct bucket names), enable bucket-level public-access
blocking on the private bucket, encryption at rest, versioning or recoverable
deletion, short credential lifetimes, and storage audit logs.

## Operations and retention

- Run `scan_pending_media` from a controlled worker/scheduler for records created
  outside the API and for backfills. API uploads scan synchronously today; the
  persisted state allows a later move to asynchronous scanning without exposing
  pending media.
- Alert on scanner errors, pending-media age, repeated infected uploads, download
  authorization failures, missing blobs, and abnormal download volume.
- Define legal retention periods separately for identity documents, rejected
  artist applications, dispute evidence, and user-generated portfolio content.
- Use storage lifecycle rules only after aligning them with database cleanup and
  dispute/legal-hold requirements.
