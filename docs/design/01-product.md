# 01 — Product definition

**Status:** living product contract · updated 2027-01-01 (originally drafted 2026-12-22; current as-built screens in [13 — screen catalog](13-screen-catalog.md), architecture/verification in [DEVELOPMENT](../DEVELOPMENT.md))
**Working title:** Redspine (provisional; server + Android reader)  
**Depends on:** nothing. **Feeds:** every other design doc.

**Current implementation status (2027-01-01):** server, shared Web/Android client, native Android pairing/reader, sync, uploads/ingest, metadata, covers, acquisition, backup/restore and Calibre import are implemented and verified in the Blood v0.0.30 workspace (latest gate **PASS=26 FAIL=0**; rolling counts in [DEVELOPMENT](../DEVELOPMENT.md) and [AGENTS.md](../../AGENTS.md)). Current phone shell is four tabs **Home · Library · Explore · More**; Book Detail has four tabs **About · Reading · Copies · Metadata**; no global Manage/Done mode; **Up Next** is deliberately deferred; media-kind (`book|light_novel|manga|webtoon`) is a server catalog partition with online manga/webtoon and light-novel chapter readers. Implemented since earlier drafts: watched inbox and Android share-target intake, CSV/JSON catalog export, Duplicate Center/work merge, genre/tag admin, Reading stats screen, native Blood `redspine-backup` CLI (legacy `scripts/backup.py` compatible), detached Landlock-confined job workers with per-job quarantine and retention cleanup, offline chapter downloads, paged RTL/LTR/spread chapter reader with seamless next-chapter scroll, EPUB/Light-Novel illustration zoom lightbox, and opt-in source plugins including the confined PsychoScript JS plugin. Still planned/deferred from this definition: continuous barcode/CameraX ISBN scanning and offline scan queue, a full on-device bsqlite catalog mirror/offline management browsing, PDF rotation/pinch zoom and PDF annotations/TTS, fixed-layout EPUB/CBR/MOBI/AZW3, auto-download-ahead/remove-after-read preferences, custom external metadata providers/edition-level re-enrichment/merged provider ratings, generic Idempotency-Key/If-Match preconditions, provider rate-limit token buckets, manual TalkBack/hardware QA, and IRC TLS verification remains opt-in/off by default. “WebView” below means the shared Web client; “Acquire tab/screen” is now Explore requests + the Request a book sheet + Imports/Options.

---

## 1. What we are building

A personal, self-hosted **library of record** for every book you own or read — printed and digital — with a fast cataloging workflow, metadata that arrives by itself, and an Android reader that knows what you have actually read.

One product with three parts:

- **Redspine server** — the authority for the catalog, files, metadata, reading history and acquisition jobs. Small, fast, runs on a home server, no cloud dependency.
- **Shared client (`redspine_client`)** — the Blood UI/model package used by the **Web client** (`packages/web`, a `pkg/ui` wasm host) and as the **Android app's main shell** (Home, Library, Explore, More/More sheet, Imports, Activity, Devices, Options and Book Detail; management is online-only and desktop Web adds workbench views).
- **Redspine Reader (Android)** — native Blood pairing, Keystore/TLS, offline EPUB/PDF reader, reading-progress outbox/sync and thin media bridges. It reads downloaded books and records/annotates/syncs offline; catalog browsing and management need a server connection in the current slice.

The server also ships the **Blood Web client** for bulk work that is miserable on a phone (catalog browsing, fixing metadata, reviewing imports, configuring acquisition). It is a viewing-first Web shell, not a second reader; management sections are always available (the earlier global Manage/Done toggle was retired — see [design 11](11-visual-revamp-obsidian-crimson.md)), with contextual Edit book / Edit settings controls.

