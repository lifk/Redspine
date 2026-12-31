# 07 — API contract (as built)

**Status:** living API contract · updated 2026-12-30 to match the Blood v0.0.28 reference server (originally drafted 2026-12-22)
**Depends on:** [02-domain-model](02-domain-model.md), [04-reading-sync](04-reading-sync.md), [06-cataloging-and-acquisition](06-cataloging-and-acquisition.md).  
**Purpose:** language-neutral boundary between server and clients. The authoritative route table is the `routes()` builder in `packages/server/src/api.blood` (every `add_with_plan` entry); when this document and the server differ, the server + conformance tests decide and this document must be corrected. Items still labelled **planned/not implemented** are future contract, not live routes.

---

## 1. Conventions (current implementation)

| Topic | Rule |
|---|---|
| Base path | `/api/v1`. Static Web client is served outside it at `/view` (legacy `/admin` alias/fallback). |
| Format | JSON (`application/json; charset=utf-8`) except raw binary upload/download bodies (cover upload is raw PNG/JPEG/WebP, not multipart). Field names `snake_case`. Unknown request fields are rejected (`422 unknown request field` or malformed JSON errors); clients ignore unknown response fields. |
| IDs | UUIDv7 strings generated server-side unless stated; annotations/sync ops use client UUIDv7s. |
| Timestamps | Mixed by resource: RFC 3339 strings for pairing/upload/import/devices/auth/sync server times; **integer epoch milliseconds** for jobs, acquisition requests, collections, metadata `fetched_at`, and sync numeric cursors/times where documented. Partial dates are strings `YYYY`, `YYYY-MM`, `YYYY-MM-DD`. |
| Auth | Device: `Authorization: Bearer sng_<hex>` (256-bit secret shown once, hash stored). Web/shared shell via cookie: HttpOnly `redspine_admin` session cookie + `X-CSRF-Token` on unsafe methods. `POST /auth/login` and `POST /auth/web-login` are the same handler (cookie session); there is no separate device-password login. `GET /auth/me` accepts either auth mode (`auth:"web_session"` or `auth:"device"`). Writes require an authenticated user and enforce CSRF for cookie sessions, including source search/feed/chapter/page POSTs; the single-owner server does not currently enforce an owner-role distinction beyond authentication. |
| Unauthenticated routes | `GET /healthz`, `GET /api/v1/healthz`, `GET /api/v1/setup/status`, `POST /api/v1/setup` (only while uninitialized), `POST /api/v1/auth/login`, `POST /api/v1/auth/web-login`, `POST /api/v1/auth/pair`, static `/view`/`/admin` files. |
| Compression | Reverse proxy may compress; sync/large responses are expected to benefit, but server-side gzip/br negotiation is not implemented as a generic handler feature. |
| Preconditions / Idempotency | **Not implemented as generic features:** no catalog `If-Match`/`428`/`base_revision`, no `Idempotency-Key` replay store, and no `426` min-client negotiation. `revision` is still returned in Work responses. Idempotency is per feature: sync per `op_id`, pairing codes single-use, upload session/complete state, acquisition request state. |
| Pagination | `GET /works` supports offset pagination via `limit` (1–200) and `cursor`/`offset` (numeric offset), returning `next_cursor` as the next offset string when more rows exist; clients follow pages automatically. `/imports` and `/annotations` still return `next_cursor: null`; sync pull/archive use numeric `after`/`next_cursor`; jobs/acquisition lists return recent items (acquisition limit 50). |
| Errors | RFC 9457 `application/problem+json`: `{type:"https://redspine.dev/problems/<code>", title, status, code, detail}`. The `fields` map shown in early drafts is not emitted. Stable `code` is the machine-readable part; sync batch-level errors use the codec's problem shape (see §9). |
| Rate limits | Login failures only: in-memory counter, **10 failed attempts / 60 s per trimmed username**, returns `429 rate_limited` + `Retry-After: 60`. No per-IP or pairing limiter yet. |
| Size limits | Global HTTP body cap 4 MiB (sync push and some endpoints allow up to 4–8 MiB as coded); auth bodies 4 KiB, logout 1 KiB, pairing 4 KiB, catalog work writes 32 KiB, organize/import writes 8 KiB; chunk size **512 KiB**, upload max **32 MiB**, upload session TTL **24 h**. |
| Transport / versioning | HTTPS expected behind Caddy/nginx; loopback/dev plain HTTP allowed. Responses include `X-Redspine-Api: v1`; no client-version negotiation header. |

### Common error codes (implemented set)

| HTTP | `code` examples | Meaning |
|---|---|---|
| 400 | `malformed_request`, `malformed_json`, `missing_content_range`, `invalid_content_range`, `invalid_source`, `invalid_media_kind`, `invalid_cbz`, `source_url_blocked` | Unparseable body/header/range or invalid descriptor/payload. |
| 401 | `unauthenticated`, `invalid_credentials` | Missing/expired/revoked auth or wrong login. |
| 403 | `csrf_failed` | Cookie-auth write missing/mismatched CSRF token. |
| 404 | `not_found`, `cover_not_found`, `acquisition request not found` | Unknown/soft-deleted resource. |
| 409 | `already_initialized`, `upload_offset_mismatch` (+ `next_offset`), `upload_closed`, `upload_incomplete`, `import_not_editable`, `import_not_approvable`, `import_already_approved`, `collection_name_conflict`, `epoch_mismatch`, `source_disabled`, `acquisition_not_awaiting_selection`, `acquisition_not_cancelable`, `acquisition_not_retryable` | State/offset/epoch conflict. |
| 410 | `upload_expired`, `cursor_expired` | Upload/session or sync cursor expired. |
| 412/416 | Range preconditions | Asset `If-Range` / Range/416 handling; cover ETag uses 304. |
| 413 | size limit codes, `batch_too_large` | Body/batch/upload too large. |
| 415 | `unsupported_media_type`, `not_cbz_asset` | Wrong content type or non-CBZ asset page request. |
| 422 | `validation_failed`, `unknown request field`, `invalid_isbn`, `invalid_query`, `checksum_mismatch`, `invalid content range total/length`, `cover_invalid_url`, `collection_last_library` (`422`) | Semantically invalid request/body. |
| 429 | `rate_limited` | Back off per `Retry-After`. |
| 502 | `provider_unavailable`, `provider_error`, `cover_fetch_unavailable`, `source_fetch_failed`, `source_parse_failed`, `source_response_too_large` | Outbound provider/cover/source failure (Cover write can still accept URL/fetch fallback behavior as documented in code). |
| 503 | `acquisition_not_configured` | Acquisition disabled/missing required config. |
| 504 | `source_timeout` | Source plugin upstream timed out. |

