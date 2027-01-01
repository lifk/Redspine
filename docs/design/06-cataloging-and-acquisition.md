# 06 — Cataloging, metadata and acquisition

**Status:** living cataloging/acquisition contract · updated 2027-01-01 (originally drafted 2026-12-22; current implementation status below and in [DEVELOPMENT](../DEVELOPMENT.md))
**Depends on:** [01-product](01-product.md), [02-domain-model](02-domain-model.md), [03-server-architecture](03-server-architecture.md), [07-api-contract](07-api-contract.md).  
**Research input:** [01-library-managers](../research/01-library-managers.md), [03-acquisition-and-metadata](../research/03-acquisition-and-metadata.md).

This document defines how books get into the library, how metadata is fetched and resolved, and how the optional OpenBooks-style IRC acquisition module works. The domain model is doc 02; wire shapes are doc 07.

**As-built status (2027-01-01):** implemented in the Blood packages and v0.0.29 workspace: resumable uploads + EPUB/PDF/CBZ analysis/dedupe + staged imports (list/detail/edit/approve new/existing/reject), auto-approve toggle with conservative complete-EPUB auto-approve, cover pipeline (provider fetch, URL replace, local upload, remove, stored WebP thumb/large variants with EXIF orientation), metadata lookup/re-enrich/claims/accept/lock with **Open Library, Google Books, Hardcover** adapters and optional **Amazon/Goodreads** scraper toggles, Calibre import script, native Blood `redspine-backup` CLI (backup/verify/restore/gc; legacy `scripts/backup.py` compatible), watched inbox (`REDSPINE_INBOX_DIR`, `.processed/`/`.rejected/`), CSV/JSON catalog export, Duplicate Center + work merge, explicit genre-tree/tag admin APIs + Activity panel, Android share-target upload, and IRC acquisition as a durable `acquire.irc` job in detached Landlock-confined worker subprocesses (native TLS egress, persistent ≥10 s search pacing, DCC result list → selection → DCC file → safe extraction → staged import for review, JOIN settle delay `REDSPINE_IRC_JOIN_DELAY_MS` default 8000 ms, CP1252/Latin-1 result decoding, per-job quarantine and retention TTL; see [design 16](16-acquisition-audit.md)). Acquisition is configured through `/api/v1/options`. **Not implemented in the current slice:** camera ISBN scanning / offline scan queue / `/scans/resolve`, web batch-ISBN entry, OPDS catalog feeds, extra providers marked "later"/"optional" below, persisted provider rate-limit token buckets/quotas, custom external metadata providers/edition-level re-enrichment/merged provider ratings, and source-plugin authenticated login/Cloudflare challenges beyond persistent per-source cookies. Library add uses shared Library Add (metadata lookup + manual fields) plus Android SAF picker/share-target; see [design 13](13-screen-catalog.md) for current UI.

---

## 1. Principles

1. **Adding never waits on the network.** A valid ISBN scan or an uploaded file is accepted locally/durably first; metadata lookup and enrichment are background work. Provider failure degrades suggestions, not ownership.
2. **Lookup proposes, the user (or a narrow rule) disposes.** Auto-apply fills empty fields and follows explicit rules; it never silently replaces a non-empty unlocked value with a disagreeing one. Every applied or conflicting claim keeps its source.
3. **Stage before commit.** No incoming file — upload, inbox drop or IRC download — becomes a readable asset without analysis. Untrusted files go to quarantine, then a staged import; approval creates the digital copy/asset in one transaction. **Watched inbox (implemented):** set `REDSPINE_INBOX_DIR` (optional `REDSPINE_INBOX_SETTLE_MS`, default 1000 ms) and the server ticker scans stable regular `.epub`/`.pdf`/`.cbz` files, stages them (duplicate-aware; default `auto_approve` off), enqueues `ingest.analyze`, and moves handled files to `.processed/` or unsupported/invalid files to `.rejected/`. **Export (implemented):** authenticated `GET /api/v1/export?format=json|csv` returns catalog rows with authors/series/genres/formats/rating and reading state/progress (`covered_units`, `coord_total`, `progression_milli`) as a downloadable attachment.
4. **Dedupe at the right level.** Bytes dedupe by SHA-256; bibliographic identity by identifier; fuzzy duplicates are candidates for review, never auto-merges. Re-scanned owned books offer "add another copy".
5. **Providers are adapters with quotas and exit paths.** No core flow depends on one provider. Open Library is the free backbone; Google Books and Hardcover are optional configured providers; paid sources are opt-in.
6. **Acquisition is optional and user-configured.** The IRC module runs as a durable `acquire.irc` job in detached Landlock-confined server worker subprocesses, off by default, with editable default host/channel/bot/nick prefilled in Options and overridable via environment (the original no-defaults separate helper plan is superseded by editable prefills plus worker-process isolation, per-job quarantine and retention cleanup). Redspine hosts no content, does not impersonate OpenBooks, and does not remove DRM.

---

## 2. Adding books

### 2.1 Physical books — offline scan queue (planned / not implemented)

> **As-built status:** no camera/barcode scanner, `/scans/resolve` endpoint, `pending_scan` queue, Review scans screen, or Web batch-ISBN flow exists. The current app adds books through shared Library Add (metadata lookup by title/author/ISBN + manual fields), adds physical copies via `POST /works/{id}/copies` / `PATCH /copies/{id}`, and supports condition/location/ownership/lending fields in Book Detail Copies. The scan flow below remains the target design for a later capture phase.

**Phone flow (original target; API in doc 07 §5 — not implemented).** Scanner opens directly from Library **+** → *Scan ISBN*. CameraX + ZXing reads EAN-13; the same barcode is debounced for 2 seconds. For each decode the app normalizes the ISBN (strip hyphens/spaces; ISBN-10 checksum allows X; convert ISBN-10 to ISBN-13 for matching while keeping the original).