**Reference implementation: Blood-first.** Redspine exists to test Blood, so the server, Web client, Android app, reader and shared packages are written in **Blood** (currently pinned to **v0.0.30** in `.blood-version`/`workspace.blood`, upgraded 2027-01-01 — see [M69](../measurements/M69-blood-0.0.30-upgrade.md), [M63](../measurements/M63-blood-0.0.29-upgrade.md), [M64](../measurements/M64-blood-adoption-backup-jobs-json.md), [M60](../measurements/M60-blood-0.0.28-upgrade-community.md), [M42](../measurements/M42-blood-0.0.26-upgrade.md) and [M41](../measurements/M41-blood-0.0.25-upgrade.md); originally started on v0.0.19): `pkg/http` + `bsqlite`/`sql.sqlite` on the server, shared `redspine_client` + `pkg/ui`/`ui.web` for Web and Android, `pkg/ui`/`ui.android` + C23/Vulkan/JNI NDK host for Android, and a Blood-native reader. Whatever Blood lacks is **built in Blood or ported** from Rust/other languages; audited native libraries are wrapped via FFI only where necessary. Rust and Rune are donor/fallback only, not a runtime baseline (ADR-005/014/016). v1 reads reflowable EPUB 2/3 (documented style subset) and rasterized PDF pages; fixed-layout EPUB and CBR comics follow later (CBZ and online manga/webtoon/light-novel chapters are implemented).

### The three claims v1 must make true

1. **Adding is faster than not cataloging.** A physical book goes from barcode (planned scanner; current UI offers manual/ISBN lookup) to saved copy in one scan and one confirmation. An ebook uploaded through the Web/Android picker or Android share-target (or dropped into the watched inbox) is deduplicated, parsed, enriched and readable without manual data entry.
2. **The catalog matches reality.** Physical copies are first-class objects, not fake ebook records. A work can have several editions, several copies, and several files; owning the same book as paperback and EPUB is normal, not a duplicate.
3. **Read means read.** Reading progress is **evidence of what was actually visible in the reader**, not the furthest place reached. A jump from page 10 to page 300 records the new position but adds no read pages; content counts only after it has stayed visible long enough. PDF and comics use pages; reflowable EPUB uses a layout-independent text model, because its rendered "pages" change with font and screen. Position, covered amount, furthest read and finished are separate facts.

---

## 2. Problem and context

Book collectors and readers spread their library across Calibre-style folders, a shelf of paper books, Kindle/Play Books libraries, notes apps and memory. Existing self-hosted tools optimize for one half of the problem:

- Library servers are good at *ebook files* and weak at *physical copies, quick mobile cataloging and metadata provenance*.
- Readers are good at *displaying one file* and weak at *library ownership, sync semantics and truthful page-level reading history*.
- Download tools like OpenBooks make IRC ebook search usable, but stop at "a file landed on disk"; they do not catalog, classify, enrich or read it.

Redspine closes the loop: **catalog → acquire or import → read → remember**, on a server the owner controls and a reader that works offline.

### Primary user

The owner: a technical, self-hosting reader with hundreds to low thousands of books, an Android phone/tablet, a home server, and a preference for DRM-free files and owned data. A household member may share the server later, so every per-user table carries a `user_id` from day one, even though v1 ships a single-owner setup.

### Jobs to be done

| # | Job | Done when |
|---|---|---|
| J1 | "I just bought / received this book; put it in my library before I forget." | Physical copy exists with cover, title, author(s), ISBN and a shelf location; takes seconds per book. |
| J2 | "I have an ebook file; add it without typing metadata." | File is hashed, parsed, enriched, attached to the right work/edition and available offline on the phone. |
| J3 | "Do I own this, and in which format?" | One search answers with works, editions, copies, formats and reading status. |
| J4 | "Organize by genre, tags and my own collections." | Genres use a controlled hierarchy; tags are free-form; collections are curated; provider suggestions never overwrite my choices. |
| J5 | "Find a book via IRC and keep it." | OpenBooks-style search and download runs server-side, with a queue and a safe hand-off into the library. |
| J6 | "Read on my phone, offline, comfortably." | EPUB and PDF open instantly, typography/theme controls work, highlights/notes/bookmarks persist. |
| J7 | "Continue on another device without losing my place or lying to me about progress." | Positions stay per device and resume prompts when devices diverge; evidence merges by set union; the app shows resume point, covered percent and read map; finished is explicit. |
| J8 | "See what I've read and how much." | Per-book read map, sessions, pages/time read, finished list — without conflating "opened at the end" with "read". |