---

## 2. Authentication and devices

### 2.1 Setup

- `GET /api/v1/setup/status` → `200 { "initialized": bool }`; the shared client boots through this endpoint.
- `POST /api/v1/setup` (only before an owner exists) body `{username, password, server_name?, library_name?}` (strict: unknown fields rejected; username ≤64 chars, password 12–256 chars) → `201 { "user": {id, username, role:"owner"} }`. Creates the default personal library. If already initialized → `409 already_initialized`. Password hashing uses libsodium Argon2id FFI; failures return 500 `internal_error` if the KDF is unavailable.

### 2.2 Web login / session cookie

`POST /api/v1/auth/login` (alias `/api/v1/auth/web-login`) body `{username, password}` → `200` with `Set-Cookie: redspine_admin=<opaque>; HttpOnly; Secure(conditionally); SameSite=Strict; Path=/; Max-Age=2592000` and body `{user:{id,username,role}, csrf_token, expires_at}`. Cookie is `Secure` when `REDSPINE_SECURE_COOKIE=1` or `X-Forwarded-Proto: https`. Each login creates a new 30-day session (no rotation/device-login token); failures are uniformly `401 invalid_credentials`; rate limit as above.

- `GET /api/v1/auth/me` (cookie or device Bearer) → `{user, auth:"web_session", expires_at, csrf_token}` for sessions, or `{user, auth:"device", expires_at:"", csrf_token:""}` for devices. No device object/bootstrap payload.
- `POST /api/v1/auth/web-logout` requires cookie + `X-CSRF-Token`; revokes session and clears cookie (`204`). There is no device-token logout endpoint; revoke the device instead.
- Unsafe cookie requests require `X-CSRF-Token`; Bearer requests ignore cookies and CSRF. Sessions are stored hashed server-side; no session list/admin rotation endpoint yet. Use `POST /auth/web-logout` to end web sessions.

### 2.3 Pairing (device onboarding)

1. `POST /api/v1/devices/pairing-codes` (authenticated owner via cookie or Bearer; optional body `{ttl_seconds?}`, default/max 600 s) → `200 {code, expires_at, qr_payload}`. Codes are single-use 8-character tokens, hashed at rest. `qr_payload` is a `redspine://pair?url=...&code=...` string; current shared/native UIs display the code and server URL directly (no QR image or certificate fingerprint field is rendered).
2. `POST /api/v1/auth/pair` body `{ "code": "...", "device": { "name": "...", "platform": "android", "app_version": "..." } }` (strict unknown-field rejection) → `200 { "token": "sng_...", "device_id": "...", "user": {id,username,role} }`. Token is shown once; code consumed; invalid/expired code → `401`/`invalid_pairing_code` (or validation errors).
3. `GET /api/v1/devices` → `{ "items": [DeviceView] }` where `DeviceView {id, name, platform?, created_at, last_seen_at?, revoked_at?}` (no `app_version` in DeviceView currently even though stored).
4. `DELETE /api/v1/devices/{id}` revokes immediately (`204`); revoked bearer tokens get `401`.

### 2.4 Static Web client

`GET /view`, `/view/`, `/admin`, `/admin/` and allowlisted single-segment asset names (JS/wasm/wgsl/css/png/svg) are served from `REDSPINE_WEB_DIR` (default `packages/web/web`) with strict CSP and fallback HTML/JS that boots via `/api/v1/setup/status` and `/api/v1/auth/web-login`. No library data is embedded; device tokens never reach browser storage.

---

## 3. Catalog reads

### 3.1 `GET /api/v1/works`

Query parameters (unknown ones ignored): `q` (title/author/series/ISBN text via FTS), `author`, `series`, `genre` (string/genre name; no genre tree), `media_kind` (`book|light_novel|manga|webtoon`; invalid → `422`), `library`/`library_id`, `collection`/`collection_id`, `min_rating`, `sort` (`recent|title|author|rating`, default recent = most recently read first by the caller's `reading_history` activity, falling back to the work's `updated_at`), `limit` (1–200, default 50), `cursor`/`offset` (non-negative numeric offset), `has_file`/`files_only`, `physical`/`is_physical`/`physical_only`. Response includes `next_cursor` (next numeric offset string, or `null` when exhausted) and `facets`. Filters `format`, ownership and tags are not live query filters yet.

Response: `{ "items": [WorkView], "next_cursor": "200"|null, "facets": { authors:[FacetCount], series:[FacetCount], genres:[FacetCount], libraries:[CollectionView], collections:[CollectionView] } }` with `FacetCount {name, count}`.

`WorkView` (list/search item; mirrors `packages/client/src/model.blood` `Work`):

