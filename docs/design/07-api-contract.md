# 07 — API contract

**Status:** working draft · 2026-12-22  
**Depends on:** [02-domain-model](02-domain-model.md), [04-reading-sync](04-reading-sync.md), [06-cataloging-acquisition](06-cataloging-and-acquisition.md).  
**Purpose:** this is the language-neutral boundary between server and clients. The Blood reference server, the Blood WebView, the Blood Android app and any donor/port implementation are all written against it. A generated OpenAPI document must match it; when they differ, this document and the conformance tests decide, then the spec is regenerated.

---

## 1. Conventions

| Topic | Rule |
|---|---|
| Base path | `/api/v1`. Breaking changes go to `/api/v2`; additive fields are allowed in v1. |
| Format | JSON (`application/json; charset=utf-8`) except binary uploads/downloads. Field names `snake_case`. Unknown response fields must be ignored by clients; unknown request fields are rejected with `422`. |
| IDs | UUIDv7 strings. Server-generated unless stated (annotations, scan IDs and operation IDs are client-generated). |
| Timestamps | UTC RFC 3339 with milliseconds (`2026-12-22T09:30:00.000Z`). Partial **dates** are strings `YYYY`, `YYYY-MM` or `YYYY-MM-DD`. |
| Auth | Android: `Authorization: Bearer <device-token>` (256-bit random, shown once, hash stored server-side). Blood WebView: HttpOnly `redspine_admin` session cookie + in-memory CSRF token (`X-CSRF-Token` on unsafe methods). Unauthenticated: `/healthz`, `/auth/login`, `/auth/pair`, `/auth/web-login`, `/setup` (only while uninitialized), and static `/view` assets. No device token is ever accepted from browser storage. |
| Transport | HTTPS recommended via reverse proxy. Plain HTTP is allowed only with explicit `allow_insecure_http` server config; pairing payload marks it. No HSTS/CORS assumptions. |
| Compression | Server compresses JSON and text with gzip or br when `Accept-Encoding` allows. Sync pull responses over 16 KiB must be compressed. |
| Concurrency | Catalog REST edits use `If-Match: "<revision>"` (or `base_revision` in the body for scan convenience). Mismatch → `409 conflict` with current representation. Missing header on an update → `428 precondition_required`. Personal reading data is **not** edited with If-Match: all its writes go through `/sync/ops` and merge by the rules in doc 04. |
| Idempotency | Every POST that creates something accepts `Idempotency-Key: <uuid>`; replay with the same key and same body returns the original response. Scan resolution is additionally idempotent per `scan_id`; sync operations per `op_id`. |
| Pagination | List endpoints take `limit` (default 50, max 200) and an opaque `cursor`; responses carry `next_cursor` (null at end). No numeric offset pagination. |
| Errors | RFC 9457 `application/problem+json`: `{ "type": "https://redspine.dev/problems/validation", "title": "...", "status": 422, "code": "validation_failed", "detail": "...", "fields": {"isbn": "invalid check digit"} }`. `code` is the stable machine-readable part. |
| Rate limits | `429` with `Retry-After`; login/pair endpoints are strictly limited per IP and username. |
| Size limits | JSON request bodies ≤ 1 MiB except sync push (≤ 4 MiB) and batch operations (≤ 2 MiB). Uploads declared by client and capped by server config (default 2 GiB). |
| Version negotiation | Response header `X-Redspine-Api: v1`. A client below the server's `min_client_version` gets `426` with `code: client_upgrade_required`. |
| Time | Server clock is authoritative for `server_seq` and receive time; clients send HLC and wall-clock hints, never trust for auth. |

### Common error codes