---

## 3. Design principles

1. **Ownership is modeled, not inferred.** Work → Edition → Copy → Asset keeps "the book", "this printing", "my copy" and "this file" distinct.
2. **Evidence over guesses.** Metadata is kept with its source and confidence. User edits are locks; enrichment proposes, it does not overwrite.
3. **The server is the hub; the phone is not a thin client.** Everything needed to read a downloaded book works offline, including progress capture and annotations.
4. **Reading truth is evidence-based.** Positions are per device and may jump anywhere; evidence grows only from actual visibility and is hidden only by an explicit unread/reset mask. Skipping never fills gaps.
5. **One writer, durable jobs, boring storage.** SQLite in WAL mode, content-addressed files, a durable SQLite-backed job queue executed by detached Landlock-confined worker subprocesses. No message broker, no Redis, no Elasticsearch, no Kubernetes.
6. **Acquisition is a module, not the product.** IRC search/download is off by default, user-configured, rate-limited and legally the owner's responsibility. Redspine hosts no catalog of downloadable copyrighted works.
7. **Blood first; gaps get built or ported.** Application logic, HTTP handling, storage, sync, reader, UI and acquisition are Blood. Missing pieces follow build in Blood → port from Rust/other → audited FFI only when necessary ([ADR-014](../decisions.md), [gap register](../gap-register.md)). Blood's pre-alpha crypto/TLS and ownership-checker gaps are handled with an explicit security boundary: reverse-proxy TLS, audited native KDF/egress TLS via FFI, no Blood TLS in production ([ADR-015](../decisions.md)). Contracts, schemas and golden fixtures keep every component comparable.

---

## 4. Scope

### 4.1 v1 — must ship

**Server**

| Area | v1 behaviour |
|---|---|
| Catalog | Works, editions, contributions (authors/translators/illustrators with roles), series, copies (physical/digital), assets, identifiers, collections, genres, tags. |
| Metadata | Lookup by ISBN and title/author via pluggable providers; field-level merge with provenance; user locks; batch enrichment queue; cover selection and cache. |
| Ingest | Android upload, share intent, watched inbox folder, web upload; type sniffing, hash dedupe, EPUB/PDF metadata extraction, DRM detection, quarantine. |
| Classification | Controlled genre hierarchy (seeded, editable), free-form tags, curated collections; filters and saved smart views later. |
| Reading | Explicit reading state and finished, append-only read evidence and unread/reset masks, materialized read set, per-device positions, sessions, annotations (highlights, notes, bookmarks) with conflict copies, derived coverage/frontier/furthest/suggestion, stats. |
| Sync | Personal op log: batched idempotent push, per-user sequence cursors, snapshots and compaction, HLC merge, log epoch; shared catalog change log; per-field LWW for annotations and state. |
| Acquisition | Optional OpenBooks-style IRC search and DCC download via durable `acquire.irc` jobs in detached Landlock-confined worker subprocesses with per-job quarantine, safe extraction, retention cleanup and hand-off to ingest. Host/channel/bot/nick are editable prefilled Options values; the module is off by default. Search UI exposed through API and Android. |
| Administration | One-owner setup, device pairing, token management, provider keys, jobs, native Blood `redspine-backup` CLI (backup/verify/restore/gc; legacy `scripts/backup.py` compatible) plus backup status. The shared **Blood Web client** (`redspine_client` via `pkg/ui`/`ui.web`, with minimal server-rendered fallback) is served same-origin at `/view` (legacy `/admin` fallback); no Node toolchain, no Rune baseline. |
| API | Versioned JSON over HTTPS, file download with range/ETag, cover endpoints. OpenAPI document generated from the contract. |

**Android reader**

