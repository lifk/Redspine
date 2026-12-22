# 05 — Android app (Sanguine Reader)

**Status:** working draft · 2026-12-22  
**Depends on:** [01-product](01-product.md), [04-reading-sync](04-reading-sync.md), [07-api-contract](07-api-contract.md).  
**Research input:** [02-android-readers](../research/02-android-readers.md), [04-sync-and-progress](../research/04-sync-and-progress.md).

---

## 1. Role and shape

Sanguine Reader is the primary client: a native Android app that is a full offline library, a fast cataloging tool (ISBN scanner, ebook importer) and a comfortable reader for EPUB and PDF. It talks only to the Sanguine server's `/api/v1`; it never talks to IRC, metadata providers, or any cloud service directly.

| Choice | Decision | Why |
|---|---|---|
| Language / UI | Kotlin, Jetpack Compose, Material 3, single activity | Modern native stack; no web wrapper for the app shell. |
| Min SDK | 26 (Android 8.0) | Readium 3.4 requires 24; 26 buys modern notification/time APIs without old-device workarounds. Not a hard external constraint. |
| Reader engine | **Readium Kotlin Toolkit 3.4.x**, pinned exact (likely 3.4.0 at M2), BSD-3-Clause | Maintained, permissively licensed, EPUB 2/3 + FXL + PDF + images under one Locator model. See §6 and research doc 02. |
| EPUB host | `EpubNavigatorFragment` hosted in a Fragment container, not the alpha Compose web navigator | Lowest-risk lifecycle and feature coverage; wrap in Compose around it. |
| PDF host | `PdfNavigatorFragment` + PDFium adapter | Page-faithful renderer. v1 scope excludes PDF search/highlights/TTS because the adapter does not implement them. |
| Local data | Room (SQLite) + DataStore + app-private files | Offline-first mirror, durable outbox, simple migrations, testable DAOs. |
| Network | OkHttp + kotlinx.serialization; Coil for images | Mature HTTP range/resume/TLS and image loading; no Retrofit codegen needed. |
| Background work | WorkManager + app-scoped coroutines | Durable retries for sync/upload without a persistent socket or FCM. |
| Barcode | CameraX + ZXing core (EAN-13 / ISBN) | Works without Google Play Services; if accuracy/latency fails the spike, fall back to ML Kit's bundled on-device scanner. |
| DI / build | Hilt (KSP) or explicit constructor injection; Gradle version catalog, pinned versions | Keep DI simple; no annotation processing beyond Room/Hilt if it can be avoided. |
| Blood | Not used on Android | Blood has no public Android target (research 05). The reader choice is independent of the server's language. |

**Package / app name:** `dev.luis.sanguine` (placeholder until Q1 is answered). **Build baseline:** Readium 3.4.0's integration notes checked on 2026-12-22 use compileSdk 37, Kotlin 2.4.20 and Gradle 9.7.0; M2 pins the exact set in `gradle/libs.versions.toml` and records it in `docs/versions.md`.

---

## 2. Module map

Logical modules; small features may share a Gradle module, but dependencies point downward only.

| Module | Responsibility | Depends on |
|---|---|---|
| `core:model` | Pure Kotlin domain types, API DTOs, read-coordinate math (interval union, canonical range logic), HLC, ISBN normalization, error types | nothing (JVM tests) |
| `core:database` | Room entities/DAOs, migrations, FTS table for cached catalog, outbox and pending-scan tables | `core:model` |
| `core:network` | OkHttp client, auth/token interceptor, JSON codecs, API endpoints, resumable upload/download, TLS config, pairing QR parsing | `core:model` |
| `core:data` | Repositories combining Room + network; snapshot/pull applier; sync coordinator; file store; image cache policy | database, network, model |
| `core:designsystem` | Theme, typography, reusable components (book card, progress strip, empty/error states) | nothing (UI only) |
| `feature:library` | Home shelves/continue reading, search, filters, sort, grid/list, book detail, collections, metadata edit, import review list | `core:data`, `core:designsystem` |
| `feature:reader` | Reader screen, Readium engine adapter, reader chrome, settings, annotation UI, tracking event capture | `core:model`, `core:data`, `core:designsystem`, Readium |
| `feature:add` | Scanner, manual ISBN, pending scans, import/upload UI, share-intent hand-off | `core:data`, CameraX/ZXing |
| `feature:acquire` | IRC search results, download queue, staged import approval (server module gated) | `core:data` |
| `feature:stats` | Reading stats, calendar heatmap, per-book read map | `core:data` |
| `feature:settings` | Pairing/login, server info, sync status, downloads/storage, reader defaults, about | `core:data` |
| `app` | Single activity, navigation graph, DI wiring, intent handling, WorkManager setup, notification channels | all features |

