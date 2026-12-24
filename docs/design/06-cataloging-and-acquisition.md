# 06 — Cataloging, metadata and acquisition

**Status:** working draft · 2026-12-22  
**Depends on:** [01-product](01-product.md), [02-domain-model](02-domain-model.md), [03-server-architecture](03-server-architecture.md), [07-api-contract](07-api-contract.md).  
**Research input:** [01-library-managers](../research/01-library-managers.md), [03-acquisition-and-metadata](../research/03-acquisition-and-metadata.md).

This document defines how books get into the library, how metadata is fetched and resolved, and how the optional OpenBooks-style IRC acquisition module works. The domain model is doc 02; wire shapes are doc 07.

---

## 1. Principles

1. **Adding never waits on the network.** A valid ISBN scan or an uploaded file is accepted locally/durably first; metadata lookup and enrichment are background work. Provider failure degrades suggestions, not ownership.
2. **Lookup proposes, the user (or a narrow rule) disposes.** Auto-apply fills empty fields and follows explicit rules; it never silently replaces a non-empty unlocked value with a disagreeing one. Every applied or conflicting claim keeps its source.
3. **Stage before commit.** No incoming file — upload, inbox drop or IRC download — becomes a readable asset without analysis. Untrusted files go to quarantine, then a staged import; approval creates the digital copy/asset in one transaction.
4. **Dedupe at the right level.** Bytes dedupe by SHA-256; bibliographic identity by identifier; fuzzy duplicates are candidates for review, never auto-merges. Re-scanned owned books offer "add another copy".
5. **Providers are adapters with quotas and exit paths.** No core flow depends on one provider. Open Library is the free backbone; Google Books and Hardcover are optional configured providers; paid sources are opt-in.
6. **Acquisition is optional and user-configured.** The IRC module runs in a separate helper process, off by default, with no hardcoded network, channel, bot or nick. Redspine hosts no content, does not impersonate OpenBooks, and does not remove DRM.

---

## 2. Adding books

### 2.1 Physical books — offline scan queue

**Phone flow (normative for Android; API in doc 07 §5).** Scanner opens directly from Library **+** → *Scan ISBN*. CameraX + ZXing reads EAN-13; the same barcode is debounced for 2 seconds. For each decode the app normalizes the ISBN (strip hyphens/spaces; ISBN-10 checksum allows X; convert ISBN-10 to ISBN-13 for matching while keeping the original).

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
- **Bulk ISBN paste / scanner file** in web admin: paste up to 500 ISBNs → resolve/review → save selected; unresolved items stay in the review list.
- **Calibre/CSV import** (§6) brings existing physical records.

**Copy-level fields** (`condition`, `location`, `lent_to`, `lent_at`, `ownership_status`, `acquisition_source`, `price_minor`/`currency`, `notes`) are on the Copy, never on Work/Edition (doc 02 §3.4).

### 2.2 Ebooks — upload, share and inbox

**Sources (v1):** Android share/open-with (`ACTION_SEND`/`ACTION_VIEW`), in-app file picker, web admin upload, watched `inbox/` folder, and approved IRC downloads. OPDS catalogs and public-domain feed browsing are listed as later additions (§7.3), not v1 requirements.

**Upload path:** client computes SHA-256 + size (optional but enables early duplicate detection), creates an upload session, sends contiguous chunks (`Content-Range`), completes it; server re-hashes while streaming and verifies. Unfinished uploads expire after 24 h. Unsupported/over-limit types are rejected before storage; duplicates return the existing asset and create no copy.

**Inbox path:** the server watches `$REDSPINE_HOME/inbox/` (debounced + periodic sweep); a file is considered only after its size and mtime are stable for one poll interval and it has no `.part`/`.tmp` suffix. Files are moved (same filesystem) or copied into ingestion, never deleted from inbox until analysis has durably stored the blob + staged import. Network shares/NFS are not recommended for the inbox; the docs warn (SQLite itself must live on local disk).