1. **Local check first.** Look up the normalized ISBN in the local SQLite identifier index. If present, show "Already in your library: *title* — N copies" immediately, with *Add another copy* (creates a local pending scan with `confirm_add_copy` intent) or *Skip*. This works offline.
2. **Online resolve.** If online and not locally known, send `POST /scans/resolve` immediately (single scan). If offline or the request fails, store a `pending_scan(scan_id, isbn, scanned_at, state=pending, result=NULL)` and show "Pending — will resolve when online".
3. **Outcomes** (doc 07 §5):
   - `created`: the server found one unambiguous new candidate (or an ISBN-only explicit save) and created work/edition/physical copy. The app caches it and shows a brief confirmation; continuous scanning continues.
   - `already_owned`: no write. The scan moves to the **Review scans** queue with *Add another copy*, *It's a different edition*, *Skip*. `confirm_add_copy: true` + `edition_id` returns `copy_added`.
   - `ambiguous`: no write; the app shows `candidates` (provider matches, existing editions) and lets the user choose one, add a different edition, or save ISBN-only.
   - `not_found`: valid ISBN, no match. Offer manual title/author or **Save with ISBN only** (explicit `incomplete: true`, placeholder title "ISBN 978…"; flagged for later enrichment). Never create ISBN-only records automatically.
   - `invalid_isbn`: re-enter; `provider_unavailable`: keep pending with retry.
4. **Reconnect.** Pending scans are sent in batches of up to 50 (`scan_id` is idempotent for 24 h+); results are applied in order. Unambiguous new books are saved automatically; anything needing a decision goes to Review scans with a badge. The server never silently creates a copy for a scan that resolves to an owned edition.
5. **Optional details** after save: location, condition, acquired date, price/currency, ownership status (`owned`, `lent`, `borrowed`, `sold`, `lost`), notes, lending. One tap, never required.