| Area | v1 behaviour |
|---|---|
| Library + Work Detail | Shared online client: search, libraries/shelves/authors/series/tag/tracked/rating/physical/files filters, sort (default most-recently-read), covers, infinite-scroll batches, grid/list(/table on Web), foldable split inspector, and Book Detail with About/Reading/Copies/Metadata tabs; Activity includes Duplicate Center, Genres & tags, and Reading stats. Management is online-only in the current slice; downloaded books/chapters read offline. |
| Reader | Native Blood reader. Reflowable EPUB 2/3 with a documented supported-style subset (paragraphs, headings, emphasis, lists, blockquotes, images, links, TOC/search), Scroll/Pages modes, five themes (Dark/Sepia/Paper/OLED/Warm), Serif/Sans/Mono, typography/margin/spacing controls, bookmarks, highlights/notes; foldable 2-column spread at `>=640` non-continuous with hinge gutter. PDF: PDFium-rasterized pages with fit/zoom, pan, outline/TOC, text search, dimmer and page-exact progress; PDF rotation/pinch zoom, PDF highlights/notes and TTS remain open, as do fixed-layout EPUB and CBR comics. CBZ and online manga/webtoon/light-novel chapters use the shared chapter readers (paged RTL/LTR/spread, seamless next-chapter scroll, offline chapter downloads, embedded-illustration zoom lightbox). |
| Tracking | Fixed 2 s dwell in the current Android reader → canonical text/page evidence; navigation positions; read sets; durable outbox; sync; overview/activity readouts and the shared Reading stats screen (totals, streak, monthly bars, recent days). Configurable 500 ms/1 s/2 s dwell remains future work. |
| Quick add | Planned/deferred continuous ISBN barcode scanning + offline queue; current add uses manual fields/metadata lookup by title/author/ISBN and physical-copy add/edit/lending. |
| Import | Android SAF document picker + chunked upload/progress/Cancel, Android share-target intake (ACTION_SEND), watched inbox drop folder, Web file upload, staged import review/edit/approve/reject and auto-approve toggle; outbound MediaStore save/share. Background upload resumption is deferred. |
| Acquire | Explore recent requests + Request a book sheet + Imports request panel/review + Options enablement; two-step search → choose result → download/import, disabled when unconfigured. |
| Offline | Downloaded books and offline chapter pages (`file://` local pages), reading progress, annotations and the outbox work offline; catalog browsing, metadata/covers and management require a connection (no full local catalog mirror). Sync resumes on reconnect/open. |

### 4.2 Later (explicitly not v1)

Fixed-layout EPUB, CBR comics and other image-page formats beyond CBZ; PDF highlights/notes/TTS (PDF text search is implemented); EPUB TTS and dictionaries; audiobooks and audio sync; KOReader/Kobo device sync bridges; iOS/desktop clients; OCR of page images or spine text; automatic ebook conversion (MOBI/AZW3 → EPUB); dictionary packs; social features, recommendations, public reviews; multi-tenant sharing; lending reminders/notifications; smart collections with a rule builder; reading challenges; LCP/DRM support of any kind; DRM removal of any kind; global full-text index across the library.

### 4.3 Non-goals (never or not our job)

- Being a storefront or hosting copyrighted downloads.
- Chasing Kindle/Kobo lock-in features.
- A general-purpose document manager or Calibre replacement for conversion/editing.
- Real-time collaborative editing of notes.
- A cloud service.

---

## 5. Signature flows

### F1 — Add a physical book in under 15 seconds [target]

1. *(Planned scanner flow — not yet implemented)* Library → **+** → Scan. Camera opens directly on the ISBN barcode. Current add flow opens the Library Add panel with metadata lookup (title/author/ISBN) and manual fields.
2. Scan EAN-13. Book stays in the scanner: a bottom sheet shows the top match (cover, title, author, year, ISBN) and "Save". Scanning the next barcode replaces the sheet after saving, so a stack of books is a rhythm: scan → Save → scan → Save.
3. Save creates physical copy #1. If the work/edition already exists, the sheet says **"Already owned — add another copy?"** instead of creating a duplicate.
4. Offline, scans queue locally (`Pending 3`). On reconnect the server resolves each ISBN: unambiguous new books are saved automatically; anything already owned or ambiguous waits in a one-tap review queue — the server never silently creates a duplicate copy.
5. Optional fields — condition, location, acquired date, price, lent to — are one tap away, never mandatory. Manual ISBN entry is always available; OCR fallback is later.