**Analysis and staging pipeline:** all parsing lives in Blood (`ingest` + `text` + `xhtml` packages, `pkg/zip`, `pkg/pdf`); the same `text` package is used by `reader` on Android, so ingest and app layout share one `epub_text_v1` implementation.

```text
receive bytes
  → sniff real type (magic + structure, not extension) and enforce size limit
  → SHA-256 dedupe (existing asset? → duplicate result, show owner)
  → write blob (tmp + fsync + rename), create staged_import(awaiting_analysis)
  → job ingest.analyze:
       format-specific validation (EPUB container/OPF/spine; PDF parse; fixed-layout EPUB/CBZ/CBR rejected as unsupported in v1)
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

**Auto-approve eligibility.** Android share imports may default to auto-approve when **all** hold: valid format + coordinate model built; embedded title and at least one contributor present; no provider conflict on title/authors/publisher; no existing edition with the same identifier or same normalized title+author+language+binding; file hash not duplicate. Settings expose "Auto-add shared files when metadata is complete" (default on for share intent, off for inbox/IRC). Everything else lands in **Imports → Review**, with the proposed match and provider evidence. The API returns `state` so the app knows which screen to show.

**Embedded metadata expectations (kept as claims; not authoritative):**
- **EPUB 3.3 OPF:** `dc:identifier`, `dc:title`, `dc:language`, `dc:creator`/`dc:contributor` (with roles), `dc:publisher`, `dc:date`, `dc:subject`, `dc:description`; `belongs-to-collection` + `group-position` for series; Calibre extension meta (`calibre:series`, `calibre:series_index`) if present. The package document is in the ZIP container; spine items are hashed/normalized for the text model.
- **PDF:** XMP and DocInfo (`dc:title`, `dc:creator`, `dc:description`, `dc:subject`, `pdf:Keywords`) are often missing or stale; treat as low-confidence hints. Page count is required. No page rendering during ingest; embedded JavaScript/attachments are never executed.
- **Fixed-layout EPUB / CBZ / CBR:** not supported in v1; rejected at ingest with `unsupported_fixed_layout` or `unsupported_format`, and never listed as readable. They are post-v1 formats.
- **DRM:** Adobe ADEPT (EPUB encryption.xml/rights), Kindle/AZW, Readium LCP markers (`META-INF/license.lcpl`) are detected and rejected with `drm_protected`; Redspine never strips DRM. MOBI/AZW3 are rejected as `unsupported_format` in v1 (listed as "not supported/not in v1" in the UI, not silently ignored).

**Archive hardening:** entry count, uncompressed-size and compression-ratio caps; no absolute/traversal paths; no symlinks/hardlinks; extraction only of allowlisted files to a fresh temp directory; normalized filenames; the original blob is never modified.

### 2.3 Duplicate policy

| Level | Signal | Action |
|---|---|---|
| Bytes | SHA-256 of file | Hard duplicate: return existing asset/work/copy; never store a second asset. Optional "add another digital copy" is rarely useful and not offered by default. |
| Edition | Exact identifier (ISBN-13/10 normalized, ASIN when scoped to ebook) | Existing edition: primary action **Add another copy** for physical scans; for imports, attach as a new digital copy only if the asset differs (otherwise caught by SHA). |
| Work | Normalized title + ordered authors (+ language/year/publisher as corroboration; Calibre/CWA-style) | Candidate duplicate requiring user confirmation; admin Duplicate Center shows side-by-side and merge; never auto-merge fuzzy matches. |
| Existing library on scan | Local SQLite check / server `existing_copy_count` | Immediate "already owned" feedback with add-copy/skip choice. |

Merging two works (admin or owner) reassigns editions, contributions, series links, genres, tags, personal collections, reading states and annotations' `work_id`; reading evidence/positions remain keyed to their assets (which move with their editions). Losing work ID gets `merged_into_id`; operation is logged and reversible by an admin restore window where feasible (at minimum an undo toast/short window).

**Different formats are not duplicates.** An owned paperback, an EPUB and a PDF of the same work are separate copies/assets under one work; a matching ISBN between print and ebook editions is handled by Edition rules, not by collapsing them.

---

## 3. Metadata lookup, providers and resolution

### 3.1 Provider set for v1

Limits are as documented on 2026-12-22 and must be re-verified before release; adapters store rate-limit state so changes are configuration, not code rewrites.

| Provider | Role in v1 | Identifiers accepted | Auth / quota (checked 2026-12-22) | Strengths / caveats |
|---|---|---|---|---|
| **File-embedded** (OPF, XMP, DocInfo, ComicInfo) | Always first, always free | Internal | None | Exact for this file's edition identifiers/title/language; often incomplete; PDF metadata low-confidence. |
| **Open Library** | Primary free backbone | ISBN-10/13, OCLC, LCCN, OLID; `search.json` exposes many IDs | No auth. 1 req/s default, **3 req/s** with a descriptive `User-Agent` naming Redspine + contact email. API not intended as a bulk backend: cache, no crawling. | Broad editions/identifiers/subjects/covers; trade metadata uneven; subjects are uncontrolled and multilingual — never auto-promote to genres. |
| **Google Books** | Secondary for in-print descriptions, categories, covers | Volume ID, ISBN via `q=isbn:`, other industry identifiers | **API key required in practice** (keyless probe returned 429 quota exceeded). Per-project quota read in Cloud console; configure key in secrets; attribution/link terms; no charging users without agreement. | Huge catalogue, good descriptions/categories/cover links; no reliable series field; ghost/duplicate records; categories inconsistent. |
| **Hardcover** | Optional strong source for series, editions (ISBN/ASIN), reader genres/moods, covers | HC book/edition IDs, ISBN-10/13, ASIN | Bearer PAT or OAuth. Beta. Free tier **5,000 requests/day, burst 10, 60/min**; Supporter 50k/day. Each top-level GraphQL field counts; honor `Retry-After`/rate headers; 30 s query timeout. | Best free series/genre/cover data; community-maintained, API may change; commercial/public use restrictions (personal self-hosted app is the v1 target; use OAuth for a wider release). |
| **Internet Archive** | Metadata + public-domain scans; never lending files | IA identifier, ISBN, OCLC, LCCN | No auth for metadata; descriptive UA, backoff, prefer bulk; honor 429. | Useful identifiers/dates/subjects; quality varies by scan; access-restricted items must be skipped (no ACS/LCP fetching). |
| **ISBNdb** | Optional paid enrichment (not default) | ISBN-10/13 | Paid plans from $14.99/mo; per-result quotas; API key. | Thema/synopsis/dimensions; skip unless quality gap justifies cost and terms are reviewed. |
| **Comic Vine** | Later, comics only | Comic Vine resource IDs | Free key; non-commercial; 200 req/resource/hour; link-back. | Volumes/issues/characters; no ISBN on issue records. Not needed for book v1. |
| **LibraryThing `thingISBN`** | Optional later edition clustering | ISBN | Token; non-commercial; 1 req/s; revocable. | No general bibliographic API. |
| **Goodreads** | Do not integrate | (IDs as cross-references only) | No new API keys since 2020. | Scraping not supported; keep Goodreads IDs found in Open Library/Hardcover as identifiers. |

**Provider visibility:** unconfigured providers are not shown. The admin page shows provider status (configured?, last success/error, remaining daily budget if known, paused-until). Provider API keys live only in the server secrets file.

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

- One token bucket per provider persisted in `provider_cache`/`provider_state`: Open Library 1 req/s (3 with contact UA), Hardcover burst 10 + 60/min + daily 5k/50k, Google per-project quota (default conservative 1 req/s, pause on 429/quota errors), IA ≥ 1 req/s with backoff, ISBNdb per plan. Honor `Retry-After` and pause the whole provider queue; never work around a 429 by rotating keys/IPs.
- Requests per scan/lookup: embedded first, then configured providers in parallel with a per-provider timeout (e.g. 2.5 s [target]); the overall synchronous lookup path caps at ~4 s and returns partial results with per-provider status (`ok`, `timeout`, `rate_limited`, `not_configured`, `error`). Background enrichment has no 4 s cap beyond per-call timeouts.
- Cache negative results and failures distinctly; a failed provider does not poison a successful provider's cache.
- Attribution: UI detail shows "Metadata sources" and links/provider names where terms require (Google Books, Hardcover aggregate, Comic Vine link-back later). API keys and provider payloads are never sent to Android except normalized candidate fields.

---

## 4. Classification in practice

- **Genres:** one editable hierarchy seeded with a compact top-level set (e.g. Fiction; Science Fiction; Fantasy; Horror; Mystery; Thriller; Romance; Historical Fiction; Literary Fiction; Nonfiction; Biography; Memoir; History; Science; Technology; Philosophy; Religion; Politics; Economics; Self-Help; Health; Travel; Cooking; Art; Poetry; Drama; Comics; Children; Young Adult; Reference; Language; Education; Other). Admin can add/reparent/rename/delete (reparent or clear assignments). A work has at most one primary genre plus secondary genres; assigning a parent includes it in child-filtered browse.
- **Provider subjects as suggestions:** after enrichment, the work detail shows "Suggested genres" with the raw term, scheme and mapped candidate (explicit mapping table or admin rule). Accepting adds a curated genre; "apply to all with this subject" is an explicit bulk rule. Noisy Open Library subjects (people, places, "Interviews") are never auto-applied.
- **Tags:** free-form, normalized, user-created; inline create from book detail; admin tag merge/unused cleanup. Good for "signed", "shelf-talker", "spanish", "to reread". Do not use tags as the canonical genre system.
- **Collections and libraries:** personal, curated, ordered sets of works, stored in personal_collection/personal_collection_item (no cross-user sharing); "Currently reading", "Finished", etc. are reading states, not collections. Automatic classification facets group works by author, series and genre; persisted provider ratings (metadata_score) power minimum-rating filters and rating sort.
- **Reading status** is a per-user state machine: `unread`, `reading`, `paused`, `finished`, `dnf`; `finished` explicit; rating/notes optional.

---

## 5. Metadata review and admin workflows

- **Book detail (Blood Android app / Blood Web admin):** "Metadata sources" panel lists field → current value (source) → alternatives; buttons accept/lock; "Re-enrich" queues `metadata.enrich`; "Unlock" allows future proposals.
- **Imports → Review:** cover, filename, format, size, hash, embedded metadata, proposed new work/edition and existing match candidates with reasons; editable fields; *Approve as new / Attach to existing / Reject*. Approving uses doc 07 §6.2; edits are saved as user claims and locks before the import is created.
- **Duplicate Center (web admin):** groups by identifier, hash and fuzzy title/author candidates; side-by-side merge with keep choices; dismiss pair to avoid repeated suggestions.
- **Jobs page:** enrichment, analysis, covers, backups, GC and acquisition with progress, retries, cancel, sanitized errors.
- **Undo/restore:** soft-deleted works/copies/imports are recoverable for 30 days [target] unless the user explicitly purges; import rejection frees unowned blobs immediately.

---

## 6. Migration and export

**Calibre import (v1 requirement SVR-15):**
- Source is read-only: open `metadata.db` read-only or copy the DB + library files to a temp staging directory; never write to the Calibre library or `.opf` files. `calibredb` is not required.
- Map Calibre books → Work + Edition + Copy + Assets: title/authors/publisher/date/language/ISBN/series/tags/comments/cover; formats become assets on a digital copy (or physical copy if no files); custom columns mapped to tags/notes/extra where straightforward, otherwise reported as unmapped.
- Dry-run first: report counts, unmapped fields, duplicates, missing files, unsupported formats (MOBI/AZW3 etc. listed, not silently dropped); then import as a resumable job with a manifest of source → Redspine IDs. Re-running is idempotent by Calibre UUID stored as an identifier. Reading progress from Calibre is not imported as evidence (positions/status could be mapped explicitly by the user as manual marks).
- Never call Calibre or write its DB in normal operation; Redspine does not run Calibre conversions in v1.

**CSV/JSON import/export:** CSV for catalogue fields/copies; JSONL for full-fidelity export; blobs exported by original filename in a manifest. Admin export includes all shared catalog + personal state (versioned JSON schema) so leaving Redspine is always possible.

---

## 7. Acquisition

### 7.1 What OpenBooks does, and what we borrow

OpenBooks (evan-buss/openbooks, MIT; v4.5.0 release 2023-01-08, last commit 2025-04-22) is a Go server/CLI that acts as an IRC client for an ebook channel. Verified from its source and docs on 2026-12-22:

1. Connects over TLS to the configured IRC server (default `irc.irchighway.net:6697`, `InsecureSkipVerify: true`), registers a nick, joins the configured channel (default `#ebooks`), and collects the NAMES list.
2. Searches by sending `PRIVMSG #ebooks :@<searchbot> <query>` (default bot `search`, documented fallback `searchook`). The bot replies with a DCC SEND offer whose filename contains `_results_for`; the client downloads and extracts it, then parses lines like `!Server Author - Title.<ext> ::INFO:: <size>`.
3. Downloading means echoing the selected result line back to the channel; a bot/server then offers the file via another `DCC SEND "<filename>" <ipv4-as-int> <port> <size>`. OpenBooks opens a plain TCP connection to that IP:port, reads exactly `size` bytes, and if the file is a single-file archive extracts the inner file, otherwise keeps the archive.
4. The server mode is stateless: one IRC connection per WebSocket browser client, one client at a time, no database, no job queue, no search/download timeouts, no reconnect/retry, a global search spacing of 10 s by default (CLI 15 s), and optional file persistence (`--persist`). Server-mode downloads are pushed to the browser or served from `/library`.