**Why scan-first beats a form.** Prior art (StoryGraph's Owned Books scanner, CLZ Scanner + Add queue, Libib, BookLore/Grimmory bulk ISBN) converges on scan → queue → immediate ownership feedback. Redspine keeps that rhythm while adding an offline-safe queue and true "add another copy" semantics.

**Other physical-entry paths:**
- **Manual ISBN entry** (same resolve endpoint) and **Add manually** (title + author(s) required; ISBN optional).
- **Bulk ISBN paste / scanner file** in WebView: paste up to 500 ISBNs → resolve/review → save selected; unresolved items stay in the review list.
- **Calibre/CSV import** (§6) brings existing physical records.

**Copy-level fields** (`condition`, `location`, `lent_to`, `lent_at`, `ownership_status`, `acquisition_source`, `price_minor`/`currency`, `notes`) are on the Copy, never on Work/Edition (doc 02 §3.4).

### 2.2 Ebooks — upload, share and inbox

**Sources (current):** Web upload, Android SAF in-app file picker/chunked upload, Android share-target intake (`ACTION_SEND` via `rpQueueShare`, manifest filters for EPUB/PDF/CBZ/ZIP/octet-stream/image), watched `REDSPINE_INBOX_DIR` folder, and IRC downloads staged into imports. Planned/deferred: `ACTION_VIEW` document open-with, background upload resumption after Android process death, and OPDS feeds (§7.3).

**Upload path:** client computes SHA-256 + size (optional but enables early duplicate detection), creates an upload session, sends contiguous chunks (`Content-Range`), completes it; server re-hashes while streaming and verifies. Unfinished uploads expire after 24 h. Unsupported/over-limit types are rejected before storage; duplicates return the existing asset and create no copy.

**Inbox path (implemented):** configure `REDSPINE_INBOX_DIR` (settle window `REDSPINE_INBOX_SETTLE_MS`, default 1000 ms). The server ticker scans stable regular `.epub`/`.pdf`/`.cbz` files, stages them duplicate-aware (auto-approve off by default), enqueues `ingest.analyze`, and moves handled files to `.processed/` or unsupported/invalid files to `.rejected/`.

**Analysis and staging pipeline (as built):** parsing lives in Blood under `packages/server/src/uploads.blood` (server ingest) using the shared pure `packages/epub` parser/flow/layout (with `pkg/html`/`pkg/xml`/`pkg/zip` + vendored `blood_html`), `pkg/pdf` for PDF structure and `cbz.blood` for CBZ; Android's native reader/text model lives in `packages/android/core` (`redspine_android_core`) and also consumes `packages/epub`. The earlier copied spike parser split is consolidated. Staged imports use the `ingest_stage` table (the older `staged_import` table remains a legacy/compatibility shape). Provider lookup runs separately from upload analysis.

```text
receive bytes
  → sniff real type (magic + structure, not extension) and enforce size limit
  → SHA-256 dedupe (existing asset? → duplicate result, show owner)
  → write blob (tmp + fsync + rename), create staged_import(awaiting_analysis)
  → job ingest.analyze:
       format-specific validation (EPUB container/OPF/spine; PDF parse; CBZ container/ComicInfo/page bounds via cbz.blood; fixed-layout EPUB/CBR rejected as unsupported in v1)
       DRM detection → drm_protected (reject, never remove)
       extract embedded metadata (EPUB OPF, PDF XMP/DocInfo)
       build canonical coordinate model (doc 04 §2): epub_text_v1 manifest via text/xhtml packages / PDF page count
       metadata lookup (embedded + providers, with timeouts)
       propose match candidates (existing work/edition) + proposed new work/edition
       auto-approve only if eligible; otherwise staged_import(needs_review)
  → on approval (auto or user): create digital copy + ready asset (+ work/edition if new)
       in one transaction, write claims, FTS + catalog_log, enqueue cover job
  → reject/expire: delete staged import and blob if unreferenced
```

**Analysis states:** `awaiting_analysis → needs_review | duplicate | approved | rejected | failed`. `failed` carries a stable code (`unsupported_format`, `unsupported_fixed_layout`, `drm_protected`, `text_model_failed`, `pdf_unreadable`, `archive_unsafe`, `too_large`). A failed file is kept in quarantine/review for inspection but never becomes an asset.

**Auto-approve eligibility (current implementation).** Auto-approve is opt-in: the Imports toggle sends `auto_approve: true` on upload complete, or the server env `REDSPINE_INGEST_AUTO_APPROVE=1` sets the default (default **off**). It applies only when the file is EPUB with `embedded_complete` (valid title + authors), the title/authors pass validation, and no existing non-deleted work has the same lowercased title + first-author substring; it creates a new work/edition/digital copy/asset only (no attach/update). PDFs (`embedded_complete=false`), duplicates, and anything incomplete land in **Imports → Review**. Provider-conflict/identifier-binding/language checks from the original design are not part of current eligibility.

**Embedded metadata expectations (kept as claims; not authoritative):**
- **EPUB 3.3 OPF:** `dc:identifier`, `dc:title`, `dc:language`, `dc:creator`/`dc:contributor` (with roles), `dc:publisher`, `dc:date`, `dc:subject`, `dc:description`; `belongs-to-collection` + `group-position` for series; Calibre extension meta (`calibre:series`, `calibre:series_index`) if present. The package document is in the ZIP container; spine items are hashed/normalized for the text model.
- **PDF:** XMP and DocInfo (`dc:title`, `dc:creator`, `dc:description`, `dc:subject`, `pdf:Keywords`) are often missing or stale; treat as low-confidence hints. Page count is required. No page rendering during ingest; embedded JavaScript/attachments are never executed.
- **Fixed-layout EPUB / CBR:** not readable in current v1; fixed-layout EPUB markers are rejected and CBR is rejected as `unsupported_format`. CBZ is ingested as a comic archive (`cbz.blood`: `ComicInfo.xml`, natural page order, dimension sniff, page-serving API); read/display support for CBR remains post-v1.
- **DRM:** Adobe ADEPT (EPUB encryption.xml/rights), Kindle/AZW, Readium LCP markers (`META-INF/license.lcpl`) are detected and rejected with `drm_protected`; Redspine never strips DRM. MOBI/AZW3 are rejected as `unsupported_format` in v1 (listed as "not supported/not in v1" in the UI, not silently ignored).

**Archive hardening:** entry count, uncompressed-size and compression-ratio caps; no absolute/traversal paths; no symlinks/hardlinks; extraction only of allowlisted files to a fresh temp directory; normalized filenames; the original blob is never modified.

### 2.3 Duplicate policy

| Level | Signal | Action |
|---|---|---|
| Bytes | SHA-256 of file | Hard duplicate: return existing asset/work/copy; never store a second asset. Optional "add another digital copy" is rarely useful and not offered by default. |
| Edition | Exact identifier (ISBN-13/10 normalized, ASIN when scoped to ebook) | Existing edition: primary action **Add another copy** for physical scans; for imports, attach as a new digital copy only if the asset differs (otherwise caught by SHA). |
| Work | Normalized title + ordered authors (+ language/year/publisher as corroboration; Calibre/CWA-style) | Candidate duplicate requiring user confirmation; admin Duplicate Center shows side-by-side and merge; never auto-merge fuzzy matches. |
| Existing library on scan | Local SQLite check / server `existing_copy_count` | Immediate "already owned" feedback with add-copy/skip choice. |

**Implemented:** Duplicate Center (`GET /api/v1/duplicates`) groups works sharing an ISBN or normalized title+author; Activity shows side-by-side groups and merge actions. `POST /api/v1/works/{id}/merge` merges a duplicate into the path work survivor: moves editions/copies/assets, chapters/progress, authors (deduped), series/genres/tags, personal collections, metadata scores/claims/locks, reading status and source links, then soft-deletes the duplicate with catalog log entries; evidence/positions remain asset-keyed. Remaining gap: `merged_into_id` redirect resolution and a restore window/UI are not wired by the merge endpoint yet (the schema column exists); SHA-256 duplicate results and staged-import review still handle file-level duplicates.

**Different formats are not duplicates.** An owned paperback, an EPUB and a PDF of the same work are separate copies/assets under one work; a matching ISBN between print and ebook editions is handled by Edition rules, not by collapsing them.

---

## 3. Metadata lookup, providers and resolution

### 3.1 Provider set for v1

Implemented provider set (2026-12-27): **Open Library**, **Google Books** (key optional; falls back gracefully), **Hardcover** (optional bearer token), plus optional scraped **Amazon** and **Goodreads** adapters (toggles in Options, default on, graceful failure). Other rows in the table are future candidates with no adapter implemented. Limits were checked 2026-12-22 and still need periodic re-verification; current adapters use `metadata_cache` and per-call timeouts rather than persisted rate-limit buckets (see §3.5).

| Provider | Role in current/planned set | Identifiers accepted | Auth / quota (checked 2026-12-22 / notes) | Strengths / caveats |
|---|---|---|---|---|
| **File-embedded** (OPF, XMP, DocInfo, ComicInfo) | Always first, always free | Internal | None | Exact for this file's edition identifiers/title/language; often incomplete; PDF metadata low-confidence. |
| **Open Library** | Primary free backbone | ISBN-10/13, OCLC, LCCN, OLID; `search.json` exposes many IDs | No auth. 1 req/s default, **3 req/s** with a descriptive `User-Agent` naming Redspine + contact email. API not intended as a bulk backend: cache, no crawling. | Broad editions/identifiers/subjects/covers; trade metadata uneven; subjects are uncontrolled and multilingual — never auto-promote to genres. |
| **Google Books** | Implemented secondary for in-print descriptions, categories, covers | Volume ID, ISBN via `q=isbn:`, other industry identifiers | **API key optional in code** (`GOOGLE_BOOKS_API_KEY`/`REDSPINE_GOOGLEBOOKS_KEY` or Options); keyless calls may hit 429 and Open Library is used as fallback. Per-project quota/terms still apply. | Huge catalogue, good descriptions/categories/cover links; no reliable series field; ghost/duplicate records; categories inconsistent. |
| **Hardcover** | Implemented optional strong source for series, editions (ISBN/ASIN), reader genres/moods, covers | HC book/edition IDs, ISBN-10/13, ASIN | Optional bearer token via `HARDCOVER_API_KEY`/`REDSPINE_HARDCOVER_KEY` or Options. Beta; honor documented quotas/headers. | Best free series/genre/cover data; community-maintained, API may change; commercial/public use restrictions (personal self-hosted app is the v1 target; use OAuth for a wider release). |
| **Amazon** | Implemented optional scraped adapter | ISBN/query via public product/search HTML | No key; Options toggle `metadata_amazon_enabled` (default on in server settings); bounded requests/graceful failure; respect terms/rate limits. | Extra covers/descriptions/prices sometimes; HTML can change or block; low confidence, treat as fallback. |
| **Internet Archive** | Metadata + public-domain scans; never lending files | IA identifier, ISBN, OCLC, LCCN | No auth for metadata; descriptive UA, backoff, prefer bulk; honor 429. | Useful identifiers/dates/subjects; quality varies by scan; access-restricted items must be skipped (no ACS/LCP fetching). |
| **ISBNdb** | Optional paid enrichment (not default) | ISBN-10/13 | Paid plans from $14.99/mo; per-result quotas; API key. | Thema/synopsis/dimensions; skip unless quality gap justifies cost and terms are reviewed. |
| **Comic Vine** | Later, comics only | Comic Vine resource IDs | Free key; non-commercial; 200 req/resource/hour; link-back. | Volumes/issues/characters; no ISBN on issue records. Not needed for book v1. |
| **LibraryThing `thingISBN`** | Optional later edition clustering | ISBN | Token; non-commercial; 1 req/s; revocable. | No general bibliographic API. |
| **Goodreads** | Implemented optional scraped adapter (public autocomplete JSON) | Query/ISBN via public autocomplete | No API key; Options toggle `metadata_goodreads_enabled` (default on in server settings); bounded requests/graceful failure; no official API since 2020, respect site terms/rate limits. | Series/rating/pages/clean descriptions when available; unofficial HTML/JSON can change; treat as lower-confidence claim with source provenance. Keep Goodreads IDs from other providers as identifiers. |

**Provider visibility:** unconfigured providers are not shown. The admin page shows provider status (configured?, last success/error, remaining daily budget if known, paused-until). Provider API keys saved from Options live in SQLite `app_setting` (never echoed to clients; only configured booleans are returned), with env-var fallback (`GOOGLE_BOOKS_API_KEY`/`REDSPINE_GOOGLEBOOKS_KEY`, `HARDCOVER_API_KEY`/`REDSPINE_HARDCOVER_KEY`). There is no separate secrets file; because the keys are stored in the database they are included in database backups, so backups must be protected.

### 3.2 Adapter contract

Each provider adapter implements a small interface: identity and supported fields; `lookupByIsbn(validIsbn13)`; `search(title?, author?, isbn?)`; optional cover fetch (size-limited, fixed host allowlist); declared rate limits/auth; response normalizer to provider-neutral `ProviderCandidate`. Every adapter has recorded JSON fixtures used by unit tests; live smoke tests are opt-in (`-tags live`) and never in CI. Responses are cached in `provider_cache` keyed by provider + normalized query, with positive TTL (e.g. 30 days [target] for bibliographic data, 7 days for covers) and negative TTL (e.g. 24 h [target]); stale cache may be served while revalidating. Requests are coalesced (single-flight) per provider/query.

### 3.3 Identifier and matching priority

1. **User-confirmed values / locks** and the file's own embedded identifiers for its edition.
2. **Exact edition identifiers:** validated ISBN-13 (check digit; 978/979), ISBN-10 (uppercase X allowed; 978-prefixed converted to 13 for lookup; original kept), then ASIN (ebook edition).
3. **Work-level identifiers:** Open Library work/edition IDs, Hardcover book/edition ID, Internet Archive ID, OCLC, LCCN, Goodreads ID as cross-reference only.
4. **Fuzzy matching:** normalized title + ordered authors + language + year/publisher/binding — only as ranked candidates for review, never automatic creation against an existing work, and the reason is shown.

Scope rules: ISBN, ASIN, publisher, publication date, page count, binding, language and cover belong to an **Edition**; series placement, genres and subjects normally belong to the **Work** (subjects may be recorded with edition scope from the source); ratings/reviews from providers are not merged or imported as truth.

### 3.4 Claims, normalization and field precedence

Every provider/embedded value is stored as a `metadata_claim` (entity, field, JSON value, source kind/name/ref, confidence, fetched_at; doc 02 §4). Normalization before comparison/persist:

- Titles: trim/collapse whitespace, NFC, preserve punctuation/subtitles; compute sort title (drop leading articles per configured language, overridable).
- Contributors: split only by provider-structured lists, preserve order; roles mapped (`author`, `translator`, `editor`, `illustrator`, `narrator`, `introduction`, etc.); display name + sort name (`Le Guin, Ursula K.` computed or supplied).
- Dates: partial (`YYYY`, `YYYY-MM`, `YYYY-MM-DD`); reject impossible values (month 13, Feb 30) as claims with a review flag rather than storing invalid dates.
- Language: BCP-47; map common provider names/codes; unknown → no claim.
- Descriptions: sanitize HTML to plain text or a restricted Markdown subset (no raw HTML rendering); cap length.
- Identifiers: normalize/validate as doc 02 §3.7; invalid claims dropped with a log.
- Subjects: keep raw term + scheme (`bisac`, `bic`, `thema`, `lcsh`, `ol`, `google`, `hardcover`, `comicvine`, `user`); never map automatically into curated genres except through explicit rules/user acceptance.

**Field precedence (starting point; configurable per field, not one global provider order):**

| Field | Ranking (highest first) | Notes |
|---|---|---|
| ISBN / edition identifiers | user lock > embedded file > exact-ISBN provider record > IA | Other eligible IDs appended as claims. |
| Title / subtitle | user lock > embedded (ebook edition) > Open Library > Hardcover > Google Books | Disagreement among top sources → `needs_review`, no silent replace. |
| Authors / contributors | user lock > embedded > Open Library > Hardcover > Google Books | Order matters; compare normalized lists. |
| Publisher / imprint | user lock > embedded (ebook) > Open Library > Google Books > Hardcover | Partial dates compared loosely. |
| Publication date | user lock > embedded > Open Library > Google Books > Hardcover > IA | Keep partial precision; conflicts flagged. |
| Language | user lock > embedded > Open Library > Hardcover > Google Books | Normalize to BCP-47. |
| Page count | user lock > embedded (if print-equivalent) > exact-ISBN record (OL/Google/Hardcover) | Provider page counts vary by edition; flag material differences. |
| Series + position | user lock > embedded `belongs-to-collection`/Calibre meta > Hardcover > Open Library | Google Books generally has none. |
| Description | user lock > longer sanitized description among Hardcover / Google Books / Open Library | Never replace a user-edited description; keep alternates as claims. |
| Cover | user upload > extracted embedded cover > exact-ISBN cover (Hardcover > Open Library > Google Books) > work-level fallback | Portrait preferred; dedupe by image hash; record source; respect provider attribution. |
| Subjects/genres suggestions | user assigned curated genres > file subjects > Hardcover genres/moods > Open Library subjects > Google Books categories | Suggestions only; raw terms stored with scheme. |

**Resolution algorithm:**
1. Locked field → keep current value; still record disagreeing claims for the "provider suggests" UI.
2. Empty field → fill from the best available claim for that field (auto-apply, record claim/provenance).
3. Non-empty, unlocked → do not silently replace. Same normalized value from another source records agreement. Materially different value from a source ranked equal/higher marks the field `needs_review` (derived) and shows alternatives with sources; user accepts one (sets + locks) or keeps current (locks current).
4. Confidence numbers are explanatory hints, not magic: derived from identifier exactness (ISBN > OCLC/LCCN > fuzzy), scope exactness (edition-specific > work-level), source authority for the field, and independent agreement. The UI shows the reasons/sources, not only a score.

### 3.5 Provider quota and cache behavior

- **Current implementation:** `metadata_cache` stores per-normalized-query outcomes with TTL; provider calls run sequentially per lookup with a per-call timeout (10 s in the current adapter helper). Missing Google/Hardcover credentials simply skip/fallback; cached negative results are stored distinctly so one failed provider does not block others.
- **Planned from original target:** one persisted token bucket per provider (`provider_state`/`provider_cache`), daily Hardcover budget, parallel provider fan-out with 2.5 s per-provider/4 s total budget, pause-on-`Retry-After` queues, and persisted per-provider status/rate-limit state in Options. These are not implemented yet; never rotate keys/IPs to evade limits when added.
- Attribution: UI detail shows "Metadata sources" and links/provider names where terms require (Google Books, Hardcover aggregate, Comic Vine link-back later). API keys and provider payloads are never sent to Android except normalized candidate fields.

---

## 4. Classification in practice

- **Genres:** one editable hierarchy seeded with a compact top-level set (e.g. Fiction; Science Fiction; Fantasy; Horror; Mystery; Thriller; Romance; Historical Fiction; Literary Fiction; Nonfiction; Biography; Memoir; History; Science; Technology; Philosophy; Religion; Politics; Economics; Self-Help; Health; Travel; Cooking; Art; Poetry; Drama; Comics; Children; Young Adult; Reference; Language; Education; Other). Admin can add/reparent/rename/delete (reparent or clear assignments). A work has at most one primary genre plus secondary genres; assigning a parent includes it in child-filtered browse.
- **Provider subjects as suggestions:** after enrichment, the work detail shows "Suggested genres" with the raw term, scheme and mapped candidate (explicit mapping table or admin rule). Accepting adds a curated genre; "apply to all with this subject" is an explicit bulk rule. Noisy Open Library subjects (people, places, "Interviews") are never auto-applied.
- **Tags:** free-form, normalized, user-created; inline create from book detail; admin tag merge/unused cleanup. Good for "signed", "shelf-talker", "spanish", "to reread". Do not use tags as the canonical genre system.
- **Collections and libraries:** personal, curated, ordered sets of works, stored in personal_collection/personal_collection_item (no cross-user sharing); "Currently reading", "Finished", etc. are reading states, not collections. Automatic classification facets group works by author, series and genre; persisted provider ratings (metadata_score) power minimum-rating filters and rating sort.
- **Reading status:** the shared client/server uses explicit physical/fileless `work_read_status` (`read`/`unread`) plus per-asset `reading_state` (`unread/reading/paused/finished/dnf`, rating/notes) derived from reader progress; finished remains explicit. The full work-level state machine in this line is the design target.
- **As built (2027-01-01):** genre and tag admin CRUD/merge/delete endpoints exist (`/api/v1/genres`, `/api/v1/tags`) with an Activity panel; genre hierarchy parent links and tag normalization are stored. Work genres are assigned on work create/edit; personal work tags/status/score/notes use `/works/{id}/personal`. Provider-subject-to-genre suggestion acceptance/apply-to-all bulk rules remain a design target beyond raw subject claims.

---

## 5. Metadata review and admin workflows

- **Book detail (Blood Android app / Blood WebView):** "Metadata sources" panel lists field → current value (source) → alternatives; buttons accept/lock; "Re-enrich" queues `metadata.enrich`; "Unlock" allows future proposals.
- **Imports → Review:** cover, filename, format, size, hash, embedded metadata, proposed new work/edition and existing match candidates with reasons; editable fields; *Approve as new / Attach to existing / Reject*. Approving uses doc 07 §6.2; edits are saved as user claims and locks before the import is created.
- **Duplicate Center (Activity, implemented):** groups duplicates by shared ISBN or normalized title+author with side-by-side merge; file-level duplicates are still surfaced by SHA-256 results and staged-import review/attach.
- **Genres & tags admin (Activity, implemented):** genre hierarchy and tag list/create/rename/merge/delete via `/api/v1/genres` and `/api/v1/tags`; work genres are edited via work create/edit and personal tags via `PATCH /works/{id}/personal`.
- **Jobs page (Activity, implemented):** covers `ingest.analyze`, `metadata.enrich`, `cover.fetch`, `acquire.irc`, `sources.refresh_chapters` with progress/attempts/cancel/retry and sanitized errors; backup is the native `redspine-backup` CLI, Calibre is a script, and sync compaction is an HTTP endpoint, not job kinds.
- **Undo/restore:** a 30-day soft-delete recovery UI/window is not implemented. Online storage is append-only so rejected/removed imports no longer delete blobs immediately; reclaim unreferenced blobs offline with `redspine-backup gc` (staged-import covers are preserved while pending). Deleting a book sets a soft-delete timestamp for API tombstone/log purposes.

---

## 6. Migration and export

**Calibre import (implemented as standalone script `scripts/calibre_import.py` via the public API with an idempotency journal; not a server job and no dry-run admin UI yet):**
- Source is read-only: open `metadata.db` read-only or copy the DB + library files to a temp staging directory; never write to the Calibre library or `.opf` files. `calibredb` is not required.
- Map Calibre books → Work + Edition + Copy + Assets: title/authors/publisher/date/language/ISBN/series/tags/comments/cover; formats become assets on a digital copy (or physical copy if no files); custom columns mapped to tags/notes/extra where straightforward, otherwise reported as unmapped.
- Dry-run first: report counts, unmapped fields, duplicates, missing files, unsupported formats (MOBI/AZW3 etc. listed, not silently dropped); then import as a resumable job with a manifest of source → Redspine IDs. Re-running is idempotent by Calibre UUID stored as an identifier. Reading progress from Calibre is not imported as evidence (positions/status could be mapped explicitly by the user as manual marks).
- Never call Calibre or write its DB in normal operation; Redspine does not run Calibre conversions in v1.

**CSV/JSON export (implemented):** `GET /api/v1/export?format=json|csv` (session/device auth) returns catalog rows (id, title, authors, series, genres, formats, media kind, physical flag, read status, rating, unread chapters) plus latest-asset reading progress (`covered_units`, `coord_total`, `progression_milli`) as an attachment. JSON is the structured catalog; CSV quotes fields safely and neutralizes formula prefixes. Database/blob backup is the native Blood `redspine-backup` CLI (`backup/verify/restore/gc`; legacy `scripts/backup.py` remains format-compatible; native DB export is bounded at 128 MiB DB image) with `GET /api/v1/backup/status` for safe status/commands.

---

## 7. Acquisition

### 7.1 What OpenBooks does, and what we borrow

OpenBooks (evan-buss/openbooks, MIT; v4.5.0 release 2023-01-08, last commit 2025-04-22) is a Go server/CLI that acts as an IRC client for an ebook channel. Verified from its source and docs on 2026-12-22:

1. Connects over TLS to the configured IRC server (default `irc.irchighway.net:6697`, `InsecureSkipVerify: true`), registers a nick, joins the configured channel (default `#ebooks`), and collects the NAMES list.
2. Searches by sending `PRIVMSG #ebooks :@<searchbot> <query>` (default bot `search`, documented fallback `searchook`). The bot replies with a DCC SEND offer whose filename contains `_results_for`; the client downloads and extracts it, then parses lines like `!Server Author - Title.<ext> ::INFO:: <size>`.
3. Downloading means echoing the selected result line back to the channel; a bot/server then offers the file via another `DCC SEND "<filename>" <ipv4-as-int> <port> <size>`. OpenBooks opens a plain TCP connection to that IP:port, reads exactly `size` bytes, and if the file is a single-file archive extracts the inner file, otherwise keeps the archive.
4. The server mode is stateless: one IRC connection per WebSocket browser client, one client at a time, no database, no job queue, no search/download timeouts, no reconnect/retry, a global search spacing of 10 s by default (CLI 15 s), and optional file persistence (`--persist`). Server-mode downloads are pushed to the browser or served from `/library`.

**Always reuse (with attribution):** result-line grammar, single-file archive rule, channel/event vocabulary, the insight that DCC result parsing is substring-fragile and needs fixtures. **Never reuse as-is:** disabled TLS verification, arbitrary DCC IP/port connections, unsanitized archive paths, no deadlines/retries, no state, no auth, single-browser-client coupling, or impersonating an allow-listed client version. Redspine's module is a clean design using the protocol lessons, not a copy of the code.

### 7.2 Redspine acquisition module (as built, 2027-01-01)

**Configuration.** Acquisition is disabled by default and configured through Shared **Options** (`GET/PUT /api/v1/options`, stored in DB `app_setting`, with environment fallback). The UI prefills editable defaults — IRC host `irc.irchighway.net`, port `6697`, channel `#ebooks`, search bot `search`, client nick `Redspine` — and exposes enable, host, port, channel, bot, nick, optional CA file, TLS certificate verification toggle and timeout (default `REDSPINE_IRC_TIMEOUT_MS=15000`; offer wait `timeout+4 s`). The original “no defaults anywhere” rule is superseded by editable prefilled defaults; no other upstream is bundled. `acquisition_source` reports `options`/`environment`/`disabled` and readiness requires enabled + valid host/port/channel. The Options/Imports copy carries the etiquette/ownership notice (operator is responsible for downloads and network rules).

**Worker/process boundary.** Acquisition runs as the durable job kind `acquire.irc` (implemented in `packages/server/src/acquire.blood`, `acquire_protocol.blood`, `acquire_extract.blood`) inside detached `redspine_server --job-worker` subprocesses with fail-closed Linux Landlock filesystem confinement (`sandbox.blood`, `sandbox_shim.c`): RW DB/blob directories (including per-job `blobs/quarantine/<job-id>/`), RO system CA/DNS files, and no unlisted filesystem access. IRC TLS uses `packages/egress`; DCC policy and extraction are bounded. Search pacing persists the last search timestamp in `app_setting` so separate worker subprocesses still enforce ≥10 s spacing; one download at a time; results are capped (40).

**Two-step request flow and API:**

| Step | Endpoint / behavior |
|---|---|
| Create/search | `POST /api/v1/acquisition/requests` body `{query, author?}` → `201 AcquisitionView` with `state=queued`, a durable `acquire.irc` job id, request id/timestamps; unconfigured → `503 acquisition_not_configured`; empty/invalid query → `422`. |
| List/detail | `GET /api/v1/acquisition/requests` returns caller's latest requests `{items:[AcquisitionView]}`; `GET /requests/{id}` returns one. |
| Search state | Job registers IRC, joins channel, waits the JOIN settle delay (`REDSPINE_IRC_JOIN_DELAY_MS`, default **8000 ms** — fixed after live IRCHighway dropped messages sent within ~5 s of JOIN), sends the search, receives the result list via DCC, decodes text as UTF-8 (optional BOM) then Windows-1252/Latin-1 fallback, parses/filters allowed formats and stores up to 40 results; request state becomes `searching` → `awaiting_selection`. |
| Choose result | `POST /api/v1/acquisition/requests/{id}/select` body `{index}` allowed in `awaiting_selection`; stores selection and queues the download job; request enters `downloading` (via queued/running job). |
| Download/extract/stage | Job echoes the selected result line, waits for DCC offer, applies public/unicast/port/byte/deadline policy, receives exactly the offered size under `blobs/acquire-tmp/<request_id>/`, validates/extracts safely. Multi-file archives fail with a clear error (they are **not** kept as staged archives); allowed ebook formats are checked. The extracted file is written to the blob store, a new `ingest_stage` row is created with `auto_approve=0` and `ingest.analyze` is enqueued; request state becomes `import_queued` with `staged_import_id`. Never auto-imported/auto-approved. |
| Cancel/retry | `POST /requests/{id}/cancel` allowed only in `queued/searching/awaiting_selection/downloading` (else `409 acquisition_not_cancelable`); `POST /requests/{id}/retry` allowed only in `failed/canceled` (else `409 acquisition_not_retryable`), resetting selection/results and queueing a new job. |
| Response shape | `AcquisitionView {id, state, query, author, channel, server_host, server_port, searchbot, selected_title, selected_author, selected_ext, selected_size, results:[{index, server, author, title, ext, size}], filename, sha256, byte_size, staged_import_id, job_id, error, created_at, updated_at}`; states `queued/searching/awaiting_selection/downloading/import_queued/failed/canceled`. |

The old design’s separate `/acquisition/status`, `/searches`, `/config`, `/reconnect` endpoints, `waiting_remote` state, 1 h result TTL, and 90 s timeout were not implemented; use `/options` + the request endpoints above. Request timeouts use `REDSPINE_IRC_TIMEOUT_MS` (default 15 s) plus offer slack. Offsets/timestamps are integer epoch ms in JSON.

**DCC and helper security policy (implemented):** accept offers only from channel-listed/elevated senders and public unicast addresses (reject loopback/private/link-local/multicast/CGNAT/etc. unless explicit loopback test mode env), port allowlist, connect timeout 10 s, idle timeout 30 s, total timeout 300 s by default, byte cap, basename-only filenames, no path traversal, bounded single-file extraction. TLS verification is configurable (`irc_verify_tls` + optional CA file) and is off by default for legacy/self-signed IRC servers; enable verification and a CA when the server supports verified TLS 1.2+. Worker subprocesses use a private per-job quarantine directory for IRC/DCC downloads and extraction and clean it on exit, and the server ticker prunes terminal requests/results and leftover quarantine directories after `REDSPINE_ACQUISITION_RETENTION_S` (default 7 days). Worker subprocesses are additionally confined by Linux Landlock (fail-closed) to the DB/blob directories plus read-only system CA/DNS files, so unlisted filesystem paths are denied while network access stays available; run the server with least privilege and treat operator-configured IRC/DCC as trusted-ish input.

**Guardrails kept:** user-initiated search only; no speculative bulk/crawl queue; persistent ≥10 s search pacing; one download at a time; bounded queue/results/bytes/timeouts (IRC lines ≤64 KiB, results DCC ≤4 MiB, book DCC ≤64 MiB); honest CTCP VERSION reply using `SERVICE_VERSION`; no impersonation of OpenBooks; credentials/nick stay local; Redspine hosts no content and does not remove DRM. See [design 16](16-acquisition-audit.md) for the final audit. Live smoke-level testing against a mock TLS IRC/DCC server plus a real-channel probe informed the JOIN-delay and CP1252 decoding fixes; upstream format/acceptance stability remains subject to change.

### 7.3 Public-domain and standards-based alternatives (later, preferred where available)

- **Project Gutenberg:** public-domain catalog (OPDS 1.x XML feed, CSV/RDF dumps, mirrors; their site asks for human use and may block bots — prefer dumps/OPDS and respect robots/terms).
- **Standard Ebooks:** new-releases Atom feed is publicly accessible (checked 2026-12-22); OPDS feed returned 401 without membership, so full OPDS depends on the user's own credentials.
- **Internet Archive:** public-domain items only; skip access-restricted lending files (DRM/legally contested; no bypass).
- **OPDS catalogs** (Calibre Content Server, Calibre-Web, public-domain feeds): optional user-added catalogs with browser/search/download into staged import. This is a natural later addition after v1; it is not required to use the library.
- **Manual DRM-free files** (purchased from stores, publisher downloads) are always supported through upload/share/inbox and are the recommended path for in-copyright books.

---

## 8. Testing and verification

**As-built coverage (2027-01-01):** the table below is the original target test matrix; implemented status is called out per row and current rolling counts are kept in [DEVELOPMENT](../DEVELOPMENT.md) / [AGENTS.md](../../AGENTS.md).

| Area | Tests (target + current status) |
|---|---|
| Scan flow | **Not implemented / no tests:** planned ISBN normalize/batch outcomes/`scan_id`/offline pending→review tests do not exist because no scanner route/UI exists. Current metadata/copy flows are covered by server/model tests + Web real smoke. |
| Metadata normalizers/merge | Implemented fixtures/coverage in `packages/metadata`, server metadata tests, claims/locks/re-enrich/accept/lock in live smoke; lock/claim scope is work-level. |
| Provider quotas | **Partial:** `metadata_cache` hit/negative/TTL behavior is implemented; fake-clock token buckets/daily budget/single-flight tests are planned with the not-yet-implemented rate-limit state. |
| Ingest safety | Implemented in `packages/server` uploads/ingest tests + live ingest suite: sniff/hash/size/zip bounds/EPUB-PDF-CBZ parsing/DRM/fixed-layout/unsupported/malformed paths; watched inbox staging/`.processed/`/`.rejected/`, CSV/JSON export, Duplicate Center/merge and genre/tag admin covered; CBR rejected as unsupported. |
| Calibre import | Implemented script path is exercised by `scripts/calibre_import.py`/`calibre_test` in the offline gate (`CALIBRE_TEST_OK works=3 assets=3 covers=2 catalog_only=1`); admin dry-run UI/report remains planned. |
| Acquisition | Implemented mock TLS IRC + DCC live suite covering search/results decode (UTF-8/BOM/CP1252)/JOIN-delay flow, two-step select/download, single-file extraction, DCC policy rejections, cancel/retry, staged import handoff, per-job quarantine cleanup and retention TTL. Acquisition runs in detached Landlock-confined worker subprocesses; multi-file archives fail (not kept); a public-network live probe was manual, CI remains mock-only. |
| End-to-end | Web real smoke, ingest/sync/acquire live suites, Android core tests and Phase 4 emulator QA (including share-target upload) cover upload/import review/editing/approval, acquisition staged import and reading. Android scan E2E is not applicable (scanner unimplemented). |

---

## 9. Open questions and risks

1. **IRC Highway acceptance and current format.** No live connection was made during research. Before shipping the module, establish with upstream whether a non-OpenBooks client/version is welcome and re-verify the current result-line grammar and bot names. If not accepted, the module cannot be offered as working.
2. **Google Books key/quota.** Implemented key is optional and keyless 429s fall back to Open Library/other providers; an owner-provided key still improves quota/quality, and Hardcover/Amazon/Goodreads adapters are available as additional sources.
3. **Hardcover API stability and terms.** Beta, per-field request accounting, OAuth recommendation for user-facing apps; re-check limits and policies near implementation. Personal single-user PAT is the v1 assumption.
4. **Publisher/edition matching quality.** Open Library and Google records vary; keep conflicts visible and avoid auto-replacing non-empty fields. Sample 30 real books from the owner's shelves in M4 to tune precedence thresholds.
5. **Text-model ingest rejection rate.** `text_model_failed` rejects malformed EPUBs; measure on a 50+ book corpus in M1/M2 and relax only with parity tests, never by silently dropping tracking.
6. **Calibre edge cases.** Custom columns, multiple formats, missing files and very large libraries: dry-run and mapping report must be reviewed on the owner's actual library before calling SVR-15 done.
7. **Legal review of the IRC module.** Operator responsibility notice is shown in Options/Imports; editable public defaults are prefilled in Options (superseding the original “no bundled defaults” plan). Live IRC testing confirmed the JOIN-settle delay (8000 ms) and CP1252/Latin-1 results decoding fixes; upstream format/acceptance stability and an explicit operator legal review remain open, and the rest of the product is unaffected.

### As-built verification (2027-01-01)

`packages/server` covers uploads/imports/approve/reject/metadata/covers/acquisition/source plugins/Duplicate Center/genre-tag admin in unit and live suites; the offline gate (`scripts/verify-m2.sh`) passes mock TLS IRC/DCC acquisition, ingest (including worker-isolated analysis), sync, contract, backup cross-compat (native + legacy), Calibre import check and Web real smoke. Current rolling counts live in [DEVELOPMENT](../DEVELOPMENT.md), [AGENTS.md](../../AGENTS.md) and [measurements](../measurements/README.md). No tests exist for still-unimplemented scanner, provider-token-bucket, custom external provider or OPDS flows because those routes/features are not present; treat them as future design items, not current behavior.