| HTTP | `code` | Meaning |
|---|---|---|
| 400 | `malformed_request` | Unparseable JSON/headers. |
| 401 | `unauthenticated` | Missing/expired/revoked token. Client stops syncing and prompts re-pair. |
| 403 | `forbidden` | Authenticated but not allowed (admin endpoint as non-admin). |
| 404 | `not_found` | Unknown or soft-deleted entity. |
| 409 | `conflict`, `duplicate_asset`, `edition_exists`, `already_owned` | State conflict; body includes enough data to resolve (see examples). |
| 409 | `epoch_mismatch` | Server log was restored/replaced (`log_epoch` changed); client must install a fresh snapshot while keeping its outbox. |
| 410 | `cursor_expired` | Sync cursor older than the server's compaction horizon; snapshot resync required. |
| 412 | `precondition_failed` | `If-None-Match` on download does not match. |
| 413 | `payload_too_large` | Body/upload limit exceeded. |
| 415 | `unsupported_media_type` | Upload sniffed as unsupported or DRM-protected. |
| 422 | `validation_failed`, `hash_mismatch`, `invalid_isbn` | Semantically invalid. |
| 428 | `precondition_required` | Update without required revision precondition. |
| 413 | `batch_too_large` | Sync batch exceeds the op count or byte limit; split and resend. |
| 426 | `client_upgrade_required` | Client too old for this server. |
| 429 | `rate_limited` | Back off per `Retry-After`. |
| 503 | `provider_unavailable` | Only on explicit provider-only endpoints; general catalog reads never depend on providers. |

---

## 2. Authentication and devices

### 2.1 First-run setup

`POST /api/v1/setup` is available only while no owner exists; afterwards it returns `409 already_initialized`.

Request: `{ "username": "luis", "password": "...", "server_name": "library", "library_name": "Luis's library" }`  
Response `201`: `{ "user": {id, username, role: "owner"}, "next": "login" }`. Password checked against a documented policy (length ≥ 12, no absurd composition rules); hashed with Argon2id (audited native FFI in production; `std.crypto.Argon2` layer for tests/dev) with tuned parameters. The Blood WebView's first-run screen calls this endpoint when `GET /api/v1/auth/me` reports `initialized: false`, then logs in through `/auth/web-login`. Setup closes permanently once the owner exists; set the server up before exposing it to untrusted networks.

### 2.2 Device login (no browser needed)

`POST /api/v1/auth/login`

Request: `{ "username": "...", "password": "...", "device": { "name": "Pixel 9", "platform": "android", "app_version": "0.1.0" } }`  
Response `200`:

```json
{
  "token": "sng_...",
  "device_id": "019b...",
  "user": { "id": "019b...", "username": "luis", "role": "owner" }
}
```

The token is returned exactly once. Login failure is uniform (`invalid_credentials`) and rate-limited. Optional TOTP is a server-admin setting, not required for v1.

### 2.3 Pairing code (owner already signed in on web/another device)

1. `POST /api/v1/devices/pairing-codes` (owner) body `{ "ttl_seconds": 300 }` → `{ "code": "K7QM-4PXA", "expires_at": "...", "qr_payload": "redspine://pair?url=https%3A%2F%2Flibrary.example&code=K7QM-4PXA&fp=sha256%3A..." }`. One active code per user by default; codes are single-use, 10-minute max TTL, hashed at rest.
2. Android scans the QR or receives code+URL manually, then `POST /api/v1/auth/pair` with `{ "code": "K7QM-4PXA", "device": { ... } }` → same response shape as login. No password crosses the QR flow.
3. `GET /api/v1/auth/me` → `{ "user": ..., "device": { "id", "name", "created_at", "last_seen_at" } }`.
4. `POST /api/v1/auth/logout` revokes the calling device token (`204`).
5. Owner: `GET /api/v1/devices` lists devices with `last_seen_at`, `app_version`; `DELETE /api/v1/devices/{id}` revokes immediately.

Pairing QR carries the certificate fingerprint when TLS is used; the app shows it during manual pairing and refuses a changed fingerprint without explicit confirmation.

### 2.4 WebView login (Blood Web)

`POST /api/v1/auth/web-login`

Request: `{ "username": "luis", "password": "..." }`  
Response `200` with `Set-Cookie: redspine_admin=<opaque>; HttpOnly; Secure; SameSite=Strict; Path=/; Max-Age=2592000` and body `{ "user": { "id", "username", "role" }, "csrf_token": "...", "expires_at": "..." }`.