**Always reuse (with attribution):** result-line grammar, single-file archive rule, channel/event vocabulary, the insight that DCC result parsing is substring-fragile and needs fixtures. **Never reuse as-is:** disabled TLS verification, arbitrary DCC IP/port connections, unsanitized archive paths, no deadlines/retries, no state, no auth, single-browser-client coupling, or impersonating an allow-listed client version. Redspine's module is a clean design using the protocol lessons, not a copy of the code.

### 7.2 Redspine acquisition module

**Configuration.** Disabled by default. The owner enters: IRC host, port, TLS on/off, channel, search bot nick, client nick (non-anonymous, per upstream rules), optional fallback search bot, allowed formats, max result count, search spacing (minimum 10 s enforced), max concurrent downloads (1 in v1), max file bytes, DCC port policy, quarantine retention. There is no default network/channel/bot/nick in code. The admin page shows upstream rules/etiquette and a legal notice: the operator is responsible for what they download and for following the network's rules.

**Process boundary.** `redspine acquire-worker` is a separate process with no database or API-token access. It is spawned on demand by the server when the module is enabled and configured, and communicates over stdin/stdout JSON lines (or a private Unix socket) authenticated with a per-spawn random token. Commands: `search`, `download`, `cancel`, `status`, `shutdown`. Events: state changes, results, bytes progress, completion with the quarantined file path/size/sha256, errors. The worker works only inside `quarantine/<request_id>/` and may read no other data directory. It exits when idle if the server requests it; the server restarts it with backoff on crash.