### F2 — Add an ebook without typing metadata

1. Upload a file through the Web client, Android SAF file picker or Android share-target, or drop it into the watched `REDSPINE_INBOX_DIR` inbox.
2. Server sniffs the real type, computes SHA-256, rejects duplicates with a link to the existing asset, rejects DRM and unsupported types with a plain reason.
3. Embedded OPF/XMP metadata seeds the edition; the enrichment job queries providers and proposes improvements. The book is readable immediately; metadata can settle in the background.
4. Android downloads the asset on demand (or when "keep offline" is on) and it appears in Continue Reading / library.

### F3 — Search and acquire via IRC

1. Request a book (from Explore, Library, Book Detail or More; or the Imports requests panel): query → the server's durable `acquire.irc` job (run in a detached Landlock-confined worker subprocess) sends the search to the configured IRC search bot; results list title, author, format, size and filename for selection.
2. User requests one result. Server queues a single download at a time, respects configured spacing between IRC commands, downloads via DCC into a per-job quarantine directory, verifies/extracts safely, sniffs the type; stale requests/quarantine are pruned after `REDSPINE_ACQUISITION_RETENTION_S` (default 7 days).
3. The result becomes a **staged import**: embedded metadata is shown with an editable match. User approves; normal ingest runs. Auto-approve can be enabled per format, but is off by default.
4. Android can also upload an ebook file the user obtained elsewhere; acquisition is not required to use the library.

### F4 — Read offline with truthful progress

1. Download an EPUB. Open it offline. Read the first pages, then jump to the 90% mark and read to the end.
2. The reader records every settled navigation as a **position** for this device. Separately, it samples the **visible canonical range** — code points in the EPUB text model, or pages in a PDF — and qualifies units only after continuous visibility in the foreground (current Android reader uses a fixed **2 s** dwell; a configurable 500 ms/1 s/2 s setting is a future target). The slide/TOC/search jump adds **zero evidence**; only the destination page and what follows can qualify after it has dwelled.
3. Local read set: early pages ∪ destination→end; the skipped range stays unread. The resume position is the end; covered fraction is roughly 10–12%, not 100%; a "mark as finished?" suggestion may appear but "finished" is unchanged.
4. On reconnect, the outbox pushes position and evidence operations. The server appends them to the user's ops log, unions evidence into the read set, records the session, and returns `server_seq`/`server_hlc`. Another device pulls the ops and derives the same read set; its own older position is kept, and a differing resume point produces "continue here / jump to latest" instead of a silent jump.
5. "Finished" is an explicit action, never inferred from position or coverage.

### F5 — Enrich and organize

1. Lookup can draw on Open Library, Google Books, optional Hardcover, plus optional Amazon/Goodreads scraper toggles; the merge chooses title/author from the highest-trust complete source per field, shows the chosen cover, and records who supplied what.
2. User changes the title or picks another cover → those fields become **locked** for this work/edition. Later jobs keep them.
3. Add genre (hierarchy), tags, collection; reading status is separate from all three.
4. Provider subjects appear as *suggestions* ("Hard Science Fiction → Science Fiction / Science Fiction") requiring acceptance, never silently applied as curated genres.

### F6 — Jump-to-end invariant (normative)

Normative details, merge rules and worked examples are in [doc 04](04-reading-sync.md). In brief, for every readable asset:

- **Coordinate space.** `fixed_pages` (PDF in v1; fixed-layout EPUB later; CBZ uses chapter progress): page `p` is `[p−1, p)` in `[0, N)`. `epub_text` (reflowable EPUB): units are Unicode code points of the server's deterministic `epub_text_v1` text model; rendered "pages" are never coordinates.
- **Positions vs evidence.** TOC, slider, search, link, bookmark, initial open, restore, reflow and page turns produce a **position** for that device. They add **zero evidence**. Evidence is emitted only for canonical units that were visible in the foreground for at least the dwell threshold (current Android implementation: fixed **2 s**; configurable 500 ms/1 s/2 s setting is a future target) or when leaving content that was.
- **Read set.** A point is covered iff evidence covering it has a key newer than every explicit unread/reset mask covering it. `readFraction = covered units / N`. `finished` is explicit and is never inferred from position, readFraction, or the derived suggestion.
- **Jump-to-end.** Reading pages 1–10 of a 320-page PDF, jumping to page 289, dwelling there and reading through 320 yields `[0,10) ∪ [288,320)` = 42/320 = 13.1% covered; pages 11–287 are never added by the jump. Immediately after the jump, before dwell, coverage is still `[0,10)`.

---

## 6. Requirements

### 6.1 Functional (v1)

| ID | Requirement |
|---|---|
| SVR-01 | CRUD for works, editions, contributions, series, copies, assets, identifiers, genres, tags, collections, with optimistic concurrency and merge/undo for duplicates. |
| SVR-02 | Physical and digital copies are distinct kinds; one work may have many editions and many copies; adding an already-owned ISBN offers "add copy" first. |
| SVR-03 | Metadata lookup by ISBN and by title/author; providers are pluggable; per-field provenance; user-locked fields survive enrichment. |
| SVR-04 | Metadata lookup failure never blocks adding a book; a manual or scan-only record can be enriched later. |
| SVR-05 | Ebook ingest from upload, Android share, and watched inbox; SHA-256 dedupe; embedded metadata extraction; DRM rejection; quarantine of unsafe files. |
| SVR-06 | Genres form an editable hierarchy; works may carry one primary + secondary genres; tags are free-form; collections are curated sets. |
| SVR-07 | Per-user reading facts: explicit state/finished, per-device positions, append-only evidence and masks, derived read set/frontier/furthest/suggestion, sessions; annotations with per-field merge, tombstones and conflict copies. |
| SVR-08 | Sync: per-user ops log with monotonic seq, idempotent batched push, cursor pull, snapshot + compaction, tombstones, log epoch for restore safety; shared catalog change log. Conflict rules and 410/epoch resync are defined in doc 04. |
| SVR-09 | Asset, cover and thumbnail endpoints support ETag and range requests for resumable download. |
| SVR-10 | Acquisition module: OpenBooks-style IRC search, queued DCC download and safe extraction in a detached Landlock-confined worker subprocess with per-job quarantine and retention cleanup, staged import; user-configured and disabled until configured. Editable default upstream settings are prefilled; no other upstream is bundled. |
| SVR-11 | Durable job queue for enrichment, ingest processing, covers and acquisition with retries, backoff, cancellation and observable state. |
| SVR-12 | Auth: owner setup, one-time pairing codes, hashed device tokens, revoke device; shared Web client uses an HttpOnly session cookie + CSRF token and Android shared shell uses bearer device auth; all non-health endpoints require auth. |
| SVR-13 | Shared Web client covers catalog, imports/upload review, metadata edit/lock/claims, covers, libraries/shelves, acquisition configuration/queue, device management, jobs/activity, Duplicate Center/merge, genre-tree/tag admin, Reading stats, export and backup/status diagnostics (backup downloads remain CLI-only). |
| SVR-14 | Backup produces a consistent SQLite snapshot + blob manifest via the native Blood `redspine-backup` CLI (backup/verify/restore/gc; legacy `scripts/backup.py` remains format-compatible); restore is documented and tested. Native snapshot export is currently bounded to a 128 MiB database image. |
| SVR-15 | Import from a Calibre library or CSV/JSON as a migration path (read-only on the source; no Calibre DB writes). |