**Rule:** `feature:reader` is the only module that imports Readium classes. Everything else uses `core:model` types and the `ReaderEngine` boundary so the engine can be spiked or swapped without touching library/sync code.

---

## 3. Local storage and offline model

### 3.1 Room as a server projection

Room mirrors the subset of server state the app needs, keyed by server UUIDv7:

- Shared catalog: `works`, `editions`, `copies`, `assets`, `contributors` + work/edition credits, `series`, `identifiers`, `genres` + `work_genres`, `tags` + `work_tags`, `collections` + `collection_items`, `image` refs. Denormalized `work_card` and `work_detail` projections keep list/detail queries cheap; full detail JSON can be cached for fields rarely filtered.
- Personal state: `reading_state`, `reading_position` (per device; includes this device plus positions learned from the snapshot/pull), `asset_progress` (derived counters), `read_interval` (materialized read set from applied server state), `annotations` (+ conflict copies), `collections`, `collection_items`, `reading_sessions`. Pending local ops are overlaid on these for display.
- Sync: `pending_ops` (durable outbox; columns in §4), `sync_meta` (`device_id`, `ops_cursor`, `catalog_cursor`, `min_retained_seq`, `genres_revision`, `log_epoch`, `last_push_at`, `last_pull_at`, `needs_snapshot`), `pending_scans` (`scan_id`, ISBN, captured_at, state, result JSON), `local_uploads` (upload session state, offset, sha256).
- User preferences are DataStore; reader preferences are DataStore keyed by global/per-book; tokens are NOT in either (Keystore-encrypted storage or Keystore-backed EncryptedSharedPreferences-style file).

**Apply rules:** a snapshot, an ops page and a catalog page each apply in one Room transaction; cursors advance in that same transaction. Snapshot install replaces server mirror state and then reapplies still-pending outbox ops to the local view (the outbox is never cleared by a snapshot). Pulled personal ops apply merge semantics locally: evidence unions, masks compare HLC keys, reading-state and annotation fields are per-field LWW, sessions dedupe by UUID, collections are per-item LWW registers. Catalog upserts replace by `revision`; deletes remove rows. After a completed sync, local derived read state must equal the server's recomputation — if not, that is a bug, with a diagnostic export in Settings (no secrets).

**Local catalog search:** `works_fts` (Room FTS4, `unicode61` tokenizer) over title, authors, series, tags, genres, identifiers for instant offline search; fallback `LIKE` for ISBN/identifier and for short queries. If Room's FTS tokenizer differs from the server's, results can differ slightly offline; the UI marks offline results as local, and online search can refresh from the server. At 5k works, local search is simple; correctness of filters matters more than ranking parity.

**Migrations:** explicit Room migrations for every version, tested with Room's migration test helper; destructive fallback is disabled. Since the cache is rebuildable, a schema mismatch may trigger a local snapshot rebuild with user consent, never silent data loss (pending ops/pending scans must be preserved or exported first).

### 3.2 Files

- Downloaded assets live in app-private storage: `files/library/<asset_id>/<safe_filename>`. The file is written to `<asset_id>.part`, hashed while downloading, checked against the asset's SHA-256 and size, then atomically renamed. On mismatch the part file is deleted and the download retried once from zero; a second failure is surfaced.
- Downloads are resumable with HTTP Range keyed by asset ID + ETag (SHA-256). `GET /assets/{id}/file` returns the ETag before the first chunk via `HEAD`; if the ETag changes (asset replaced), restart from zero.
- Cover images use Coil with an auth-aware OkHttp fetcher and a bounded disk cache (e.g. 150 MiB [target]); library metadata remains readable with no covers.
- Removing a download deletes only the local file; progress, annotations and the catalog record remain. Storage usage per book and total is shown in Settings. There is no automatic eviction of books the user downloaded in v1; the "low storage" warning offers a list sorted by size/last read.
- Imported/shared files are copied into app cache first (URI grants are temporary), hashed, then uploaded; cache copies are deleted after the server accepts completion.

### 3.3 Snapshot and delta