**Server-side job flow:**

| Stage | Owner | Behaviour |
|---|---|---|
| Search requested | Server | `POST /acquisition/searches` only on explicit user query; one active search per server by default; no background suggestions. |
| Connect / send query | Worker | Lazy IRC session; honest client identity (CTCP VERSION = "Redspine <version>"); send query once; never re-send automatically. |
| Wait for results | Worker → server | Results offered by DCC (small file/result list) are received with the same DCC policy as books and parsed; search job state `waiting_remote` with a bounded timeout (e.g. 90 s [target]); no automatic re-send or polling — after a timeout the user may retry manually. |
| Results stored | Server | `acquisition_search.results` with opaque `result_id`s; TTL 1 h [target]; Android polls the search endpoint. |
| Download requested | Server | `POST /acquisition/requests` validates result ID/TTL; queue depth cap; one download at a time in v1; spacing between commands. |
| Request sent | Worker | Echoes the selected result line exactly as returned; waits for DCC offer with timeout; captures offered filename/IP/port/size. |
| DCC receive | Worker | Policy checks (below), reads exactly `size` bytes to a `.part` file with connect/read deadlines and byte cap, hashes while writing; cancels on user request or deadline. |
| Extraction | Worker | In the request directory: if a single-file archive, extract the single allowed ebook to a new file with traversal/bomb protections; if multiple files, keep the archive as a staged item (never serve executable content). Record hashes for original and extracted files. |
| Hand-off | Server | Copies the completed file(s) from quarantine to the blob store, runs its own sniff/hash/size checks, creates a `staged_import` (source `irc`, unverified-external marker) and queues `ingest.analyze`; request state `awaiting_review` or `failed`. Never auto-imported by default. |
| Cleanup | Server | Quarantine files deleted after 7 days [target] or on rejection/expiry; partial downloads removed on cancel/error. |