| ID | Android requirement |
|---|---|
| AND-01 | Pair with server via URL + one-time code (QR or manual); store token in Keystore; support self-signed CA if the user installed it. |
| AND-02 | Shared client uses the server API for library browse/search/filter/sort and Book Detail (online-only management); downloaded assets, the native reader, reading progress/annotations and outbox work offline. A full on-device bsqlite catalog mirror is not implemented. |
| AND-03 | Open reflowable EPUB 2/3 (supported style subset), PDF and CBZ image archives (page images, `ComicInfo.xml` metadata); fixed-layout EPUB/CBR/MOBI/AZW3 are post-v1 and fail with a clear "not supported yet" state. PDF is page-faithful page rendering with fit/zoom/pan, TOC, text search, bookmarks and page-exact progress; PDF rotation/pinch zoom/highlights/notes/TTS remain open. Online manga/webtoon/light-novel chapters read in the shared client with paged RTL/LTR/spread modes and offline chapter downloads. |
| AND-04 | Reader (Blood UI): TOC, scrubber with read-coverage overlay, typography/theme/margins/brightness, paginated and scroll modes, bookmarks, highlights and notes (EPUB; PDF later), EPUB in-book search, notes list, embedded-illustration tap-to-zoom lightbox, and seamless next-chapter scroll for chapter readers. |
| AND-05 | Progress capture takes visible canonical ranges directly from the Blood-native reader layout (EPUB text offsets from `redspine_android_core` in `packages/android/core`, using the shared pure `packages/epub` parser/flow/layout also used by server ingest; PDF pages from the page viewport), qualifies units after dwell (currently fixed 2 s), emits zero evidence for jumps/reflow, keeps positions per device, and flushes to a durable outbox; no loss across process death beyond the last flush window. |
| AND-06 | Quick add (planned/not yet implemented): continuous barcode scan via minimal Android platform bridge, lookup, add copy/new, offline queue, manual ISBN. Current Android/shared add uses manual metadata lookup and physical-copy add/edit. |
| AND-07 | Import: Android share-target (ACTION_SEND) and SAF picker, chunked/resumable upload, visible progress, retry/cancel; background upload resumption after process death is deferred. |
| AND-08 | Acquisition surfaces (no separate Acquire tab/screen): Explore recent requests, Request a book sheet, Imports request panel and staged-import review, Options enablement/config; Explore/Library/Book Detail request CTAs. |
| AND-09 | Stats: books finished, active time, pages for fixed-page assets, units/time for reflowable EPUB, sessions, per-book read map; all derived from synced evidence/sessions, never summing rendered pages across layouts. |
| AND-10 | Accessibility: TalkBack labels, dynamic type where layout allows, contrast, reduced motion; no essential action behind a gesture only. Shared Android accessibility tree bridge and labels are implemented; manual TalkBack/focus-order sign-off remains open. |

### 6.2 Non-functional budgets

All are **[target]** until a benchmark exists; measured numbers replace them in this table (with tool, date, dataset).

| Area | Budget | How it will be checked |
|---|---|---|
| Server idle footprint | RSS ≤ 64 MB, CPU ~0% idle | Long-running process sample on dataset D1. |
| Server under load | Search/list p95 ≤ 50 ms at 5k works/10k copies; sync pull p95 ≤ 100 ms for 100 changes on LAN | Replay benchmark against D1, recorded in `docs/measurements/`. |
| Cold start | Ready ≤ 500 ms | Start to `/healthz` ready on D1. |
| Ingest | 10 MB EPUB stored + hashed + parsed ≤ 1 s, excluding network metadata | Timer around pipeline stages. |
| Metadata lookup | p95 ≤ 2.5 s with 3 providers, cached lookup ≤ 50 ms | Harness with recorded/replayed provider responses + live smoke test. |
| Android cold start | Library first frame ≤ 800 ms on a mid-range device, cached data | Blood/Android timing instrumentation on reference device. |
| Reader open | Previously opened local EPUB/PDF ready ≤ 1.5 s on a mid-range device | Blood/Android timing on reference device. |
| Web client first interactive | ≤ 2.5 s on a desktop over LAN with warm cache; cold Wasm load and bundle sizes reported | Browser performance trace on reference desktop; recorded in [measurements](../measurements/README.md) (e.g. [M2-product](../measurements/M2-product.md)). |
| Page interaction | No disk/network/database work on the Blood UI frame thread; jank < 1% over 5 min read on reference device | Blood UI frame timing + Android profiling on reference device. |
| Resilience | Kill app mid-read: ≤ 2 s of progress events lost; all previously flushed events survive | Fault-injection test. |
| Scale | D1 = 5,000 works, 10,000 copies, 10,000 assets, 2,000,000 read-set intervals, 100k personal ops, 10 devices; D2 = 5× D1 for headroom | Generated fixtures, not assumptions. |