1. **Pair/login** → `GET /api/v1/sync/snapshot` (compressed; paginated sections only if later measurements require them) → install the catalog baseline + personal baseline (read sets, masks, positions, annotations + conflict copies, collections, sessions) in one Room transaction; store `ops_cursor = snapshot_seq`, `catalog_cursor = catalog_seq`, `min_retained_seq` and `log_epoch`; then start normal pulls.
2. **Reconcile:** push the outbox in batches (≤ 500 ops / 1 MiB) → pull `GET /sync/ops?after=<ops_cursor>` in pages until caught up → pull `GET /sync/catalog?after=<catalog_cursor>` in pages until caught up. Each page (ops or catalog) applies in one Room transaction and advances only its cursor. When `genres_revision` changes, fetch `GET /genres` and replace the local tree.
3. **Recovery:** on `410 cursor_expired` from pull or `409 epoch_mismatch` from push, install a fresh snapshot (keeping the outbox and pending scans), reapply the outbox optimistically to the local view, then push again and continue pulling. If push fails for network reasons, continue reading; the outbox is retried later.
4. **Optimistic writes:** every local reading action (position, evidence flush, annotation edit, status change, collection edit) updates the Room-visible state and appends to `pending_ops` in the same Room transaction. The UI never waits for the network to turn a page. Pulled ops and echoed outbox ops are idempotent by construction (evidence union, per-field LWW by HLC, session IDs, collection registers), so applying the server's copy of our own op cannot double-count.

---

## 4. Sync engine

- **Triggers:** app foreground/resume, connectivity regained (`NetworkCallback`), after local personal-state mutations with a short debounce (e.g. 2 s [target] while active), WorkManager periodic backup every 15+ minutes, and manual "Sync now". No push notifications or long-lived sockets in v1; data freshness is "within seconds while the app is open, within minutes in the background". This is acceptable for a personal reader and avoids FCM/Play Services.
- **Order:** push outbox → pull personal ops until caught up → pull catalog until caught up. Reading data is pushed even if pull fails; the next pull reconciles. Snapshot only when there is no cursor, or on `410 cursor_expired` / `409 epoch_mismatch`.
- **Outbox:** `pending_ops(op_id PK, type, asset_id?, collection_id?, annotation_id?, session_id?, hlc, base_seq, payload_json, created_at, attempts, state, last_error)`. Op types are exactly doc 04 §6.2: `position.update`, `read.evidence`, `read.mask`, `annotation.create`, `annotation.patch`, `annotation.delete`, `reading_state.patch`, `collection.upsert`, `collection.delete`, `collection.item.set`, `session.record`.
- **Coalescing:** only qualified evidence ranges are coalesced, in the tracking controller's memory before enqueueing: adjacent/overlapping `read.evidence` ranges with the same asset, source and session merge (cap e.g. 200 ranges per op); gaps are never bridged. A silent 40-page session becomes one evidence op per flush window, not 40. Annotation ops and masks are never coalesced. `op_id` is assigned when the op is enqueued; payloads are immutable after that.
- **Flush points:** a qualified page is flushed on leaving it, on pause/background, and at least every 2 s while qualified evidence is pending; positions are sent as soon as navigation settles (debounced). Page turns that never reach dwell produce a `position.update` only, no evidence. Annotation and reading-state edits enqueue immediately after their Room transaction commits.
- **Retry policy:** network/5xx/429 → retry with WorkManager backoff + `Retry-After`; 401 → stop, mark device needs re-pair, keep outbox; batch-level `409 epoch_mismatch` → snapshot + re-push; batch-level `413 batch_too_large` → split and resend; retryable per-op `clock_out_of_range` → reset the HLC physical component from `server_time`, regenerate HLCs for unsent ops and retry. Permanent per-op rejection → mark `rejected`/dead-letter, keep a diagnostic, and surface a non-blocking "Some reading data could not be synced" notice; never silently drop. `accepted` and `duplicates` both clear the outbox row.
- **Clock handling:** the HLC is advanced on every push and on every `server_hlc` received. The app never uses device wall time for ordering, only as input to the HLC physical component. Severe skew is corrected by the server's `clock_out_of_range` response, and the server records skew for diagnostics.
- **Reader sessions:** the controller creates a session UUID when the reader becomes active, accumulates `active_ms` only while reader content is visible and foreground, and emits `session.record` at session end or every 10 minutes as a new chunk UUID. Sessions are accepted late; the server flags impossible durations instead of dropping them (doc 04 §5.5).
- **Diagnostics:** Settings → Sync shows `log_epoch`, ops/catalog cursors, `min_retained_seq`, pending count, last push/pull, dead-letter count, HLC skew estimate, and "Export sync log" (redacted). Useful during M2 convergence testing.
## 5. Screens and interaction