**DCC and helper security policy:**
- Accept an offer only from a nickname that is in the channel and marked as a server/operator/elevated (`~ & @ % +` from NAMES, or an explicit allow-list configured by the owner) AND whose advertised IP is a public unicast address. Reject loopback, private (RFC 1918), link-local, multicast, broadcast, unspecified, carrier-grade NAT (100.64/10) and IPv6 unique-local/link-local/multicast addresses. If the DCC IP differs from the sender's resolved host, require it to be in the configured/observed server allow-list; never connect to an IP taken from a result line or filename.
- Port allow-list: non-privileged ports (e.g. 1024–65535, configurable); reject 0/blocked. Enforce connect timeout (10 s [target]), idle/read timeout (30 s [target]), total timeout (configurable by cap/throughput), hard byte cap, and no parallel DCC connections. DCC is plain TCP by protocol; integrity comes from the server-side hash + sniff + analysis, not from trust in the sender.
- IP/host policy runs before any socket connect, preventing SSRF into the server's LAN. The worker has no DB/API credentials, so even a compromise cannot read the library catalog; it does have network reachability and its quarantine directory, so run it as an unprivileged user with the smallest writable set.
- Filename handling: basename only; strip control chars and path separators; cap length; never use the offered name as a filesystem path segment directly (use request ID directory + generated name; store the offered name as metadata).