- The session ID is a 256-bit random value stored hashed server-side; the cookie is HttpOnly (unreadable by wasm), Secure when served over HTTPS, SameSite=Strict. The CSRF token is returned in the body to the Blood Web app and kept only in wasm/app memory.
- Every unsafe request (`POST`/`PATCH`/`PUT`/`DELETE`) authenticated by the cookie must include `X-CSRF-Token: <csrf_token>`; missing/mismatched token → `403 csrf_failed`. Requests with `Authorization: Bearer` are device requests and ignore cookies.
- `GET /api/v1/auth/me` with a cookie returns `{ "user", "auth": "web_session", "expires_at" }` (with a Bearer token it returns the device shape above).
- `POST /api/v1/auth/web-logout` revokes the session and clears the cookie (`204`). Logout is CSRF-protected as an unsafe request.
- Max session lifetime 30 days [target] (persistent web sessions); login is rate-limited; a new login rotates the session ID. Sessions are listed/revoked in admin device/session management.
- The Blood Web bundle is static and same-origin, so no CORS is required. `/view` never receives device tokens; opening the admin in a browser logs in separately.

---

## 3. Catalog reads

### 3.1 Work card and detail

`GET /api/v1/works` query parameters: `q` (title/author/series/ISBN text), `library`/`library_id` and `collection`/`collection_id` (personal library/shelf membership), `author`, `series`, `genre` (name or id, includes one-level descendants), `min_rating` (0–5), `sort` (`recent|title|author|rating`, default recent), `limit` (1–200, default 50), plus future catalog filters `format`, `ownership`, `status`, `tag`. Returns `{ "items": [WorkCard...], "next_cursor": ..., "facets": { authors, series, genres, libraries, collections } }`. Work cards include `series_name`, `genres`, and persisted best-provider `rating`/`rating_count`.`

`WorkCard` is what lists and search render:

```json
{
  "id": "019b5c1e-...",
  "title": "The Left Hand of Darkness",
  "subtitle": null,
  "authors": [{ "id": "...", "name": "Ursula K. Le Guin", "role": "author" }],
  "series": { "id": "...", "name": "Hainish Cycle", "position": 4, "position_label": "4" },
  "primary_genre": { "id": "...", "name": "Science Fiction" },
  "cover": { "url": "/api/v1/images/019b.../cover?size=medium", "width": 400, "height": 600, "etag": "\"sha256:...\"" },
  "owned": { "physical_copies": 2, "digital_copies": 1, "formats": ["epub", "pdf"] },
  "reading": { "status": "reading", "covered_fraction": 0.131, "resume_label": "p. 320", "finished_at": null, "suggested_finish": true },
  "revision": 7
}
```

`GET /api/v1/works/{id}` returns the full aggregate: work fields, `contributors` (with roles and edition scoping), `series`, `identifiers`, `genres` (`[{genre, is_primary}]`), `tags`, `collections` (ids), `editions` each with `copies` and their `assets` (metadata only, no bytes), `metadata_review` (fields with conflicting claims, sources, current value), `cover` variants, and the caller's `reading` summary. `reading` and private annotations are always the authenticated user's; there is no endpoint in v1 to read another user's reading state.

### 3.2 Images and download

- `GET /api/v1/images/{image_id}/{variant}` where variant is `cover` (selected size negotiation via `?size=small|medium|large`) — authenticated, cacheable, returns ETag derived from image SHA-256; supports `If-None-Match` → `304`.
- Cover URLs in payloads point at the edition's selected image; when selection changes the URL's image id changes, so HTTP caching is safe.
- `GET /api/v1/assets/{asset_id}/file` returns original bytes. Supports `HEAD`, `Range: bytes=start-end` → `206` with `Content-Range`, `If-Range`/ETag (SHA-256), `Accept-Ranges: bytes`. `401/403` never leak file existence. `Content-Disposition` uses a sanitized display filename; path is never derived from it.
- Quarantined or deleted assets return `404` to non-admin clients.

---

## 4. Catalog writes

All catalog writes are online operations (offline capture is limited to scans and imports, which are queued and resolved here). Every response returns the updated resource and its new `revision`/ETag in the body; clients update their cache from the response or the next sync pull.

| Method & path | Purpose | Notes |
|---|---|---|
| `POST /works` | Create work, optionally with first edition/contributors/copy in one transaction | Body is a nested `WorkCreate`. `Idempotency-Key` supported. |
| `PATCH /works/{id}` | Edit work fields | `If-Match`; fields not sent are unchanged; `null` clears (unless locked; user edit sets lock). |
| `DELETE /works/{id}` | Soft delete work and its editions/copies (assets become unavailable) | Owner only; 30-day restore window via admin; emits tombstones. |
| `POST /works/{id}/merge` | Merge another work into this one | Body `{ "source_work_id": "...", "keep": {"title": "target"\|"source"} }`; reassigns editions, contributions, series links, genres, tags, collection items, reading states; writes redirect. Admin/owner. |
| `POST /works/{id}/editions` | Add an edition | Edition fields + identifiers + contributions. |
| `PATCH /editions/{id}`, `DELETE /editions/{id}` | Edit / delete (only if no copies, else 409) | `If-Match`. |
| `POST /editions/{id}/copies` | Add physical or digital copy | Digital copy creation without an asset is allowed only as part of an import; public API creates physical copies and clones existing digital copies via admin. |
| `PATCH /copies/{id}`, `DELETE /copies/{id}` | Edit ownership fields / delete | Deleting a digital copy deletes its assets after confirm; blobs garbage-collected when unreferenced. |
| `PUT /works/{id}/genres` | Replace genre assignments | Body `{ "genres": [{ "genre_id": "...", "is_primary": true }, ...] }`; at most one primary; validates hierarchy. |
| `PUT /works/{id}/tags` | Replace tags | Body `{ "tags": ["signed", "sci-fi"] }`; names are normalized/upserted; returns resolved tag objects. |
| `POST /works/{id}/enrich` | Queue metadata refresh | Body `{ "providers": ["openlibrary","googlebooks"], "force": false }`; returns job id. Locked fields never change. |
| `POST /works/{id}/fields/{field}/accept` | Accept a provider claim for a field | Records the claim's value and sets a lock; body `{ "source_kind": "provider", "source_name": "openlibrary" }`. |
| `DELETE /works/{id}/fields/{field}/lock` | Unlock a field | Future enrichment may then propose; current value stays until changed. |

Genres admin: `GET /genres` (tree), `POST /genres` `{name, parent_id?}`, `PATCH /genres/{id}`, `DELETE /genres/{id}?strategy=reparent|clear` (owner). Tags admin: `GET /tags?q=`, `POST /tags/{id}/merge` `{target_tag_id}`. Personal libraries and shelves/collections are private to the owner: `GET/POST /api/v1/libraries`, `PATCH/DELETE /api/v1/libraries/{id}`, `POST /api/v1/libraries/{id}/items` (`{work_id, present}`), and the equivalent `/api/v1/collections` routes manage sets of works; `GET /api/v1/catalog/facets` returns automatic author/series/genre facets plus the caller's libraries/shelves. The sync ops (`collection.upsert`, `collection.delete`, `collection.item.set`) remain available for offline clients. Metadata score claims are persisted by enrichment into `work_metadata_score`; the list card uses the rating from the provider with the highest `rating_count`, and `min_rating`/rating sort operate on that score.

### 4.1 Creating from a lookup candidate

`POST /works` accepts either typed fields or a chosen candidate:

```json
{
  "title": "The Left Hand of Darkness",
  "contributors": [{ "name": "Ursula K. Le Guin", "role": "author" }],
  "edition": {
    "title": null, "publisher": "Ace Books", "publication_date": "2019",
    "language": "en", "binding": "paperback", "page_count": 320,
    "identifiers": [{ "scheme": "isbn13", "value": "9780441478125" }]
  },
  "copy": { "kind": "physical", "location": "Office B2", "condition": "good" }
}
```

If the edition already exists by identifier, `409 edition_exists` with the existing work/edition lets the client switch to "add copy". Provider claims may be echoed back as `claims` to persist provenance; otherwise the server fetches/records claims itself. Clients do not set IDs or provenance fields directly.

---

## 5. Quick add: barcode scans

`POST /api/v1/scans/resolve` accepts one or more scans captured online or offline. It is the only write path the Android scanner needs.

```json
{
  "scans": [
    {
      "scan_id": "019b5c20-...",
      "isbn": "9780441478125",
      "scanned_at": "2026-12-22T09:31:02.000Z",
      "confirm_add_copy": false,
      "edition_id": null
    }
  ]
}
```

Response `200` (order preserved):

```json
{
  "results": [
    {
      "scan_id": "019b5c20-...",
      "outcome": "already_owned",
      "work": { "id": "...", "title": "The Left Hand of Darkness" },
      "edition": { "id": "...", "binding": "paperback", "page_count": 320 },
      "existing_copy_count": 1,
      "existing_copy_ids": ["..."],
      "actions": ["add_copy", "choose_other_edition", "skip"]
    }
  ]
}
```

Outcomes:

| Outcome | HTTP-effect | Meaning / next action |
|---|---|---|
| `created` | Created a work (if new), edition, and physical copy | Done. Happens when lookup yields one unambiguous candidate. |
| `already_owned` | No write | Same ISBN already in catalog. To add another copy, resend with `"confirm_add_copy": true, "edition_id": "..."` → `copy_added`. |
| `copy_added` | Created physical copy | Done. |
| `ambiguous` | No write | Provider lookup or catalog has multiple candidate editions; client shows `candidates` and resends with chosen data (or creates a manual record). |
| `not_found` | No write | Valid ISBN, no provider hit and not in catalog. App offers manual title/author or "Save with ISBN only" (`POST /works` with placeholder title and an explicit `incomplete: true` flag). |
| `invalid_isbn` | No write | Check digit/length invalid; app highlights and lets user re-enter. |
| `provider_unavailable` | No write | Retry later; scan stays pending locally. Never blocks other scans in the same batch. |

Batch resolution must process scans independently: one provider failure does not fail the batch. Each item is idempotent by `scan_id` for at least 24 hours. Creating from `not_found` with ISBN-only is never automatic; it requires the explicit flag so the library does not fill with untitled rows.

### 5.1 Title/author lookup (manual add)

`GET /api/v1/metadata/lookup?q=left+hand+darkness&author=le+guin&limit=5` and `?isbn=...` → candidates with normalized fields, source names, covers, subjects, identifiers and `existing` matches. See doc 06 for ranking and provider behaviour. Lookup is cached; the endpoint does not create anything.

---

## 6. Uploads and imports

### 6.1 Resumable upload

1. `POST /api/v1/uploads` → `{ "upload_id", "chunk_size": 8388608, "expires_at", "existing_asset": AssetRef | null }`. If `sha256` was supplied and matches an existing asset, `existing_asset` is non-null and the client may skip uploading and show "already in library".
2. `PUT /api/v1/uploads/{upload_id}` with `Content-Range: bytes <start>-<end>/<total>` and raw bytes. Server enforces contiguous offsets, returns `200 { "received_bytes": N, "next_offset": N }`. Wrong offset → `409 upload_offset_mismatch` with current offset. Parallel chunks are not supported in v1; one connection per upload.
3. `POST /api/v1/uploads/{upload_id}/complete` → computes SHA-256, verifies optional expected hash, creates blob + `staged_import`; response `201 { "staged_import_id", "state": "awaiting_analysis" | "duplicate", "duplicate_asset": AssetRef | null }`. Upload session is then closed.
4. `DELETE /api/v1/uploads/{upload_id}` cancels; partial data is removed. Unfinished uploads expire after 24 h [target].

### 6.2 Staged imports

| Endpoint | Purpose |
|---|---|
| `GET /api/v1/imports?state=needs_review&limit=&cursor=` | List staged imports for the admin/import inbox. |
| `GET /api/v1/imports/{id}` | Full detail: sniffed format, embedded metadata, proposed metadata with sources, match candidates, dedupe status, analysis job. |
| `PATCH /api/v1/imports/{id}` | Correct the proposal (title, authors, chosen work/edition, language, etc.) without approving. |
| `POST /api/v1/imports/{id}/approve` | Body `{ "mode": "existing" \| "new", "work_id"?, "edition_id"?, "edition"?: {...}, "copy"?: {...}, "lock_fields"?: ["title", ...] }`. Atomically creates or attaches the digital copy/asset, records claims, emits changes, marks approved. Returns `{ "work_id", "edition_id", "copy_id", "asset_id" }`. |
| `POST /api/v1/imports/{id}/reject` | Body `{ "reason"?: "not_a_book" \| "duplicate" \| "wrong_file" \| "other" }`; frees unreferenced blob. |

Embedded metadata never auto-creates a work without review unless the user enabled "trust embedded metadata" for inbox imports; provider conflicts and unmatched files always require review. Uploads from the Android share sheet default to **auto-approve if embedded metadata is complete and no duplicate exists**, configurable in app settings; otherwise they land in review and the app shows the state.

---

## 7. Reading, annotations and sync

**Personal reading data is written only through sync ops** (`POST /api/v1/sync/ops`). There are no REST write endpoints for positions, evidence, masks, reading status or annotations; the WebView submits the same operations to the same service. This gives online and offline clients a single merge path. Personal libraries/shelves additionally have owner-scoped REST CRUD endpoints for online management (noted in §4), while collection sync ops remain supported for offline clients. The read endpoints below are derived views. Normative op types, merge rules, range encodings and cursors are in [04-reading-sync](04-reading-sync.md) §5–§6.

| Method & path | Purpose |
|---|---|
| `GET /api/v1/reading/overview` | Counts, currently-reading list and continue-reading entries (resume point per work) for the caller. |
| `GET /api/v1/works/{id}/reading` | Derived per-user view: explicit reading state, physical-only `read_status` (`read`/`unread`), per-asset `asset_progress` (covered units/fraction, frontier, furthest read, max visited, suggested finish), canonical read-set intervals, masks, and per-device positions. Never accepts writes. |
| `PATCH /api/v1/works/{id}/read-status` | Mark a physical/fileless work `read` or `unread` (`{"status":"read"}` or `{"status":"unread"}`); manual physical reads count toward `reading/overview` finished totals. |
| `GET /api/v1/annotations?work_id=&asset_id=&kind=&cursor=` | Caller's current annotations and conflict copies (no raw history). Paginated. |
| `GET /api/v1/collections` | Caller's current collections with items. |
| `POST /api/v1/sync/ops` | Push a batch of idempotent personal operations (doc 04 §6.3). |
| `GET /api/v1/sync/ops?after=<seq>&limit=&types=` | Pull personal ops after a cursor in ascending per-user `seq` order (doc 04 §6.4). |
| `GET /api/v1/sync/snapshot` | Full consistent baseline: catalog works + genres + personal state + read sets + positions + annotations + collections + stats, with `snapshot_seq`, `catalog_seq`, `min_retained_seq`, `log_epoch`; ETag supported. |
| `GET /api/v1/sync/catalog?after=<catalog_seq>&limit=` | Shared catalog changes (work upserts/deletes, `genres_revision`) since a catalog cursor. |
| `GET /api/v1/sync/status` | Latest personal/catalog seq, compaction floors, `log_epoch`, server time and HLC hint. |

Catalog writes (§4) append catalog changes; their responses return the updated work aggregate. A client can update from the response or pick it up via `/sync/catalog`. Reading summaries embedded in `WorkCard`/`WorkDetail` are computed for the caller on the server; sync snapshot/pull clients derive the same values locally from ops so offline and online views agree.
## 8. Acquisition (IRC module)

Disabled until the owner configures it. Configuration secrets are write-only: responses never echo credentials; `configured: false` until required fields are present.

| Method & path | Purpose |
|---|---|
| `GET /api/v1/acquisition/status` | `{ "enabled", "configured", "connection": "disconnected"\|"connecting"\|"online"\|"error", "queue": {...}, "limits": {...}, "last_error"? }`. |
| `PUT /api/v1/acquisition/config` | Owner only. Sets network/channel/nick/search-bot/rate limits; validates and stores; reconnect is explicit (`POST .../reconnect`). |
| `POST /api/v1/acquisition/searches` | Body `{ "query": "..." }` → `201 { "search_id", "state": "queued" }`. One in-flight search per user by default. |
| `GET /api/v1/acquisition/searches/{id}` | `{ "state": "queued"\|"searching"\|"done"\|"failed"\|"expired", "results": [{ "result_id", "title", "author", "format", "size_bytes", "filename", "source", "score"? }], "error"? }`. Result IDs are opaque and expire with the search (1 h [target]). |
| `POST /api/v1/acquisition/requests` | Body `{ "search_id", "result_id" }` → `202 { "request_id", "state": "queued", "position": N }`. Requires a non-expired result. |
| `GET /api/v1/acquisition/requests/{id}` | State machine: `queued → connecting → downloading → extracting → awaiting_review → imported` (or `failed`/`canceled`/`expired`), bytes progress, `staged_import_id` when available, error code. |
| `POST /api/v1/acquisition/requests/{id}/cancel` | Cancels queued/downloading request where the protocol allows; deletes partial data. |
| `POST /api/v1/acquisition/reconnect` | Drops and re-establishes the IRC session after config changes. |

Security and etiquette limits are enforced server-side, not just in the UI: command spacing, one download at a time, maximum result count, queue depth, allowed formats, and quarantine before any file is offered to ingest. Download results are never streamed directly into the library.

---

## 9. Jobs, admin and health

| Endpoint | Purpose |
|---|---|
| `GET /api/v1/jobs?state=&kind=&cursor=` | Durable queue view (owner). |
| `GET /api/v1/jobs/{id}` | Job detail with progress and sanitized errors. |
| `POST /api/v1/jobs/{id}/retry`, `.../cancel` | Manual control; retry resets attempts for the same logical job. |
| `GET /api/v1/healthz` | Unauthenticated liveness: `{ "status": "ok", "version": "..." }`. No library data. |
| `GET /view` (legacy alias `GET /admin`) | Blood WebView static app (not under `/api/v1`): `pkg/ui` web wasm + JS host, or the server-rendered HTML fallback. The client checks session state through `/api/v1/auth/me` and shows its login screen; no library data is embedded in the HTML/JS bundle. |
| `GET /api/v1/view/status` | Authenticated readiness: DB integrity, disk free, blob count, queue depth, provider status, last backup time. |
| `GET /api/v1/view/export` | Export catalog + user data as JSON Lines/CSV bundle (not blobs) for portability. |
| `GET /api/v1/view/backup` info + `POST /api/v1/view/backup` | Trigger a consistent backup; docs 03 defines on-disk layout. |
| WebView | Static Blood Web bundle served at `/view`: `index.html`, JS host, hashed `.wasm`/assets, unsupported-browser fallback page, strict CSP (`script-src 'self' 'wasm-unsafe-eval'` as required by the wasm host; no remote scripts). Fallback is Blood server-rendered HTML + minimal JS with the same session cookie + CSRF flow (§2.4). Not part of `/api/v1`. |

---

## 10. Sync wire summary

The full semantics, payloads, merge rules and compaction are normative in [04-reading-sync](04-reading-sync.md) §6. This is the shape clients code against.

```http
POST /api/v1/sync/ops
Authorization: Bearer <device-token>
Content-Type: application/json
Idempotency-Key: 019b5c40-0000-7000-8000-000000000000