**Dataset scale assumption:** personal libraries are small. The design optimizes for a 1k–5k work library; 50k works is a nice-to-have, not a design driver for v1.

---

## 7. v1 acceptance scenarios

v1 is done when these pass on a real Android device against a real server:

1. Scan 10 physical books offline, including one already in the library, then reconnect. The 9 new ISBNs appear as physical copies with correct records; the already-owned scan lands in review as "already owned — add another copy?" and creates nothing until confirmed.
2. Add a 2 MB EPUB by share intent; it is deduplicated, metadata is enriched in the background, and it opens offline on the phone.
3. Search OpenBooks IRC for a title, download one result through the server queue, review the staged import, approve, and see it as a readable digital copy (subject to the live IRC test environment).
4. Read pages 1–10, jump to 90%, dwell and read to the end, kill the app, reopen, sync: server and second device agree that only pages 1–10 and the destination→end are covered; `finished` is not auto-set. Immediately after the jump (before dwell) coverage is still pages 1–10.
5. Two devices read different parts of the same EPUB offline; after sync, both show the union of evidence, each device's position is preserved, resume is the HLC-newer one (with a prompt on divergence), and no covered range is lost.
6. Change font size, rotation and theme; previously covered text stays covered, reflow itself adds no evidence, and coverage does not shrink or jump to unrelated content. The same passage read under two different layouts yields identical covered code points.
7. Add tags, a genre, and a collection on device A; device B sees them after sync; a manual metadata lock on the server survives a forced re-enrichment.
8. Revoke device B; its next sync gets 401 and stops; device A is unaffected.
9. Backup → wipe → restore reproduces catalog, files, coverage, annotations and job history (or documented job re-queue).
10. The shared Web client (`redspine_client` in wasm) loads in a supported desktop browser over HTTPS, logs in through the HttpOnly session + CSRF flow, completes import review and metadata edit, and survives reload/login expiry without exposing device tokens.
11. Every non-functional budget in §6.2 has either a passing measurement or an explicit "not yet met" note in `docs/measurements/`.

---

## 8. Open product questions

These do not block design; defaults are given so implementation can proceed, and each is cheap to change if answered differently.

| # | Question | Default until answered |
|---|---|---|
| Q1 | Final product/repo name and app ID | `Redspine`, `dev.luis.redspine` (placeholder; rename before release) |
| Q2 | Single owner or household accounts in v1? | Data model supports many users; UI ships single-owner setup, additional users via admin later. |
| Q3 | Web client stack | Shared `redspine_client` UI via `pkg/ui`/`ui.web` wasm host served same-origin by the Blood server (also used as Android main shell); minimal Blood server-rendered fallback HTML/JS; no Rune/Node baseline, no web reader. |
| Q4 | Reference implementation language | **Blood-first, owner-directed 2026-12-22**: Blood server, shared client, Android app and native reader; gaps built/ported, audited FFI only where necessary; Rust/Rune donor/fallback only. |
| Q5 | IRC downloads: always manual review? | Manual staged import by default; per-format auto-approve opt-in. |
| Q6 | Formats in v1 | Reflowable EPUB 2/3 (documented style subset), PDF and CBZ image archives. Fixed-layout EPUB, CBR, MOBI/AZW3 show a clear "not supported yet/in v1" state and are post-v1. |
| Q7 | Reading stats detail and retention | Sessions kept indefinitely (small); analytics computed locally/server-side; no telemetry leaves server. |
| Q8 | Existing Calibre library to import? | Migration importer is v1 requirement SVR-15; exact Calibre version tested is recorded before implementation. |