```json
{
  "id": "019b...",
  "title": "The Left Hand of Darkness",
  "authors": ["Ursula K. Le Guin"],
  "revision": 3,
  "cover_image_id": "019b...",
  "cover_url": "/api/v1/images/019b.../cover",
  "cover_thumb_url": "/api/v1/images/019b.../cover?variant=thumb",
  "cover_large_url": "/api/v1/images/019b.../cover?variant=large",
  "series_name": "Hainish Cycle",
  "genres": ["Science Fiction"],
  "rating": 4.4,
  "rating_count": 1200,
  "has_file": true,
  "formats": ["epub", "pdf"],
  "is_physical": true,
  "read_status": "read",
  "media_kind": "book",
  "unread_chapters": 0
}
```

`is_physical` means at least one physical copy exists; `has_file`/`formats` are computed on the list endpoint from ready assets; `read_status` comes from the manual `work_read_status` table (`read|unread|""`) and is not a per-user reading fraction; `media_kind` defaults to `book`; `unread_chapters` is the caller's unread chapter count. Works linked to a declarative source also carry optional `source_id`/`source_name`. Series/genre/authors are flat strings/arrays (no contributor objects or series IDs yet).

### 3.2 `GET /api/v1/works/{id}` — WorkDetail aggregate

Returns work fields + editions/copies/assets metadata (no bytes):
`{id, title, authors:[str], subtitle?, description?, first_published?, series_name?, series_position?, genres:[str], revision, cover_image_id, cover_url, cover_thumb_url, cover_large_url, rating, rating_count, media_kind, source_id?, remote_series_id?, editions:[EditionDetail]}`.

- `EditionDetail {id, title, binding, page_count?, publisher?, publication_date?, language?, isbn10?, isbn13?, copies:[CopyDetail]}`.
- `CopyDetail {id, kind:"physical"|"digital", ownership_status, condition, location?, notes?, lent_to?, assets:[AssetDetail]}`.
- `AssetDetail {id, sha256, byte_size, format, media_type, original_filename, state, coord_space?, coord_total?, coord_version?}`.