**State machines:**

- Job (server): `queued → running → succeeded | failed | canceled | waiting_retry`; acquisition jobs also expose a sub-state `waiting_remote` while the worker waits for the bot/search results.
- Search: `queued → searching → done | failed | canceled | expired`.
- Request: `queued → connecting → waiting_offer → downloading → extracting → handed_off → imported` or `failed | canceled | expired`, where `handed_off` maps to a `staged_import` that may be `needs_review`, `approved` or `rejected`.
- Retries: worker crash/network loss before any offer → job returns to `queued` with backoff; no duplicate search echo within the spacing window; repeated failures pause the module and surface the error. A request whose offer never arrives times out and remains failed with a clear message ("download server did not offer the file; try another result/server") — it never loops requests.

**Etiquette and legal guardrails (enforced or prominently documented):**
- User-initiated searches only; no automated bulk searching, no crawling, no queue of speculative queries. Show rate-limit waits honestly.
- Minimum 10 s between searches (OpenBooks default/minimum), one active search, one download at a time, bounded queue, bounded result count. Do not auto-retry a query just because results are poor.
- Honest client version; a non-anonymous nick; follow channel topic/operator instructions and upstream bot lists. If the network does not accept a non-OpenBooks client, the module documents that and remains unavailable — no impersonation of OpenBooks' allow-listed version string.
- No bundled upstream defaults in UI beyond placeholder help text; no hosted service, no sharing of search results between installations; credentials/nicks stay local.
- Redspine does not operate, host, index or curate a catalogue of copyrighted downloads. The module is a generic IRC/DCC client configured by the operator, who is responsible for copyright and network rules. This design was prepared without connecting to or testing the live channel; upstream acceptance and format stability are open questions (§9).