### 5.1 Information architecture

A single activity with a Compose `NavHost`; bottom navigation (navigation rail on tablets/expanded width) with **Library**, **Acquire**, **Stats**, **Settings**. The **+** action is a prominent FAB on Library opening an Add sheet: *Scan ISBN*, *Import file*, *Add manually*, *Search & acquire*. The Reader is a full-screen destination outside the bottom bar.

- **Library (home):** top app bar with server/sync status dot and search field; segmented filter chips; sort menu; grid/list toggle; content:
  - "Continue reading" horizontal row: cover, title, covered-fraction strip, resume-point label (with device/format if the newest point came from another device); tap opens the Reader at the resume locator (downloading first if needed).
  - "Recently added" / all books: list or grid; each card shows cover, title, authors, subtle badges (physical/ebook, format), and a two-tone progress strip (read vs unread; gaps visible). Long-press opens quick actions (add copy, add to collection, mark finished, download).
  - Filter sheet: genre tree multi-select with descendant semantics, tags (AND/OR within tags, default OR), collection, format, ownership (physical/digital/both), reading status, download state; all combinable with search and sort (title, author, recent, added, published, series).
  - Empty state offers Scan ISBN / Import file; offline banner shows "Offline — showing downloaded library."
- **Search:** local-first (instant), server refresh debounced when online; results include works, and typing an ISBN surfaces the matching edition directly. Search text spans title, authors, series, tags, identifiers.
- **Book detail:** collapsing cover header; title/subtitle/authors; status control (Unread/Reading/Paused/Finished/DNF) + rating; progress panel: covered percent, resume point, furthest read, read-map strip (a gap between read ranges stays visibly unread), "Mark as finished" (confirmation when coverage is low; never automatic); primary action Continue/Read (download progress inline); overflow: Edit metadata, Add copy/format, Add to collection, Download/Remove download, Delete (owner). Tabs/sections below: About (description, publisher/date/language/pages/ISBN/series), Copies (physical copies with location/condition/loan status and actions; digital copies with assets/formats/sizes), Genres & tags, Highlights & notes (grouped by chapter, jump to locator), Metadata sources (claims/conflicts, accept provider suggestion, lock/unlock field).
- **Reader:** §6.
- **Add hub / scanner:** §7.
- **Imports:** list of uploads and server staged imports with state (Uploading, Analyzing, Needs review, Duplicate, Approved, Rejected, Failed), inline review screen (proposed metadata, match candidates, choose existing/new, approve/reject). Share intent lands here when review is needed, otherwise shows a snackbar "Added: title".
- **Acquire:** search field + result list (title, author, format, size, filename); request button; queue section with states including "waiting for remote"; completed downloads link to Imports; banner if module is disabled on the server (with explanation, not an error). No IRC settings in the app in v1; configuration lives in web admin (maybe a read-only view).
- **Stats:** summary cards (books finished, time read this week/month, reading days streak, current streak); calendar heatmap; per-book time and coverage; session list. Units are labelled honestly: fixed-page assets contribute pages; reflowable EPUB contributes canonical units/positions and time, never an invented page count added to PDF pages.
- **Settings:** server URL + account/device, pairing, sync now + diagnostics, download/storage usage, reader defaults, import preferences (auto-approve complete embedded metadata), theme, about/version, sign out/revoke this device.

### 5.2 Tablet and landscape

Two-pane library/detail at ≥ 840 dp width via `WindowSizeClass`; reader uses one or two columns per page according to Readium preferences; PDF fit-width in landscape. All screens work offline from cache.

### 5.3 Accessibility

- TalkBack: every icon/action has a label; reader chrome is reachable in a logical traversal order; page turns expose custom accessibility actions ("Next page", "Previous page"); book cards announce title, author, status and covered percent; progress strip has a textual description ("13 percent read; pages 1 to 10 and 289 to 320 of 320").
- Dynamic type: Compose surfaces scale; reflowable EPUB respects system font scale through Readium CSS or WebView textZoom; fixed-layout EPUB and PDF keep page fidelity and are zoomable/pannable. Test 200% font scale and large display size.
- Contrast: themes meet WCAG AA for UI and reading text; optional true-black OLED theme; never invert illustrations by default.
- Motor: all gestures have a button alternative; tap zones are configurable; optional volume-key page turns; touch targets ≥ 48 dp.
- Reduced motion: disable page-turn animations.
- Accessibility is a release gate with a written TalkBack script (open → TOC → next page → select → highlight → add note → scrubber → settings), not just a checklist.