{
  "device_id": "019b5c30-1111-7000-8000-000000000001",
  "log_epoch": "8f1c2d9e-6a4b-4f0e-9f3d-2c1b0a998877",
  "ops": [
    {
      "op_id": "019b5c31-2222-7000-8000-000000000010",
      "type": "position.update",
      "asset_id": "019b5c2a-3333-7000-8000-000000000020",
      "hlc": "1797932400123-0000-019b5c30",
      "base_seq": 412,
      "payload": { "locator": { "v": 1, "kind": "epub_flow", "href": "OEBPS/ch05.xhtml", "spine_index": 4, "local_offset": 2140, "global_offset": 61120, "progression": 0.337 }, "reason": "page_turn" }
    }
  ]
}
```

```json
200 OK
{
  "accepted":  [{ "op_id": "019b5c31-2222-7000-8000-000000000010", "seq": 413 }],
  "duplicates": [],
  "rejected": [],
  "conflict_copies": [],
  "server_seq": 413,
  "server_hlc": "1797932400500-0000-00000000",
  "server_time": "2026-12-22T10:20:00.500Z",
  "log_epoch": "8f1c2d9e-6a4b-4f0e-9f3d-2c1b0a998877"
}
```

- Op types (doc 04 §6.2): `position.update`, `read.evidence`, `read.mask`, `annotation.create`, `annotation.patch`, `annotation.delete`, `reading_state.patch`, `collection.upsert`, `collection.delete`, `collection.item.set`, `session.record`.
- `accepted` and `duplicates` are both removed from the outbox. `rejected` entries carry `{op_id, code, retryable, detail?}`; permanent rejects go to a visible dead-letter list, retryable ones stay queued. A rejected progress op never invalidates accepted evidence.
- Batch-level failures use problem+json: `401 unauthenticated`, `409 epoch_mismatch` (resnapshot, keep outbox, then re-push), `413 batch_too_large`, `429 rate_limited`. Per-op validation failures are HTTP 200 with entries in `rejected`.
- HLC wire format is `{physical_utc_ms}-{counter_4_hex}-{device_id_first_8_hex}` (opaque to clients except their HLC library); clients merge `server_hlc` on every response and reset to `server_time` when they receive retryable `clock_out_of_range`.

**Pull:** `GET /api/v1/sync/ops?after=<seq>&limit=200` →

```json
{
  "ops": [{ "seq": 414, "op_id": "...", "type": "read.evidence", "asset_id": "...", "hlc": "...", "base_seq": 412, "payload": { "ranges": [[61120, 62810]], "source": "page_view" }, "server_received_at": "..." }],
  "next_cursor": 414,
  "has_more": false,
  "min_retained_seq": 1,
  "log_epoch": "8f1c2d9e-6a4b-4f0e-9f3d-2c1b0a998877",
  "server_hlc": "...",
  "server_time": "..."
}
```

- `next_cursor` advances only over the contiguous ops returned. If `after` is below `min_retained_seq - 1` the server returns `410 cursor_expired`; the client installs `/sync/snapshot`, keeps its outbox, pushes, then resumes pulling. A different `log_epoch` (restored server) gets `409 epoch_mismatch` and the same resnapshot procedure.
- **Snapshot:** `GET /api/v1/sync/snapshot` returns `{log_epoch, snapshot_seq, catalog_seq, min_retained_seq, server_time, server_hlc, catalog:{works, genres, genres_revision}, personal:{reading_states, positions, read_state, annotations, annotation_conflicts, collections, sessions, daily_stats}}`. Install is one transaction; cursors become `snapshot_seq`/`catalog_seq`.
- **Catalog deltas:** `GET /api/v1/sync/catalog?after=<catalog_seq>&limit=200` → `{changes:[{catalog_seq, type:"work", id, op:"upsert"|"delete", revision, data}], next_cursor, has_more, min_retained_catalog_seq, genres_revision, log_epoch}`. When `genres_revision` changes, fetch `GET /genres`.
## 11. Compatibility rules

1. Additive fields and new optional request fields are non-breaking. Removing/renaming a field, changing its meaning, or making an optional request field required is breaking.
2. Enum values may be added; clients must render unknown enum values with a neutral fallback and preserve them when echoing.
3. Clients must ignore unknown JSON fields; servers reject unknown request fields to catch typos early, except in sync `data` payloads where forward-compatible unknown fields are preserved or ignored per doc 04.
4. Every endpoint in this document gets at least one contract test that runs against both the reference server and any port. Contract fixtures live in `contracts/` and are the source of truth for examples.
5. Timestamps, HLC and cursor are opaque strings/integers to clients; never parse a cursor or derive ordering by comparing HLC strings across devices.