### 7.3 Public-domain and standards-based alternatives (later, preferred where available)

- **Project Gutenberg:** public-domain catalog (OPDS 1.x XML feed, CSV/RDF dumps, mirrors; their site asks for human use and may block bots — prefer dumps/OPDS and respect robots/terms).
- **Standard Ebooks:** new-releases Atom feed is publicly accessible (checked 2026-12-22); OPDS feed returned 401 without membership, so full OPDS depends on the user's own credentials.
- **Internet Archive:** public-domain items only; skip access-restricted lending files (DRM/legally contested; no bypass).
- **OPDS catalogs** (Calibre Content Server, Calibre-Web, public-domain feeds): optional user-added catalogs with browser/search/download into staged import. This is a natural later addition after v1; it is not required to use the library.
- **Manual DRM-free files** (purchased from stores, publisher downloads) are always supported through upload/share/inbox and are the recommended path for in-copyright books.

---

## 8. Testing and verification

| Area | Tests |
|---|---|
| Scan flow | Normalize/validate ISBN-10/13 + check digits; batch outcomes (created, copy added, already owned, ambiguous, not found, invalid, provider unavailable); idempotent `scan_id`; offline pending→review transitions; no auto-copy for owned ISBN. |
| Metadata normalizers/merge | Golden fixtures per provider; field-ranking cases; agreement vs material conflict; locked fields never overwritten; fuzzy candidates never auto-create; ISBN-10↔13; partial dates; Unicode titles/authors. |
| Provider quotas | Fake clock token buckets; 429/Retry-After; daily Hardcover budget; cache hit/negative TTL; single-flight; partial lookup under timeouts. |
| Ingest safety | Malformed/zip-bomb/traversal EPUBs; DRM stubs (ADE/LCP/Kindle markers); huge spine; PDF parse failures; MIME/extension mismatches; duplicate hash; image-only spine. |
| Calibre import | Fixture `metadata.db` + files; dry-run report; idempotent re-run; source files untouched (hash before/after); unsupported formats reported. |
| Acquisition | Mock IRC server + DCC sender (OpenBooks has one to model from) for: result parsing, single-file archive extraction, multi-file archive kept, DCC policy rejection matrix (private IP, bad port, non-server nick, oversized, timeout), cancellation, worker crash/restart, quarantine hand-off; no live-channel tests in CI. |
| End-to-end | Android scan/upload/import review against reference server; acquisition staged import path tested with mock worker fixtures; all provider tests run from recorded fixtures. |

---

## 9. Open questions and risks

1. **IRC Highway acceptance and current format.** No live connection was made during research. Before shipping the module, establish with upstream whether a non-OpenBooks client/version is welcome and re-verify the current result-line grammar and bot names. If not accepted, the module cannot be offered as working.
2. **Google Books key/quota.** Keyless requests already fail with 429; decide whether the owner will create a Google Cloud API key, and whether Hardcover (token) is preferred as the second provider.
3. **Hardcover API stability and terms.** Beta, per-field request accounting, OAuth recommendation for user-facing apps; re-check limits and policies near implementation. Personal single-user PAT is the v1 assumption.
4. **Publisher/edition matching quality.** Open Library and Google records vary; keep conflicts visible and avoid auto-replacing non-empty fields. Sample 30 real books from the owner's shelves in M4 to tune precedence thresholds.
5. **Text-model ingest rejection rate.** `text_model_failed` rejects malformed EPUBs; measure on a 50+ book corpus in M1/M2 and relax only with parity tests, never by silently dropping tracking.
6. **Calibre edge cases.** Custom columns, multiple formats, missing files and very large libraries: dry-run and mapping report must be reviewed on the owner's actual library before calling SVR-15 done.
7. **Legal review of the IRC module.** Operator responsibility notice and upstream rules must be visible in admin; no bundled defaults. If the module cannot be shipped responsibly, the rest of the product is unaffected.