---

## 6. Reader design

### 6.1 Engine integration

- **EPUB (reflow and fixed layout):** `EpubNavigatorFragment` inside a `FragmentContainerView` owned by the reader destination. Open from the downloaded local file with Readium's `AssetRetriever`/`PublicationOpener`; parse and open off the main thread with a progress state. Supply `initialLocator` from the local `reading_state` (resume) and `EpubPreferences` from DataStore (global defaults + per-book overrides).
- **PDF:** `PdfNavigatorFragment` with the PDFium adapter, local file, saved locator (`page=N`). Fit page/fit width, pinch zoom/pan, rotation, continuous-scroll option (`scroll=true`), page spacing. Paginated is the 3.4.0 default [verified]. No LCP/DRM PDFs (unsupported/DRM rejected at ingest).
- **Comics:** `ImageNavigatorFragment` for Divina/CBZ only if the M2 spike passes; CBR is not planned by Readium and stays unsupported in v1.
- **Lifecycle:** the reader destination creates a child fragment once per opened asset; configuration changes do not reopen the book; process death restores `assetId` and last known locator from `SavedStateHandle` and returns to the same page. Close releases Readium resources promptly.
- **No streaming reads in v1:** opening a book requires a completed local download. If not downloaded, the Read button downloads with progress, then opens; the user can cancel and continue browsing.

### 6.2 Chrome and settings

- **Top bar (auto-hide with content tap):** back, chapter/title, TOC, search (EPUB), overflow.
- **Bottom bar:** page/position label and a scrubber; the scrubber draws a coverage track underneath the thumb (covered ranges darker, gaps lighter, current position marker). Dragging previews a destination; releasing is a **jump** (not sequential). For PDF, label "Page 120 of 320"; for reflowable EPUB, "37% read · position 148 of 412" is a navigator-derived label, never a fixed "page 37 of 320" and never the coverage value.
- **Tap zones:** left/right/center with configurable actions (previous, next, toggle chrome); swipes in paginated mode; optional volume keys. Next/previous page actions notify the tracking controller as a **page turn**; TOC, search results, links, footnotes, scrubber, events from history, bookmarks and initial open/resume notify it as a **jump**. The controller uses this for the `position.update.reason`, to close the current page's exposure window, and to choose flush points; evidence itself comes only from visible-range exposure (doc 04 §3–§4).
- **Typography (EPUB reflow):** font family (system serif/sans/mono + optional bundled fonts), size, line height, margins, paragraph spacing, justification, hyphenation, publisher styles on/off; reading direction. Persist via serialized `EpubPreferences` JSON.
- **Themes:** Light, Sepia, Dark, Black (OLED), plus custom text/background colors; optional image dimming only when the user enables it; in-reader brightness overlay that can go below system brightness; keep-screen-on toggle (default on while reading).
- **Layout:** paginated (default for narrative) and continuous scroll for EPUB; two-column auto on wide screens; orientation follows system unless locked in reader settings.
- **Bookmarks:** one tap from overflow/selection; page or locator; listed with chapter and excerpt; tapping is a jump.
- **Highlights and notes (EPUB v1):** long-press selects text via Readium selection; selection menu adds Highlight (colour palette) / Note / Copy / Share (text) / dictionary-translate hand-off; highlights render as Readium decorations; tapping a highlight opens edit (colour, note, delete). Notes list per book and global; anchors are stored per doc 04.
- **Search (EPUB v1):** Readium `SearchService` (experimental API wrapped and tested), paged results with chapter + excerpt; tapping a result jumps and highlights briefly. Missing/broken search degrades to a clear message, not a crash.
- **PDF v1 controls:** fit/zoom, scroll vs paginated, page slider, TOC/outline if present, bookmarks, page-exact progress; **no** in-PDF text reflow, search, highlights, notes or TTS. Copying/exporting page images is out.
- **Fixed-layout EPUB:** page-faithful as authored; typography controls that cannot apply are hidden (not disabled silently); system font scaling does not blow up fixed layout (Readium forces 100% text zoom there); zoom/pan availability depends on the Readium FXL navigator and is verified in the spike.
- **TTS, dictionaries, translation:** not in v1. The selection menu leaves room for these as later additions; TTS is feasible for reflowable EPUB via Readium's `TtsNavigator` and is designed for in doc 04/roadmap only as a future feature.

### 6.3 Tracking controller (the part that makes progress truthful)

Readium provides only `currentLocator` and no read-state model [research 02]. The app therefore owns a **TrackingController** that implements doc 04's evidence rules:

1. **Know the coordinate space.** For every readable asset the server has already built `coord_space`, `coord_version`, `coord_total` and (for `epub_text`) the per-spine manifest with weights and cumulative offsets. The controller loads them from the local cache. There is no client-chosen coordinate system and no fallback to `totalProgression`.
2. **Receive six inputs:** `ReaderVisible` (app foreground, reader resumed, content unobscured), `CurrentLocator(locator, reason)` from Readium, `NavigationIntent` from our own controls (jump vs page turn), `VisibleRange` samples, `LayoutChanged`, and `Flush(reason)`.
3. **Sample the visible canonical range.**
   - *Reflowable EPUB (`epub_text`):* a bundled JS helper runs on the current resource through `EpubNavigatorFragment.evaluateJavascript` (or a registered `JavascriptInterface`). On resource load it indexes DOM text nodes using the exact `epub_text_v1` normalization (NFC, ASCII-whitespace collapse, code points) and checks the local length against the manifest weight. On settle — and at most every 250 ms while scrolling — it intersects text-node `Range.getClientRects()` with the viewport, converts the first/last visible code points to local offsets, adds `cumulative[spine]`, and returns the visible global range plus visible fraction. A weight mismatch disables evidence for that asset, records `text_model_mismatch`, and shows the user a one-time notice; it never guesses offsets.
   - *PDF, CBZ, fixed-layout EPUB (`fixed_pages`):* the range is the current page `[p−1, p)` from the locator; the page is "visible" when at least 50% of it is in the viewport (single-page PDF/CBZ; FXL validated against Readium's one-position-per-spine-item count).
4. **Accumulate exposure, then qualify.** While the reader is foreground and content is visible, each canonical unit in the visible range accumulates visible time. Units qualify at `dwell_ms` (default 1000 ms [target]; advanced setting 500/1000/2000). Backgrounding, screen-off, a full-screen dialog, a page change or a layout change stops accumulation for the old viewport; reflow/layout change resets accumulation for the new viewport. A jump never carries exposure across the gap. Fast flings and accidental turns shorter than the threshold never qualify. Scroll mode uses the same cumulative exposure with periodic sampling (conservative; paginated is the reference mode).
5. **Emit evidence, not coverage.** On leaving a page, hide/pause, or flush, qualified ranges are emitted as one `read.evidence` op (`source=page_view`, `ranges`, `session_id`, `layout_fingerprint`). Adjacent/overlapping pending ranges in the same flush may be merged; gaps never are. Independent of this, every settled navigation emits a `position.update` (`reason=page_turn|jump|open|manual`). A jump adds a position and zero evidence until the destination dwells.
6. **Update local state atomically.** Controller output goes through the outbox: Room local read state/outbox in one transaction, then the sync engine pushes. The UI's read map and covered percent are derived locally from applied server state + pending ops, so they respond immediately and work offline.
7. **Never:** derive evidence from `totalProgression`, a scrubber drag, TOC/search/link navigation, initial restore, or reflow; count physical-page entries; or set `finished` automatically. A suggestion is shown only when the derived `suggested_finish` is true; the user confirms.

Exact qualification rules, range algebra and failure cases live in doc 04 §3–§4. Android and server share the golden vectors in `contracts/reading/`; S1 in §10 is the load-bearing spike.

### 6.4 Annotation anchors

Readium's legacy EPUB selection returns a locator with `href`, fractional progression, nearest position and text quote/context, but no CFI or DOM range [research 02]. For each annotation the app stores:

- the **canonical range** for EPUB highlights (computed by the same JS bridge used for tracking, applied to the selection), when the selection maps cleanly;
- the **Readium locator(s)** for primary position and selection end, including `partialCfi`/`domRange`/`cssSelector` when obtainable, plus `text.before`/`highlight`/`after`;
- `quote`, `chapter_title`, `style`, and optional `note`.

Highlights render through Readium's `DecorableNavigator`; tapping opens edit/delete. The sync layer merges fields per doc 04 §5.3 and creates conflict copies for concurrent delete-vs-edit; the UI shows a conflict copy as a normal annotation with a small "kept from an edit on another device" note. PDF highlights are later (page + normalized quads); PDF bookmarks are page-only in v1. Repeated-text ambiguity (identical phrases, footnotes, multi-paragraph selections, CJK/RTL) is S2: pass requires ≥ 95% exact re-anchor on the corpus and **zero silent wrong-occurrence** highlights [target]; otherwise add an app-managed CFI layer before shipping highlights.
---

## 7. Fast add: scanner and imports

### 7.1 ISBN scanner

- CameraX preview + `ImageAnalysis` feeding ZXing's multi-format reader restricted to EAN-13 (and ISBN-10 via manual entry). On-device only; no Play Services requirement.
- **Continuous mode** is the default: a bottom sheet previews the matched book; "Save & next" (or Save, then the next scan replaces the sheet) keeps the camera live. Torch toggle, manual ISBN entry, and a scanned-today counter in the corner.
- Debounce the same barcode for 2 s; haptic + optional beep on decode; ambiguous reads show the top match with a "Not this one?" action.
- **Offline-first check:** normalize ISBN locally and check Room. A hit shows "Already in your library" immediately (work, cover, copy count); the user can add another copy locally as a pending scan. A miss shows "Will look up when online" and queues a `pending_scan`.
- **Online resolution:** batches of pending scans go through `POST /scans/resolve` (doc 07 §5). Outcomes drive UI: `created` → saved quietly; `copy_added` → saved; `already_owned` → stays in a "Review scans" queue with Add copy / Skip; `ambiguous` → candidate picker; `not_found` → manual title/author or ISBN-only; failures stay pending with retry.
- Optional fields (location, condition, acquired date, price) are editable after Save in the confirmation sheet's expandable "Details", never required before saving.

### 7.2 Import and share

- Intent filters: `ACTION_SEND` with `application/epub+zip`, `application/pdf`, `application/vnd.comicbook+zip`/`application/x-cbz`, plus `ACTION_VIEW` for the same types; also accept `*/*` only when the filename ends in `.epub`/`.pdf`/`.cbz` to survive providers that send `application/octet-stream`.
- Flow: copy URI to cache → compute SHA-256 + size → create upload session → stream chunks in a foreground Worker with notification/progress (resumable from last offset) → complete → show result (approved / needs review / duplicate).
- Auto-approve applies only when the server says the file's embedded metadata is complete and no duplicate/conflict exists, and only if the user kept the preference on; otherwise the import lands in Imports → Review with a badge. The share sheet result notification deep-links to the import or book.
- Large files over Wi-Fi only is a user preference (default off); cancellation deletes the server upload session and local part.

---

## 8. Security, privacy and data ownership

- No analytics, crash reporting, ads or third-party SDK telemetry. Network calls go only to the configured server; provider keys stay server-side. README/privacy statement states this plainly.
- HTTPS with system trust by default. User-installed CAs are honored (needed for self-signed homelab certificates); QR pairing carries the certificate fingerprint and the app warns on mismatch. Cleartext HTTP requires an explicit user confirmation and a persistent warning (pairing marks the server insecure); the app never silently downgrades an HTTPS URL, and plain-HTTP credentials/tokens are accepted only on a private LAN/VPN with that confirmation.
- Token random 256-bit, stored encrypted with an Android Keystore key (AES-GCM); never logged, never included in Android auto-backup; `allowBackup=false` (or data-extraction rules excluding token and DB).
- Files in app-private storage; no `FileProvider`-shared cache exposure beyond what share/open needs; no exported components without permission; deep links restricted to the app's pairing scheme.
- Screen capture: allowed by default in library; optional "Block screenshots in reader" setting (FLAG_SECURE) off by default.
- Deleting the app removes local downloads/cache; server data is untouched. Removing a book from the device never deletes it on the server unless the user explicitly chooses "Delete everywhere" (confirmation, owner).

---

## 9. Testing, quality and performance

| Area | Tests |
|---|---|
| Pure logic | Range union/mask algebra, qualifying-exposure logic, navigation-intent handling, HLC, ISBN normalization, DTO mapping — JVM unit tests with the same golden vectors as the server (`contracts/reading/`). |
| Database | Room schema, DAO queries, migration tests, transactional apply of pull pages, outbox crash recovery. |
| Sync | Fake server fixtures; push/pull/snapshot flows; 401/410/429/permanent rejection; two-device simulation at service level; property test that local union equals server union after arbitrary offline sequences. |
| Reader engine | Instrumented tests against an EPUB/PDF corpus: open, restore locator, TOC, page turns, slider jump, search jump, font/theme change, rotation, process death; assert emitted positions/evidence against golden vectors (jump adds zero evidence until dwell), not screenshots alone. Also a JS-bridge vs Go text-model parity test on the corpus. |
| Annotation anchors | Save/reload/rotate/font change corpus; repeated phrase, footnote, multi-paragraph, CJK/right-to-left text; assert exact anchor or explicit ambiguity warning. |
| Scanner/import | CameraX analyzer with synthetic barcode frames; manual ISBN; pending-scan state machine; resumable upload with injected failures; share intents with content URIs. |
| UI | Compose UI tests for library filters, book detail actions, Add sheet, review flow, settings; screenshot tests for key screens (Roborazzi/Paparazzi or instrumented goldens). |
| Performance | Macrobenchmark: cold start, library scroll, reader open, page turn jank on reference device; memory on large PDFs; baseline profiles. Budgets from doc 01 §6.2 recorded in `docs/measurements/`. |
| Accessibility | TalkBack script on device, 200% font scale, large display, Switch Access smoke, contrast checks; manual sign-off before v1. |
| Security | No secrets in logs/backups/exported sync logs; TLS failure and fingerprint mismatch paths; release build has no debuggable flag; dependency and manifest audit. |

**Quality gates:** `./gradlew test lint` green; debug and release builds install; instrumented suite green on available device/emulator; no P0/P1 crash or data-loss bug open; budgets measured or explicitly noted as unmet.

---

## 10. Spikes before committing to v1 reader scope (M2)

Each spike has a written result in `docs/measurements/` and a go/no-go for the affected v1 item. They are ordered by risk.

| # | Spike | Pass criterion | Fallback if it fails |
|---|---|---|---|
| S1 | Canonical read tracking: JS bridge via `evaluateJavascript` + `epub_text_v1` model, on a 10-book EPUB corpus + 3 PDFs (jumps, TOC, search, links, backward, font/screen/rotation changes, scroll mode, process kill); server/Javascript text-model parity | Golden vectors pass: jump to 90% adds zero evidence until dwell; reflow adds none; same text under ≥ 6 layouts yields identical covered code points; sequential reading has no holes; PDF pages exact; per-query JS latency acceptable on reference device. | (a) fix bridge/normalizer; (b) switch EPUB rendering to **Foliate-js** in a WebView (MIT, CFI/DOM access) with the same server text model and sync protocol; (c) only with explicit user acceptance, ship a labelled degraded Readium-position mode. Never silently relax the invariant. |
| S2 | Annotation anchor durability | ≥ 95% exact re-anchor, zero silent wrong-occurrence highlights on corpus. | Add CFI/DOM-range anchor layer; store both and prefer structural anchor. |
| S3 | PDFium on real corpus (20+ PDFs incl. 100 MB+, 500+ pages, scanned/two-column/CJK/RTL) | Agreed max file size opens without OOM; acceptable open time/page-turn latency on reference device; locator restore and 3.4 page numbering verified; cutout/rotation issues known. | Test Android `PdfRenderer`/Jetpack PDF or a separate PDF screen; reduce advertised max PDF size; document limits. |
| S4 | Compose ↔ Fragment lifecycle | Rotation/process death/multi-window return to same locator; no leaked WebView/navigator; insets correct. | Host reader in its own activity; isolate engine behind `ReaderEngine`. |
| S5 | Accessibility and typography stress | Written TalkBack script passes; 200% font scale usable in reader and library; contrast AA. | Adjust custom chrome; where Readium content is not accessible, document limitation and raise severity until fixed. |
| S6 | Sync convergence with two devices and different layout settings | Derived read set/covered fraction/frontier identical on both devices and server; per-device positions preserved; conflict copies preserved; no lost ops after kill/restart, 410 snapshot or epoch change. | Fix protocol/controller; do not ship sync until green. |
| S7 | Barcode scanner (ZXing CPU path) | ≥ 95% first-scan success on 30 real ISBN barcodes under normal indoor light [target], < 1 s decode [target]. | Switch to ML Kit bundled on-device scanner; keep UI/API unchanged. |

---

## 11. Android roadmap slice (detail in doc 08)

1. **M2 — reader proof:** bare app + Readium 3.4, open local EPUB/PDF, S1–S4 spikes, tracking controller and golden vectors, minimal library list from a fixture snapshot.
2. **M3 — real client:** pairing/auth, Room mirror, snapshot + sync ops/catalog pull, library and book detail, reader chrome/settings/annotations, offline downloads, stats.
3. **M4 — capture:** scanner + pending scans, share/upload + imports review, book detail metadata edits and collections, server metadata wiring visible in app.
4. **M5 — acquisition UI:** search/request/queue/staged import review.
5. **M6 — polish:** accessibility sign-off, performance measurement and tuning, visual polish, release build and update notes.