Related reads are separate endpoints: `GET /works/{id}/metadata` (claims/locks), `GET /works/{id}/reading` (derived reading/annotations), `GET /works/{id}/chapters` (ordered chapters/progress; see §3.5), `GET /annotations` (caller's annotations). Metadata review, reading and annotations are not embedded in WorkDetail.

### 3.3 Covers, images and asset files

- `GET /api/v1/images/{id}/cover` (authenticated) serves the cover master; `?variant=thumb|large` serves derived variants. ETag `"sha256:<hex>"` / `"sha256:<hex>-thumb"`; `If-None-Match` → `304`; `Cache-Control: private, max-age=86400`; other variants/sizes are not negotiated with `?size=`.
- `GET /api/v1/assets/{id}/file` (and `HEAD`) serves original bytes with `Content-Disposition: inline; filename="..."`, `Content-Type`, `Accept-Ranges: bytes`, quoted hex SHA-256 ETag, `If-None-Match` → `304`, `Range` (including suffix ranges) → `206` + `Content-Range`, invalid/out-of-range → `416 Content-Range: bytes */total`, `If-Range` exact ETag, `Cache-Control: private, no-cache`. `401/403` never reveal file existence; missing/deleted assets return `404`.
- `GET /api/v1/assets/{id}/pages` (authenticated cookie/Bearer) returns the CBZ page manifest `{page_count, title, series, author, summary, language, volume_number?, chapter_number?, pages:[{index, name, content_type, byte_size, width, height}]}` in natural page order; non-CBZ assets → `415 not_cbz_asset`.
- `GET /api/v1/assets/{id}/pages/{index}` returns raw CBZ page image bytes with strong ETag `"sha256:<hex>"`, `If-None-Match` → `304`, `Cache-Control: private, max-age=86400, immutable`; out-of-range/missing page → `404`.

### 3.4 `GET /api/v1/metadata/lookup` (lookup only; creates nothing)

Query `q` or `title`, optional `author`, optional `isbn`, `limit` (default 5, max 10). Response `{ "candidates": [MetadataCandidateView] }` with fields `source, source_ref, title, subtitle, authors:[str], description, publish_year?, published_date, publishers:[str], language, page_count?, isbn10?, isbn13?, genres:[str], series_name, series_position, rating, rating_count, cover_id?, cover_url`. Invalid ISBN → `422 invalid_isbn`; bad query → `422 invalid_query`; upstream failures → `502 provider_unavailable`/`provider_error`. Implemented providers: Open Library, Google Books (key optional), Hardcover (token optional), optional Amazon/Goodreads scrapers.

### 3.5 Chapters, progress and chapter refresh

Chapters are ordered rows in `work_chapter`; per-user progress lives in `user_chapter_progress`. Reads accept cookie or Bearer; writes require cookie+CSRF or Bearer.

| Method & path | Behavior |
|---|---|
| `GET /api/v1/works/{id}/chapters` | `200 {work_id, media_kind, next_unread_chapter_id?, chapters:[ChapterView]}`; `ChapterView {id, work_id, chapter_number, chapter_label, title, volume_number?, asset_id?, page_count, source_id?, source_chapter_id?, published_at?, created_at, updated_at, page_index, page_total, scroll_y, status}` where `status` is `unread\|reading\|finished`. |
| `POST /api/v1/works/{id}/chapters` | Strict body `{chapter_number?, chapter_label?, title?, volume_number?, asset_id?, page_count?, source_id?, source_chapter_id?, published_at?}` → `201 ChapterView`; creates an ordered chapter attached to the work. |
| `DELETE /api/v1/works/{id}/chapters/{chapter_id}` | Deletes the chapter and its progress rows → `204`. |
| `PUT /api/v1/works/{id}/chapters/{chapter_id}/progress` | Strict body `{page_index?, page_total?, scroll_y?, status?}` (`status` defaults to `reading`; valid `unread\|reading\|finished`, else `422`) → `200 ChapterProgressView {chapter_id, work_id, page_index, page_total, scroll_y, status, updated_at (ms)}`. |
| `POST /api/v1/works/{id}/chapters/sync` | Refreshes chapters for a work linked to an enabled source via `work_source_link`; returns `200 {work_id, source_id, chapters_added, total_chapters}`; missing link → `404`, disabled source → `409 source_disabled`; best-effort cover backfill. |
| `POST /api/v1/sources/refresh-chapters` | Bulk-refreshes every link to enabled sources; never aborts on one failure; returns `200 {checked, added, errors}`. |

### 3.6 Declarative source plugins and linked works

Source plugins are descriptors in `source_plugin` (opt-in, disabled by default); `work_source_link` records source series linkage. All source fetches and writes require cookie+CSRF or device Bearer; GET `/sources`, `/sources/{id}/image` accept cookie or Bearer. Upstream fetches use validated host HTTPS egress with allowlisted hosts, DNS/IP public-address filtering, bounded bytes/time/redirects and `502/504` problem codes.

| Method & path | Behavior |
|---|---|
| `GET /api/v1/sources` | `200 {items:[SourcePluginView]}` (`id, name, version, media_kind, language, enabled, allowed_hosts, manifest, filters:{genres,statuses,orders}, created_at, updated_at`); runtime secrets are never included. |
| `POST /api/v1/sources` | Installs/upserts a declarative descriptor `{manifest:{id,name?,version?,media_kind,language?,allowed_hosts?,descriptor_type?}, search?, popular?, latest?, chapters?, pages?, html_search?, html_popular?, html_latest?, html_chapters?, html_pages?, filters?:{genres?,statuses?,orders?:[{label,value?}]}, enabled?}`; disabled unless `enabled:true`; invalid descriptor → `400 invalid_source`; returns `201 SourcePluginView` + `Location: /api/v1/sources/{id}`. |
| `PATCH /api/v1/sources/{id}` | Strict body `{enabled: bool}` → `200 SourcePluginView`. |
| `DELETE /api/v1/sources/{id}` | Removes the plugin → `204`. |
| `POST /api/v1/sources/{id}/search` | Body `{query?, genre?, status?, order?}` → `200 {source_id, items:[SourceSearchItem]}`; items include `in_library`; `{genre}`/`{status}`/`{order}` placeholders render into the source URL. Disabled plugin → `409 source_disabled`. |
| `POST /api/v1/sources/{id}/popular`, `POST /api/v1/sources/{id}/latest` | Body `{page?, genre?, status?, order?}` (default 1) → `200 {source_id, feed, page, items:[SourceSearchItem]}`; missing feed → `404 source_feed_unavailable`. |
| `POST /api/v1/sources/{id}/chapters` | Body `{remote_id? or id?}` → `200 {source_id, remote_id, chapters:[{source_id, remote_id, chapter_number, chapter_label, title, volume_number?, published_at?}]}`; HTML descriptors with AJAX chapter config perform the two-step `ajax-chapter-option` fetch server-side. |
| `POST /api/v1/sources/{id}/pages` | Body `{chapter_id? or remote_id? or id?, series_id?}` → `200 {source_id, chapter_id, pages:[{index, url, width, height}]}`. |
| `GET /api/v1/sources/{id}/image?url=...` | Allowlisted image proxy with authenticated fetch and disk cache under `blobs/source-images` (1000-file mtime eviction); responds with `X-Redspine-Cache: HIT\|MISS`, `Cache-Control: private, max-age=604800, immutable`; blocked host → `400/403 source_url_blocked`, disabled → `400 source_disabled`, too large → `413`. |
| `POST /api/v1/sources/{id}/add-to-library` | Body `{remote_id, title, author?, summary?, cover_url?, url?, chapters?:[SourceChapterItem]}`; reuses existing source link or creates a work with the source's `media_kind`, stores `work_source_link`, strips HTML from summary, imports supplied/fetched chapters and attaches an allowlisted cover; returns `200` when already in library or `201` when created, with `{work_id, media_kind, chapters_added, already_in_library}`. |

`SourceSearchItem {source_id, remote_id, title, author, cover_url, summary, url, in_library}`.

---

## 4. Catalog writes

All catalog writes are authenticated and online. Current write routes:

| Method & path | Purpose / body / response |
|---|---|
| `POST /api/v1/works` | Create work (+ optional first edition/copy) from flat `WorkCreate`: `{title, authors:[str], subtitle?, description?, publisher?, published_date?, language?, page_count?, isbn10?, isbn13?, series_name?, series_position?, genres?}` (strict unknown fields; no nested edition/claims object). Returns `201 WorkView` + `Location`; no If-Match/duplicate-ISBN conflict logic beyond basic validation. |
| `PATCH /api/v1/works/{id}` | Edit only `title?, subtitle?, description?, authors?, media_kind?` (strict; at least one field); `media_kind` must be `book\|light_novel\|manga\|webtoon` (invalid → `400 invalid_media_kind`); empty string clears subtitle/description; returns `200 WorkDetail`. No conditional request/428 requirement. |
| `DELETE /api/v1/works/{id}` | Soft-deletes the work and descendants, appends catalog delete log; returns `204`. There is no 30-day restore endpoint/UI yet. |
| `POST /api/v1/works/{id}/copies` | Body `{edition_id?, binding?, location?, ownership_status?, condition?, notes?, lent_to?}`; adds an edition if `edition_id` absent, adds physical copy; returns `201 WorkDetail`. Ownership values `owned/lent/borrowed/sold/lost`; condition `new/like_new/very_good/good/fair/poor/unknown`; binding `hardcover/paperback/mass_market/board_book/other/unknown`. |
| `PATCH /api/v1/copies/{id}` | Edit `ownership_status?, condition?, location?, notes?, lent_to?`; returns `200 WorkDetail`. No `DELETE /copies/{id}` route currently. |
| `POST /api/v1/works/{id}/cover` | Body `{url? or from_provider?: true}`; returns `200 WorkDetail`; invalid URL `422 cover_invalid_url`, missing/failed provider fetch `404/502 cover_*` (may schedule `cover.fetch` on provider unavailability). |
| `POST /api/v1/works/{id}/cover/upload` | Raw PNG/JPEG/WebP body (≤2 MiB, not multipart); returns `200 WorkDetail`. |
| `DELETE /api/v1/works/{id}/cover` | Remove cover; returns `200 WorkDetail`. |
| `GET /api/v1/works/{id}/metadata` | Metadata review: `{work_id, fields:[{field, current_value, locked, needs_review, claims:[{source_kind, source_name, source_ref, value_json, confidence (0..1), fetched_at (ms)}]}]}` for `title, subtitle, authors, description, first_published`; `value_json` is a JSON-encoded string. |
| `POST /api/v1/works/{id}/metadata/enrich` | Body `{isbn?, q?, author?}` (strict); enqueues and runs a `metadata.enrich` job, returns `200 {job, metadata}` (same metadata review shape). |
| `POST /api/v1/works/{id}/metadata/accept` | Body `{field, source_kind, source_name}`; returns updated metadata review;`404` if claim not found, `422` unsupported field. |
| `POST /api/v1/works/{id}/metadata/lock` | Body `{field, locked: bool}`; returns updated metadata review. (No separate DELETE lock route; use `locked:false`.) |

**Planned/not-implemented write endpoints from earlier drafts:** `POST /works/{id}/merge`, `POST /works/{id}/editions`, `PATCH/DELETE /editions/{id}`, `DELETE /copies/{id}`, `PUT /works/{id}/genres`, `PUT /works/{id}/tags`, genre/tag CRUD and merge, `POST /works/{id}/fields/{field}/accept`, `DELETE /works/{id}/fields/{field}/lock`. They are not present in the server route table.

### 4.1 Personal libraries, shelves and facets

Collections are stored in `personal_collection`/`personal_collection_item`, separate from sync-state collections. Owner-scoped REST (cookie or Bearer):

| Method & path | Behavior |
|---|---|
| `GET /api/v1/libraries` / `GET /api/v1/collections` | `200 {items:[CollectionView]}` |
| `POST /api/v1/libraries` / `POST /api/v1/collections` | Body `{name, description?, sort_order?}` → `201 CollectionView`; duplicate name `409 collection_name_conflict`. |
| `PATCH /api/v1/libraries/{id}` / `PATCH /api/v1/collections/{id}` | Partial `{name?, description?, sort_order?}` → `200 CollectionView`. |
| `DELETE /api/v1/libraries/{id}` / `DELETE /api/v1/collections/{id}` | `204`; deleting the last library returns `422`. |
| `POST /api/v1/libraries/{id}/items` / `POST /api/v1/collections/{id}/items` | Body `{work_id, present: bool}` → `200 CollectionView`; sets membership. |
| `GET /api/v1/catalog/facets` | `200 {authors, series, genres, libraries, collections}` for automatic facets + caller's collections. |

`CollectionView {id, kind:"library"|"collection", name, description, sort_order, work_count, created_at (ms), updated_at (ms), work_ids:[str]}`. Sync ops `collection.upsert/delete/item.set` remain supported for offline clients as described in [04](04-reading-sync.md).

---

## 5. Uploads and imports

### 5.1 Resumable upload

Constants: `chunk_size = 524288` (512 KiB), max bytes `33554432` (32 MiB), TTL 24 h.

1. `POST /api/v1/uploads` body `{filename, byte_size?, sha256?}` → `201 {upload_id, chunk_size:524288, expires_at, existing_asset?: AssetRefView}`; `AssetRefView {id, sha256, byte_size, format, media_type, state}`. `existing_asset` is a duplicate hint only — the session is still created.
2. `PUT /api/v1/uploads/{id}` with `Content-Range: bytes <start>-<end>/<total>` and raw bytes. Errors: missing/invalid range → `400 missing_content_range`/`invalid_content_range`; wrong total/length → `422`; >32 MiB → `413`; offset mismatch → `409 upload_offset_mismatch` with `next_offset` in problem body; closed → `409 upload_closed`; expired → `410 upload_expired`. Success `200 {received_bytes, next_offset}`. Single connection, no parallel chunks.
3. `POST /api/v1/uploads/{id}/complete` optional body `{auto_approve?: bool}` (≤1 KiB, strict) → `201 {staged_import_id, state:"awaiting_analysis"|"duplicate", duplicate_asset, error_code, job_id}`. Hash mismatch `422 checksum_mismatch`; incomplete `409 upload_incomplete`; closed/expired as above. Analysis runs asynchronously in a durable `ingest.analyze` job; clients poll `GET /imports/{id}` until state leaves `awaiting_analysis`.
4. `DELETE /api/v1/uploads/{id}` cancels and removes partial data (`204`); PUT on canceled upload → `409 upload_closed`. Auto-approve behavior is described in §5.2/06.

### 5.2 Staged imports

Current table `ingest_stage` (plus compatibility `staged_import` shape). List response `{items:[ImportDetail], next_cursor:null}`.

`ImportDetail {id, state, error_code?, filename, media_type, sniffed_format, byte_size, sha256, title, authors:[str], language, publisher, identifiers:[str], format, coord_space, coord_total, coord_version, spine_count?, page_count?, text_model_hash, duplicate_asset_id?, work_id?, edition_id?, copy_id?, asset_id?, job_id, job_state, job_error, job_progress, created_at, updated_at}` (timestamps RFC3339).

States: `awaiting_analysis`, `needs_review`, `duplicate`, `failed`, `approved`, `rejected`. Error codes include `unsupported_format`, `unsupported_fixed_layout`, `drm_protected`, `text_model_failed`, `pdf_unreadable`, `archive_unsafe`, `too_large`.

| Endpoint | Behavior |
|---|---|
| `GET /api/v1/imports?state=&limit=` | Caller-scoped list; default limit 50 max 200; response `{items, next_cursor:null}`. |
| `GET /api/v1/imports/{id}` | `200 ImportDetail`. |
| `PATCH /api/v1/imports/{id}` | Strict body `{title?, authors?, language?, publisher?}`, only when `state=="needs_review"` (else `409 import_not_editable`); returns `200 ImportDetail`. |
| `POST /api/v1/imports/{id}/approve` | Strict body `{mode?:"new"|"existing", work_id? (required for existing), lock_fields?}` (lock_fields accepted but ignored currently); only `needs_review` (else `409 import_already_approved`/`import_not_approvable`); creates/attaches a new edition/copy/asset and returns `200 {work_id, edition_id, copy_id, asset_id}`. No edition/copy overrides in this endpoint. |
| `POST /api/v1/imports/{id}/reject` | Optional `{reason?}` (currently ignored); `204`; approved imports cannot be rejected (`409 import_already_approved`); unreferenced blob cleanup where safe. |

**Auto-approve (server-side):** upload complete request `auto_approve:true` or env `REDSPINE_INGEST_AUTO_APPROVE=1` enables it; default off. It only applies to EPUB with `embedded_complete` (valid title + authors), valid nonempty title/authors, and no existing non-deleted work with same lowercased title + first-author substring; creates a new work/edition(ebook)/digital copy/asset and stores state `approved`. PDFs/duplicates/incomplete metadata always wait in review. Android share-intent flows and inbox watching are not implemented.

---

## 6. Reading, annotations and sync endpoints

Personal reading data is written through `POST /api/v1/sync/ops` **except** the manual read-status endpoint below. Derived read endpoints:

| Method & path | Response/behavior |
|---|---|
| `GET /api/v1/reading/overview` | `{counts:{unread, reading, finished, with_progress}, entries:[{work_id, title, authors:[str], asset_id, format, coord_total, coord_version, status, rating, covered_units, annotation_count, resume_device_id, resume_page, resume_global_offset, resume_progression_milli, resume_seq}]}`. Counts include physical-only work read status; `entries` only works with a ready asset (latest asset). |
| `GET /api/v1/works/{id}/reading` | `WorkReadingView {work_id, read_status, assets:[{asset_id, coord_total, coord_version, covered_units, ranges:[{start,end}], contiguous_frontier_end, furthest_read_end, max_visited_end, suggested_finish, positions:[{device_id, kind, page, global_offset, progression_milli, reason, seq}]}], reading_states:[{asset_id, status, rating, notes, started_at, finished_at?, physical_page}], annotations:[AnnotationView]}`. Never accepts writes; drops masks (use snapshot for masks). |
| `PATCH /api/v1/works/{id}/read-status` | Strict body `{status:"read"|"unread"}`; `200 {work_id, status}`. Any existing work accepts it (not restricted to physical/fileless in code). |
| `GET /api/v1/annotations?work_id=&asset_id=&kind=` | `{items:[AnnotationView], next_cursor:null}` of caller's non-deleted annotations; `AnnotationView {annotation_id, asset_id, kind, anchor (string), quote, note, style, chapter_title, range:{start,end}|null, deleted:false, conflict_of}`; no raw history. |
| `POST /api/v1/sync/ops` | Push batched idempotent personal ops (the 11 doc 04 op types) — see §9. |
| `GET /api/v1/sync/ops?after=<seq>&limit=&types=` | Pull personal ops after numeric cursor; see §9. |
| `GET /api/v1/sync/snapshot` | Full consistent baseline (see §9) with `snapshot_seq`, `catalog_seq`, `min_retained_seq`, `log_epoch`; ETag/304 supported. |
| `GET /api/v1/sync/catalog?after=<catalog_seq>&limit=` | Catalog changes since cursor (work upserts/deletes). |
| `GET /api/v1/sync/status` | `{personal_seq, snapshot_seq, catalog_seq, min_retained_seq, min_retained_catalog_seq, log_epoch, server_time, server_hlc, active_ops, archived_ops}`. |
| `POST /api/v1/sync/compact` | Cookie+CSRF/Bearer; optional `{through_seq?}`; archives personal ops and returns `SyncCompactView` (archive stats/snapshot info). |
| `GET /api/v1/sync/archive?after=&limit=` | Archive stats + `items` with `payload_json`/`archived_at` etc. |

Sync auth: `POST /sync/ops` requires a device Bearer token (cookie sessions get `401`), and body `device_id` must match that token's device (otherwise `403 device_mismatch`). `GET /sync/ops`, `/sync/snapshot`, `/sync/catalog`, `/sync/status` and `/sync/archive` accept either a web cookie session or a device Bearer token. `POST /sync/compact` requires cookie+CSRF or device Bearer.

Catalog writes append catalog changes; `GET /works`/`work detail` responses stay the primary client read path. Op payload details and merge semantics live in [04-reading-sync](04-reading-sync.md) with the as-built deltas note there.

---

## 7. Acquisition and server Options

### 7.1 Options (`GET/PUT /api/v1/options`)

Authenticated. `GET` returns `SettingsView`:
`{server_version, acquisition_enabled, acquisition_ready, acquisition_source:"options"|"environment"|"disabled", irc_host, irc_port, irc_channel, irc_bot, irc_nick, irc_ca_file, irc_verify_tls, irc_timeout_ms, metadata_openlibrary, metadata_googlebooks_configured, metadata_hardcover_configured, metadata_amazon_enabled, metadata_goodreads_enabled, metadata_fixture}`. Secrets are never echoed (only configured booleans). Defaults are prefilled editable public IRC settings; config persists in DB `app_setting` with environment fallback.

`PUT /api/v1/options` strict body requires `acquisition_enabled, irc_host, irc_port, irc_channel, irc_bot, irc_nick, irc_ca_file, irc_timeout_ms`; optional `irc_verify_tls, google_books_api_key, hardcover_api_key, amazon_enabled, goodreads_enabled`; validates and returns `200 SettingsView`. No separate acquisition config endpoint.

### 7.2 Acquisition requests

Acquisition is disabled/unconfigured by default; search/download runs as an in-process durable `acquire.irc` job (see [06 §7.2](06-cataloging-and-acquisition.md)). All endpoints authenticated, owner-scoped.

| Method & path | Behavior |
|---|---|
| `POST /api/v1/acquisition/requests` | Strict body `{query, author?}`; unconfigured/disabled → `503 acquisition_not_configured`; invalid query → `422`; enqueues job and returns `201 AcquisitionView` with `state:"queued"`. |
| `GET /api/v1/acquisition/requests` | Caller's recent requests `{items:[AcquisitionView]}` (latest first, limit 50). |
| `GET /api/v1/acquisition/requests/{id}` | `200 AcquisitionView` or 404. |
| `POST /api/v1/acquisition/requests/{id}/select` | Strict body `{index}`; only `awaiting_selection` (else `409 acquisition_not_awaiting_selection`); results missing/out of range → `409 acquisition_results_missing`/`422`; stores selection, queues download job, returns updated view (state progresses `downloading`). |
| `POST /api/v1/acquisition/requests/{id}/cancel` | Allowed only `queued/searching/awaiting_selection/downloading` (else `409 acquisition_not_cancelable`); cancels request/job, deletes partial data, returns updated view. |
| `POST /api/v1/acquisition/requests/{id}/retry` | Allowed only `failed/canceled` (else `409 acquisition_not_retryable`); resets selection/results/staged id, queues new job, returns updated view. |

`AcquisitionView {id, state, query, author, channel, server_host, server_port, searchbot, selected_title, selected_author, selected_ext, selected_size, results:[{index, server, author, title, ext, size}], filename, sha256, byte_size, staged_import_id, job_id, error, created_at, updated_at}` (timestamps integer ms). States: `queued`, `searching`, `awaiting_selection`, `downloading`, `import_queued`, `failed`, `canceled`. Submission does not return an immediate result; clients refresh/list to observe `awaiting_selection` and results, then call `select`, then refresh until `import_queued` and open the staged import.

There are **no** `/acquisition/status`, `/acquisition/searches`, `/acquisition/config`, or `/acquisition/reconnect` routes; use `/options` and requests. Timeout env `REDSPINE_IRC_TIMEOUT_MS` (default 15000); JOIN settle delay `REDSPINE_IRC_JOIN_DELAY_MS` (default 8000); result formats epub/pdf/cbz with ingest support limited to EPUB/PDF; result list cap 40; multi-file archives fail rather than stage; default review (no auto-import).

---

## 8. Jobs, static hosting, health and releases

### 8.1 Jobs

- `GET /api/v1/jobs?state=&limit=` → `200 {items:[JobView]}`; `JobView {id, kind, state, payload_json, result_json, error, attempts, max_attempts, dedupe_key, priority, progress, run_after, lease_until, cancel_requested, created_at, updated_at, started_at, finished_at}` (timestamps integer ms).
- `POST /api/v1/jobs/run` → processes queued jobs (`JobRunResponse {processed,...}`).
- `POST /api/v1/jobs/{id}/cancel`, `POST /api/v1/jobs/{id}/retry` → updated job/error. There is no `GET /jobs/{id}` detail route.
- Job kinds: `ingest.analyze`, `metadata.enrich`, `cover.fetch`, `acquire.irc`. States: `queued`, `running`, `succeeded`, `failed`, `canceled`, `waiting_retry` (no `waiting_remote`).

### 8.2 Static Web, health, update manifest

- `GET /view`, `/view/`, `/view/{allowlisted-file}` serve the shared Blood Web bundle; `/admin` and `/admin/` are legacy aliases/fallback; allowlisted extensions: js, wasm, wgsl, css, png, svg (plus index.html); strict CSP `script-src 'self' 'wasm-unsafe-eval'`. Fallback page boots via `/api/v1/setup/status`.
- `GET /healthz` and `GET /api/v1/healthz` (unauthenticated) → `{status:"ok", service:"redspine", version:"0.2.<commit_count>"}`. Version is embedded by `scripts/build-server.sh` via `scripts/version.sh`.
- `GET /api/v1/setup/status` as above.
- **Not implemented:** `GET /api/v1/view/status`, `/api/v1/view/export`, `/api/v1/view/backup`; backups are run via `scripts/backup.py`.
- **`update.json`** is not a server endpoint: release workflow publishes it as a GitHub release asset for `edge`/tags with `{version_name, version_code, commit, apk_url, sha256}`; Android fetches/comparses `version_code` to offer app updates.

---

## 9. Sync wire summary

The 11 op types are listed in [04-reading-sync](04-reading-sync.md) §6.2. Current codec details:

### 9.1 Push `POST /api/v1/sync/ops`

Auth is device Bearer only; the body `device_id` must equal the authenticated device (`403 device_mismatch` otherwise). Body strict shape: `{device_id, log_epoch, ops:[Op]}`; max **500 ops**. Each op allows `op_id, device_id, type, hlc, base_seq, asset_id, collection_id, annotation_id, session_id, payload`; ID fields (`asset_id`, etc.) may be at top level or inside `payload` (`payload` fallback supported). Payload requirements: `position.update` requires `locator` and `reason` (locator accepts `kind`, `page`, `global_offset`, `progression_milli`, or `progression` float converted to milli, plus ignored/forward locator hints like `v`, `href`, `spine_index`, `local_offset`, `progression`, `excerpt`, `zoom`, `scroll`); `read.evidence` `{ranges:[[start,end]], source, session_id?, layout_fingerprint?}`; `read.mask` `{ranges?, whole, kind}`; `annotation.create` fields `annotation_id, kind, anchor, range?:[s,e], quote, note, style, chapter_title, conflict_of`; `annotation.patch` `{annotation_id, fields:{note, style, anchor, quote, range, chapter_title}, base_seq?}`; `annotation.delete` `{annotation_id, base_seq?}`; `reading_state.patch` `{asset_id?, fields:{status, rating, notes, started_at, finished_at, physical_page}}`; `collection.upsert` `{collection_id, name?, description?, sort_order?}`; `collection.delete` `{collection_id}`; `collection.item.set` `{collection_id, work_id, present, position?}`; `session.record` `{session_id, asset_id, started_at, ended_at, active_ms, units_seen?, layout_fingerprint?, start_tz_offset_minutes?, end_tz_offset_minutes?}`.

Successful `200` shape: `{accepted:[{op_id, seq}], duplicates:[...], rejected:[{op_id, code, retryable, detail?}], conflict_copies:[...], server_seq, server_hlc, server_time, log_epoch}` (accepted and duplicates clear outbox; rejected entries are per-op; permanent rejects go to visible dead-letter, retryable stay queued). Batch-level failures use problem shape `{status, code, error_code, server_seq, server_hlc, server_time, log_epoch, max_ops}` for `409 epoch_mismatch`, `413 batch_too_large`, etc.; `401 unauthenticated`, `429 rate_limited`. There is no `Idempotency-Key` header requirement (idempotency is `op_id` itself). HLC wire format is `{physical_utc_ms}-{counter_4_hex}-{device_id_first_8_hex}`; clients merge `server_hlc` and reset on retryable `clock_out_of_range`.

### 9.2 Pull `GET /api/v1/sync/ops?after=<seq>&limit=&types=`

Default limit 100, max 500. Response:
```json
{
  "device_id": "the caller device or empty",
  "ops": [{ "seq": 414, "op_id": "...", "type": "read.evidence", "asset_id": "...", "collection_id": "", "annotation_id": "", "session_id": "", "hlc": "...", "base_seq": 412, "payload": { "ranges": [[61120, 62810]], "source": "page_view" }, "server_received_at": "2026-12-22T10:20:00.500Z" }],
  "next_cursor": 414,
  "has_more": false,
  "min_retained_seq": 1,
  "snapshot_seq": 413,
  "log_epoch": "8f1c2d9e-6a4b-4f0e-9f3d-2c1b0a998877",
  "server_hlc": "...",
  "server_time": "..."
}
```
Numeric cursors; `next_cursor` advances over contiguous ops; if `after` below retained range → `410 cursor_expired` (install snapshot, keep outbox, push, resume); epoch mismatch → `409 epoch_mismatch` same resnapshot flow.

### 9.3 Snapshot `GET /api/v1/sync/snapshot`

Returns `{snapshot_seq, catalog_seq, min_retained_seq, log_epoch, server_time, server_hlc, catalog:{works, genres, genres_revision, total_works}, assets:[{asset_id, coord_total, coord_version, deleted}], personal:{reading_states, positions, read_state, annotations, annotation_conflicts, collections, sessions, daily_stats}}`. Snapshot catalog works are `WorkView` summaries for the full visible catalog (not capped at 1000); genres array is empty and `genres_revision: 0` currently. `read_state` includes ranges/masks and progress fields; `GET /works/{id}/reading` omits masks. `If-None-Match` → `304`. Installing snapshot is one transaction: replace local mirror, set cursors to `snapshot_seq`/`catalog_seq`, preserve outbox.

### 9.4 Catalog deltas and compaction

- `GET /api/v1/sync/catalog?after=<catalog_seq>&limit=` → `{changes:[{catalog_seq, type:"work", id, op:"upsert"|"delete", revision, data}], next_cursor, has_more, min_retained_catalog_seq:0, genres_revision:0, log_epoch}`; `data` is `WorkView` (not WorkDetail). Do not call `GET /genres`; there is no genres endpoint.
- `POST /api/v1/sync/compact` compacts personal ops (optional `through_seq`) into the materialized snapshot; response `SyncCompactView` includes archive/compaction stats. `GET /api/v1/sync/archive?after=&limit=` returns archive stats + archived items (`payload_json`, etc.).
- `GET /api/v1/sync/status` fields as in §6.

---

## 10. Compatibility, tests and planned contract items

1. Additive fields and new optional request fields are non-breaking. Removing/renaming a field, changing meaning, or making an optional request field required is breaking. Enum values may be added; clients must render unknown values with a neutral fallback.
2. Clients ignore unknown response fields; requests reject unknown fields in strict DTOs (server `deny_unknown_fields`), except sync payload hint fields documented above. There is no generated OpenAPI bundle currently; this document + server route table + client DTOs are the contract.
3. Current conformance coverage: `packages/server/src/api_tests.blood` (23 server tests incl. cache), live contract/sync/ingest/acquire scripts in `scripts/verify-m2.sh` (78/84/90/31 checks), client `packages/client/src/model_tests.blood` (67/67), Web smoke/phone shots and Android core tests. Contract fixtures live under package test fixtures + `packages/server/mock_irc_tls.py` + `spikes/` (no root `contracts/` directory).
4. **Planned/future contract items (not live):** catalog If-Match/428 and generic Idempotency-Key replay, scan endpoints `/scans/resolve` + pending scans, editions CRUD / work merge / Duplicate Center, genre-tree/tag admin, `/auth/logout` device route, `/view/status|export|backup`, provider rate-limit state endpoints, format/ownership/tag filters, CBR and other comic formats beyond CBZ, QR/fingerprint pairing payload fields. Do not build clients against them until implemented.

