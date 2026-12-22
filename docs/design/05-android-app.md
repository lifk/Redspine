# 05 — Android app (Sanguine Reader: Rust + Rune)

**Status:** working draft · 2026-12-22  
**Depends on:** [01-product](01-product.md), [04-reading-sync](04-reading-sync.md), [07-api-contract](07-api-contract.md).  
**Research input:** [06-rune-platform](../research/06-rune-platform.md) (chosen UI stack), [02-android-readers](../research/02-android-readers.md) (reader UX/feature evidence; Readium is no longer the chosen engine), [04-sync-and-progress](../research/04-sync-and-progress.md).

---

## 1. Role and shape

Sanguine Reader is a native **Rust + Rune** Android app: the offline library, the scanning/import front end and a Rune-native EPUB/PDF reader. The UI is Rune views written in Rust; Android-specific services live in a thin Kotlin shell around Rune's stock host. The app talks only to the Sanguine server's `/api/v1`.

| Choice | Decision | Why |
|---|---|---|
| Language / UI | **Rust** workspace crate `sanguine-android` (cdylib) + **Rune** (pinned `dev` rev), `rune-kit` components, shared `sanguine-ui` | Owner-directed Rust + Rune stack; one UI framework for app and web admin; Rust core/reader shared with server; closest path to Blood for logic. |
| Android host | Rune's Kotlin host (`RuneActivity`/`RuneView`, `SurfaceView` + JNI) + a small `android/` extension (`ScanActivity`, `IntentBridge`, optional `PdfRendererBridge`) | Rune has no camera, ebook share-intent or PDF rasterizer APIs today (research 06 §2); all UI and app logic stays in Rust/Rune. |
| Reader engine | **Rune-native `sanguine-reader`**: reflowable EPUB 2/3 (documented style subset) + rasterized PDF pages | No Readium/WebView under Rune (Android `native_view` is not supported); owning layout gives exact canonical ranges for truthful progress (doc 04 §2.2). |
| Min SDK / target | minSdk **26**; compile/target SDK pinned at M2 (Rune examples use targetSdk 35 on 2026-12-19) | Matches Rune's Android example host; modern notification/credentials APIs. |
| Local data | `rusqlite` (bundled SQLite) mirror + Rune `Credentials` (Android Keystore) for the device token + app-private files | Same SQL philosophy as the server; persistent offline mirror/outbox; token never in plain prefs. |
| Network | Rust `reqwest` + `rustls` (no OpenSSL) with resumable downloads/uploads | Shared API DTOs; Android-friendly TLS; offline-first. |
| Background work | Off-thread Rust tasks (`rune::Latest`/`task`) while the process lives; resumable on return; no WorkManager in v1 | Rune's Android host has no background scheduler API; correctness does not depend on syncing while the app is closed. A thin Kotlin scheduler bridge is a later option. |
| Barcode scanner | Thin Kotlin `ScanActivity` (CameraX + ZXing core, no Play Services) launched from Rune; results via JNI to Rust | Rune has no camera API; keeps the scanner tiny and the queue/review UI in Rune. |
| PDF rasterizer | `PageRasterizer` trait: primary candidate Rust PDFium (`pdfium-render`); fallback thin Kotlin `PdfRenderer` bridge | Spike S3 chooses by corpus, memory, packaging and build simplicity; sync/paging logic stays in Rust either way. |
| Blood | UI stays Rust + Rune; shared pure crates (`sanguine-core`, `sanguine-text`, range/HLC/sync rules) are the Blood-portable layer | Blood has no public Android/UI target; Rune UI is not ported. |

**Placeholders:** package `dev.luis.sanguine`, Rune rev, exact crate versions and targetSdk are fixed in M2 and recorded in `docs/versions.md`.

---

## 2. Crates touching the app

| Crate / folder | Responsibility | Notes |
|---|---|---|
| `sanguine-core` | Domain types, UUIDv7 helpers, HLC, interval/mask algebra, coverage/frontier math, ReaderLocator, tracking controller state machine | Pure Rust; no I/O; unit + property tests; native and wasm |
| `sanguine-text` | `epub_text_v1` parse/normalize/manifest/hash | Shared with server ingest and `sanguine-reader`; the manifest is verified on device before tracking |
| `sanguine-api` | DTOs, error codes, sync op types, auth payloads, client traits | Shared by server, Android client, web admin |
| `sanguine-reader` | EPUB container/OPF/XHTML/CSS subset parser, flow tree, layout/pagination with Rune text, page index, selection hit-testing/highlight geometry, PDF page model, `PageRasterizer` trait, chapter/page caches | Engine is Rune-native; no webview; pure parts testable headlessly |
| `sanguine-ui` | Shared Rune theme, tokens, formatting, book card, progress strip, form controls, sheets, dialogs, empty/error states | Shared with `sanguine-web` admin; `rune-kit` components where suitable |
| `sanguine-android` | Rune app entry (`rune::android_main!`), navigation/state, library/detail/reader/scan/import/acquire/stats/settings views, app SQLite mirror, sync engine, API client, platform bridge declarations | cdylib + rlib; only crate with Android entry point |
| `android/` | Thin Kotlin host based on Rune's `RuneActivity`/`RuneView` + `ScanActivity`, `IntentBridge`, optional `PdfRendererBridge`; manifest/resources/icons | No app screens in Kotlin; reviewed on every Rune bump |

**Dependency rule:** `sanguine-reader` and `sanguine-core` do not depend on server crates; `sanguine-ui` does not touch SQLite/network; UI code never performs file/DB/network I/O on the frame thread.

---

## 3. Local storage and offline model

### 3.1 SQLite mirror (`rusqlite`, bundled)

The app keeps a local SQLite database (WAL) with the same entity shapes as the server where practical, plus local-only tables:

- Shared catalog mirror: `works`, `editions`, `copies`, `assets` (with coord fields + manifest), `contributors`/credits, `series`, `identifiers`, `genres` + `work_genres`, `tags` + `work_tags`, `collections` + `collection_items`, image references. Denormalized `work_card` projections and cached detail JSON keep list/detail queries cheap.
- Personal mirror: `reading_state`, `reading_position` (all known devices, including this one), `asset_progress`, `read_interval` (materialized read set from applied server state), `annotations` (+ conflict copies), `reading_sessions`.
- Sync: `pending_ops(op_id PK, type, asset_id?, collection_id?, annotation_id?, session_id?, hlc, base_seq, payload_json, created_at, attempts, state, last_error)`, `sync_meta(device_id, ops_cursor, catalog_cursor, min_retained_seq, genres_revision, log_epoch, last_push_at, last_pull_at, needs_snapshot)`, `pending_scans(scan_id PK, isbn, scanned_at, state, result_json)`, `local_uploads(upload_id, asset info, offset, total, sha256, state)`, `provider-free notes`.
- Local-only: `ui_state` (library filters/sort, reader settings, download state), `chapter_layout_cache` (optional derived cache keyed by asset hash + style hash + viewport; bounded by bytes/entries), `download_queue`.

**Apply rules:** snapshot, ops page and catalog page each apply in one SQLite transaction; cursors advance in the same transaction. Snapshot install replaces server-mirror tables and then reapplies still-pending outbox ops to the local view (outbox never cleared by snapshot). Pulled personal ops apply merge semantics locally (evidence union, HLC mask comparison, per-field LWW, session UUID dedupe, collection registers); catalog upserts replace by `revision`, deletes remove rows. If local derived read state disagrees with the server's recomputation after a completed sync, that is a bug; Settings exports a redacted diagnostic.

**Migrations:** numbered SQL migrations embedded in the binary, applied at startup in a transaction; migration tests on fixture DBs. Because the mirror is rebuildable, a migration failure may trigger a local snapshot rebuild with user consent, but never discards pending ops/pending scans without exporting them first.

**Local search:** SQLite FTS5 over cached title/authors/series/tags/identifiers (or `LIKE` fallback for short/ISBN queries if FTS5 proves noisy). Offline results are marked local; online refresh can replace them.

### 3.2 Files

- Downloaded assets live in app-private storage `files/library/<asset_id>/<safe_filename>`; write to `.part`, hash while downloading, verify SHA-256/size, atomic rename. Mismatch deletes the part and retries once from zero; second failure is surfaced.
- Resumable downloads use `HEAD` ETag + `Range`; if ETag changes (new asset), restart.
- Covers use Rune's image pipeline with a bounded memory/disk cache (target ~150 MiB [target]); metadata remains usable without covers. Chapter layout caches and decoded image caches are bounded by bytes and entries; evict on memory pressure/background.
- Removing a download deletes only the local file; reading state/annotations stay. No automatic eviction in v1; Settings shows per-book and total storage.
- Shared/opened imports are copied to app cache with their fd, hashed, then uploaded; cache copies are deleted after completion.

### 3.3 Snapshot and delta

1. **Pair/login** → `GET /sync/snapshot` (compressed) → install catalog + personal baseline in one transaction; store `ops_cursor`, `catalog_cursor`, `min_retained_seq`, `log_epoch`; then start pulls. The library renders from the local mirror immediately after install.
2. **Reconcile:** push outbox (≤ 500 ops / 1 MiB per batch) → pull `GET /sync/ops?after=<ops_cursor>` until caught up → pull `GET /sync/catalog?after=<catalog_cursor>` until caught up; if `genres_revision` changed, fetch `GET /genres`. Each page transactionally advances its cursor.
3. **Recovery:** `410 cursor_expired` (pull) or `409 epoch_mismatch` (push) → snapshot (keep outbox/pending scans), reapply outbox optimistically, push again, continue. Network failure leaves the outbox for later.
4. **Optimistic writes:** every reading action updates local state + appends to `pending_ops` in one transaction; the reader turns pages without waiting for the network. Echoed or pulled copies of our ops are idempotent (union/LWW/UUIDs).

All file, DB and network work runs off the Rune frame thread; results land as state through `Latest`/task callbacks. UI reads only in-memory state.

---

## 4. Sync engine

- **Triggers:** app foreground/resume, connectivity regained (Rune `on_network_change`/`network_status`, requires `ACCESS_NETWORK_STATE`), after personal mutations with a short debounce (≈2 s [target] while active), reader leaving a page/flushing, and manual "Sync now". Background sync while the app is closed is **not** in v1 (no WorkManager in Rune's host); sync runs on next open/resume, and uploads/downloads resume from recorded offsets. This is honest for a personal reader; an optional Kotlin scheduler bridge can be added later.
- **Order:** push outbox → pull personal ops → pull catalog. Reading data is pushed even if pull fails. Snapshot only when there is no cursor, or on 410/epoch mismatch.
- **Outbox:** `pending_ops` carries the doc 04 §6.2 op types exactly (`position.update`, `read.evidence`, `read.mask`, `annotation.create|patch|delete`, `reading_state.patch`, `collection.upsert|delete|item.set`, `session.record`). `op_id` is assigned at enqueue; payloads are immutable after that.
- **Coalescing:** only qualified evidence ranges are coalesced in memory before enqueueing: adjacent/overlapping `read.evidence` ranges with the same asset/source/session merge (cap ~200 ranges/op); gaps never bridge. A 40-page silent session becomes one evidence op per flush window, not 40. Other ops are never coalesced.
- **Flush points:** qualified page evidence is flushed on leaving the page, pause/background, and at least every 2 s while qualified evidence is pending (doc 04 §4.2). Positions (`position.update`) are sent when navigation settles. Annotation and reading-state edits enqueue after their local transaction commits.
- **Retries/clock:** network/5xx/429 → backoff + `Retry-After` (retry on next sync trigger or timer while active); 401 → stop, mark needs re-pair, keep outbox; `409 epoch_mismatch` → snapshot + re-push; `413 batch_too_large` → split; retryable `clock_out_of_range` → reset HLC physical from `server_time`, regenerate HLCs for unsent ops; permanent per-op rejection → dead-letter with diagnostic and non-blocking notice. `accepted` and `duplicates` clear the outbox row. Advance HLC on every `server_hlc`; capture local timezone offsets for sessions.
- **Sessions:** each reader-active period creates a UUID; `active_ms` accrues only while reader content is visible and foreground; emit `session.record` at end or every 10 minutes as a fresh chunk UUID. Server flags impossible durations rather than dropping them (doc 04 §5.5).
- **Diagnostics:** Settings → Sync shows `log_epoch`, cursors, `min_retained_seq`, pending/dead-letter counts, last push/pull, clock-skew estimate, download status, and a redacted export. Same engine is tested headlessly in Rust against a mock server and on device.

---

## 5. Rune UI: navigation and screens

The app is a Rune application (`App::new(AppSpec...)` + `rune::android_main!`). State is one `AppState` (plus per-screen substates and pure selectors/regions to limit rebuilds); navigation is an enum stack with the Android Back button routed by Rune as Escape (close sheets/pages first). Large lists use `virtual_rows`; static subtrees use `memo`; expensive computations are cached with `Selector`/`Tracked`. Theme tokens and components come from `sanguine-ui`; dark/light follow the system with an in-app override. Layout respects `Cx::safe_area()`, keyboard insets and foldable display features exposed by Rune.

Bottom destinations: **Library**, **Acquire**, **Stats**, **Settings**; a primary **+** action on Library opens the Add sheet (Scan ISBN, Import file, Add manually, Search & acquire). Reader is a full-screen page outside the bottom bar.

- **Library (home):** top bar with sync/offline indicator and search field; filter chips/sheet (genre tree with descendant semantics, tags, collection, format, ownership, reading status, downloaded); sort; grid/list; "Continue reading" row showing cover, title, covered-fraction strip and resume point (with device/format if from another device); all books with cover, title, authors, physical/ebook/format badges and a two-tone read strip where gaps stay visible. Long-press quick actions. Empty state offers Scan ISBN / Import file.
- **Search:** local SQLite FTS results instantly; online/server refresh when available; ISBN typed goes to the identifier index; selecting a result opens detail.
- **Book detail:** cover header, title/subtitle/authors, status control + rating, progress panel (covered percent, resume point, furthest read, read map, "Mark as finished" with confirmation when coverage is low), primary Continue/Read (downloads first if needed), overflow (edit metadata, add copy/format, add to collection, download/remove, delete), and sections: About, Copies (physical copies with location/condition/loan/ownership; digital copies with assets/formats/sizes), Genres & tags, Highlights & notes (grouped, jump to canonical range), Metadata sources (claims/conflicts, accept suggestion, lock/unlock).
- **Add hub / Scan:** §7. **Imports:** uploads and server staged imports with state (Uploading, Analyzing, Needs review, Duplicate, Approved, Rejected, Failed); review screen shows embedded metadata, match candidates, proposed new work/edition, editable fields, approve/reject.
- **Acquire:** query and results (title, author, format, size, filename), request, queue state including waiting-remote, completed downloads linking to imports; disabled-module banner with link to web admin; no IRC config in the app in v1.
- **Stats:** books finished, active time, fixed-page pages read, canonical units/time for reflowable EPUB, sessions, per-book read map, calendar heatmap; units are labelled honestly and never mix rendered EPUB pages with PDF pages.
- **Settings:** server URL/account/device, pairing, sync now + diagnostics, downloads/storage, reader defaults (theme, font, margins, dwell threshold in an advanced section), import preferences, theme, about/version, sign out/revoke this device.

**Accessibility:** use Rune roles/labels/checked/focusable state on every custom control; reader controls have accessible names and custom actions (next/previous page); progress strips carry textual descriptions; contrast checked for all themes; test TalkBack and large font/display settings on device with a written script (open → TOC → next page → select → highlight → notes → scan → import). Rune provides an Android `AccessibilityNodeProvider` and focus handling, but custom reader content must be validated, not assumed.

---

## 6. Rune-native reader (`sanguine-reader`)

### 6.1 Why native instead of an embedded engine

- Rune's Android host cannot embed a `WebView`/`native_view` (research 06 §2), so a Readium-Kotlin reader would split the UI into Kotlin and break the Rust+Rune direction.
- The canonical read model (doc 04) requires exact visible ranges. With our own layout, every laid-out text run already carries `[start, end)` canonical offsets — no DOM queries, JS bridge, CFI/quote matching or toolkit-position heuristics. Progress truth, highlight anchors and in-book search share one coordinate system.

The cost is real: we build the EPUB rendering subset and PDF page layer ourselves. v1 therefore narrows formats deliberately (§6.2) and tests the renderer first (S1–S3).

### 6.2 Supported formats and EPUB style subset (v1)

**Reflowable EPUB 2/3** with:
- Container/OPF/spine/manifest; NCX and EPUB 3 nav TOC; metadata extraction; cover; `linear="no"` items parsed but not in linear reading order; DRM-protected EPUB rejected at ingest/app open with a clear message.
- XHTML structure: `body`, `section`/`div`/`article` blocks, `p`, `h1`–`h6`, `em`/`i`, `strong`/`b`, `u`/`s`, `sub`/`sup`, `span`, `br`, `hr`, `blockquote`, `ul`/`ol`/`li`, `pre`/`code`, `a` (internal/external/footnote links), `img` (local package images), simple `table`/`tr`/`td`/`th` (flow-preserving basic rendering), `ruby` with fallback rendering. Unknown inline elements flatten to their children; unknown block elements become generic blocks.
- CSS subset: font family/size/weight/style, colour, background (limited), text alignment, line-height, margins/padding, text-indent, list style/indent, basic borders, image width/max-width/height, `page-break-*`/`break-*` hints, `display: none` (hidden elements stay in the canonical model but are not laid out as visible). Ignored with documented fallback: floats, absolute/fixed positioning, transforms, animations, multi-column, CSS grid/flex for page layout, generated content, web fonts as executable/remote resources. User theme/typography overrides win where appropriate.
- **No scripts, no remote resources, no iframes/forms/audio/video** in v1; remote images are blocked and shown as placeholders. Each unsupported item is ignored safely, never executed.

**Not in v1 (clear "not supported yet" state):** fixed-layout EPUB, CBZ/CBR/comics, MOBI/AZW3, PDF text reflow/annotations/search/TTS. **PDF v1:** page-faithful rasterized pages with fit-width/fit-page, pinch zoom/pan, rotation, paginated/continuous modes, page slider, TOC/bookmarks if extractable, page-exact progress; no PDF text selection/highlights/search/TTS.

### 6.3 Layout and rendering pipeline

1. **Open (background thread):** parse container/OPF/spine, verify the EPUB against the server manifest (doc 04 §2.2), parse the first spine item(s) and CSS subset into style trees; land an `OpenBook` state through Rune.
2. **Flow tree:** blocks + inline runs with resolved style, link targets, image refs, canonical global ranges. Image-only spine items produce the synthetic unit.
3. **Layout (background, Rune text engine):** shape/wrap/justify paragraphs with `rune-text` at the current content width/style; measure images (decode off-thread, cache); split flow into pages (paginated) or row layout (scroll). Each page/row index stores, per run, its canonical `[start,end)` and geometry. Pagination respects widow/orphan-ish simple rules (keep headings with next paragraph if cheap), forced breaks and images that don't fit.
4. **Paint (Rune):** the reader view builds Rune elements/canvas draws for the current page/visible rows from the layout, with theme colours, highlights, selection and link hit areas. Page turns swap the page index; optional short animation respects reduced motion.
5. **Caches:** bounded LRU of laid-out chapters/pages keyed by asset hash + style hash + viewport/font metrics; decoded images bounded by bytes; release on memory pressure/background. Layout invalidation on font/theme metric/margins/orientation/mode changes re-runs step 3 from the existing flow tree.
6. **Performance:** parse/layout off the frame thread; target first page visible ≤ 300 ms [target] after opening a typical chapter, page turn ≤ 16 ms [target] for laid-out pages; measured in S1/S7.

### 6.4 Reader chrome and controls

- **Top bar (auto-hide):** back, chapter/title, TOC, search, overflow.
- **Bottom bar:** label + scrubber with a coverage track (covered ranges darker, gaps lighter, current/resume marker). Dragging previews a destination; release is a jump (doc 04 reason `jump`). PDF shows "Page 120 of 320"; reflowable EPUB shows a derived label ("37% · chapter 5") and never a fake fixed page count.
- **Navigation:** tap zones (configurable: previous/next/toggle chrome), swipe in paginated mode, optional volume-key page turns via Android key events if Rune exposes them (spike); all page turns use the controller's page-turn path, TOC/search/links/footnotes/bookmarks/scrubber/initial open use jump. No sequential gap filling — evidence comes only from layout exposure.
- **Typography (EPUB reflow):** font family (bundled/system serif, sans, optionally OpenDyslexic later), size, line height, margins, paragraph spacing, alignment, hyphenation if Rune text supports it (otherwise off), publisher style toggle. Persist in app settings (global + per-book).
- **Themes:** light, sepia, dark, true-black OLED + custom text/background; in-reader brightness overlay; keep-screen-on toggle via a thin host window flag (Rune exposes no such toggle in the checked rev); image dimming off by default.
- **TOC/bookmarks:** TOC from nav/NCX; bookmark current canonical locator/range; list with chapter/excerpt; tapping is a jump.
- **In-book search (EPUB):** search the parsed normalized text model locally (case/diacritic options later); results show chapter + excerpt; selecting maps canonical offset to the page/scroll position and jumps. No server call needed; PDF search is out.
- **Highlights and notes (EPUB v1):** long-press + drag selection over laid-out runs; selection bar offers Highlight (colour), Note, Copy, Share; highlights paint as run background/underline; tap opens edit/delete; notes list per book/global. Anchors are canonical ranges + ReaderLocator hints + quote/context (doc 04 §5.3); conflict copies surface with a small note. This is S2.
- **PDF controls:** fit width/page, pinch zoom, pan, rotation, paginated/continuous, page slider, TOC/outline if extractable, page bookmarks, page-exact progress; no text operations in v1.
- **Unsupported books:** the detail screen labels the format; opening a DRM/unsupported file explains why in a dialog and offers delete/no-op, never crashes.
- **TTS, dictionaries, translation, FXL/CBZ:** not in v1; selection menu leaves room for later.

### 6.5 Tracking controller

`TrackingController` lives in `sanguine-core`/`sanguine-reader` and implements doc 04 §4:

1. **Inputs from Rune reader:** reader visible (foreground, unobscured), page/row layout index (canonical ranges of visible runs), settled position + `page_turn`/`jump` reason, layout-changed, flush requests.
2. **Exposure:** accumulate visible time per canonical unit while visible; qualify at `dwell_ms` (default 1000 ms [target]; advanced setting 500/1000/2000). Backgrounding, screen off, dialogs, page change or layout change ends accumulation; reflow starts unqualified. Scroll uses periodic exposure sampling; fast flings do not qualify.
3. **Emit:** qualified-but-unflushed units → one `read.evidence` op (`source=page_view`, ranges, session id, layout fingerprint) on page leave/hide/flush (at least every 2 s pending [target]). Settled navigation → `position.update` with reason. A jump adds a position and zero evidence until the destination dwells.
4. **Local state:** evidence/positions update local mirror + outbox in one SQLite transaction; UI reads local derived state (covered percent/read map/resume) immediately and offline. No `finished` automation; only derived `suggested_finish` drives a confirmation prompt.
5. **Text model mismatch / page count mismatch:** disable evidence for that asset with a diagnostic and user notice; reading/display still works; never guess.

Tests include shared golden vectors, jump-to-end invariants, reflow equivalence, outbox crashes and multi-device convergence (doc 04 §9).

### 6.6 Selection, highlights and notes (EPUB)

- Selection uses the current page/row layout: pointer down starts at a run/code-point offset, drag extends, long-press selects a word or sentence (locale-aware basic rules). Selection handles and a floating action bar are drawn in Rune (Rune's selection infrastructure patterns can be reused; no editable field required).
- Highlight rendering splits styled runs at highlight boundaries and sets background/underline tokens; multi-page highlights can span pages and are found by canonical range when painting any page. Notes attach to the same range/locator. Copy puts plain text (with optional citation) on the clipboard via Rune.
- Anchors never need quote re-matching because the canonical range refers to immutable asset text; quote/context are stored for export/readability. The S2 spike validates selection feel, cross-page highlight painting, CJK/RTL/combining-mark mapping, and performance; pass criterion: exact canonical ranges, no off-by-one on grapheme clusters, stable across font/rotation changes, smooth drag at 60 fps on reference device.

### 6.7 PDF page pipeline

- `sanguine-reader` defines `PageRasterizer`: `page_count()`, `render_page(page, scale, rotation) -> RGBA bitmap + dimensions`, optional TOC extraction. Candidate backends: **Rust + PDFium** (`pdfium-render`, bundled PDFium binaries for Android ABIs) and **Kotlin `PdfRenderer` via JNI** (platform API, small shell, rasterizer only). S3 compares build/package size, ABI support, memory, speed, encrypted-PDF handling and max document size; the chosen backend is recorded and isolated.
- Rendering happens off the frame thread; a bounded page cache (e.g. current ±1 pages at current zoom + thumbnails [target]) keeps RGBA memory under a configured ceiling. Rune displays page bitmaps at viewport fit/zoom; gestures are Rune pointer/scale events (zoom/pan live values where possible). Page turns update position/page coverage after dwell; page count is validated against `coord_total` before enabling evidence.
- If no backend passes S3 at the agreed max PDF size, v1 lowers the documented PDF limits or defers PDF; EPUB work is unaffected.

---

## 7. Fast add: scanner and imports

### 7.1 ISBN scanner

- Rune opens **Add → Scan**; the Rust controller launches Kotlin `ScanActivity` via a small JNI/platform bridge. `ScanActivity` is a full-screen CameraX preview + ZXing core analyzer restricted to EAN-13 (no Google Play Services), with torch toggle, continuous scanning with a 2 s duplicate debounce, haptic/beep, and Cancel. It returns scanned ISBN strings (and optional format hint) to Rust through a callback channel; all queue/review UI is Rune.
- The Rust controller normalizes ISBNs (ISBN-10/13, check digits, ISBN-10→13 matching), checks the local SQLite identifier index instantly, and shows "Already in your library — N copies" with Add another copy (local pending scan) or Skip. Unknown books queue as `pending_scans` offline or resolve immediately online via `POST /scans/resolve`.
- Outcomes map to the doc 07 §5 state machine: `created` saved quietly; `copy_added` saved; `already_owned` goes to Review scans (Add copy / Different edition / Skip) and never auto-creates a copy; `ambiguous` opens candidate picker; `not_found` offers manual title/author or explicit ISBN-only save; `invalid_isbn` re-enters; provider failure keeps pending. Batches of up to 50 scans on reconnect; `scan_id` idempotent for 24 h+.
- Camera permission is requested by `ScanActivity` (manifest `CAMERA`); denial leaves manual ISBN entry available. Scanner is not a reason to keep the camera open outside the Activity.

### 7.2 Import, share and open-with

- **Share/open-with:** a thin Kotlin `IntentBridge` (in `android/`, attached to the Rune host Activity or a trampoline) accepts `ACTION_SEND`/`ACTION_VIEW` for EPUB/PDF MIME types and filename extensions, receives the `content://` URI/fd, and forwards name/size/fd to Rust via JNI. Rust copies to app cache, hashes, then uploads. (Relying on Rune's built-in incoming-URL routing is not enough for ebook content URIs; research 06 §2.)
- **SAF picker:** Rune's `Tx::pick_file` supplies fd-backed `FileHandle`s directly; Rust hashes and uploads without an extra cache copy where possible.
- **Upload:** create session → contiguous chunks from a worker thread with progress in Rune → complete → server returns approved / needs-review / duplicate. Resumable from recorded offset after interruption/app return; cancel removes local part and server session. Large-file Wi-Fi-only preference is a later nicety.
- **Auto-approve:** only when the server says embedded metadata is complete and no duplicate/conflict exists and the user kept the preference enabled; otherwise the import lands in Imports → Review (proposed metadata, candidates, choose existing/new, approve/reject). The share flow deep-links to the import or book.
- All uploads run while the app process is alive; if the user leaves, the upload resumes on return. There is no WorkManager/background upload in v1.

---

## 8. Security, privacy and data ownership

- No analytics, crash reporting, ads or third-party telemetry. Network calls go only to the configured server; provider keys stay server-side.
- HTTPS with system trust; self-signed homelab certificates are supported through the thin Kotlin trust bridge (load Android system + user CAs into the rustls root store) or an explicit certificate/fingerprint import at pairing. QR pairing carries the certificate fingerprint and warns on mismatch. Cleartext HTTP requires explicit confirmation and a persistent warning; the app never silently downgrades HTTPS.
- Device token is stored through Rune's AndroidKeyStore-backed `Credentials`; Android Auto Backup excludes the credentials prefs file so a restored device cannot inherit an unusable encrypted token (re-pair instead). Tokens are never logged.
- App-private storage for downloads/cache/database; no exported components without permission; only the scanner Activity/intent bridge are exported where Android requires it (validate and whitelist MIME/types).
- Deleting the app removes local data; server data is untouched. Removing a download never deletes server data; "Delete everywhere" is explicit owner confirmation. Screenshot blocking in the reader is not a v1 feature unless Rune exposes a supported flag (not found today).
- Reading data (beliefs, health, politics etc. revealed by titles/progress) stays on the user's server and device; export/delete flows are provided by the server and mirrored in the app settings.

---

## 9. Testing, quality and performance

| Area | Tests |
|---|---|
| Pure logic | Interval/mask algebra, coverage metrics, exposure qualification, HLC, ISBN normalization, ReaderLocator mapping, SQL migration helpers — `cargo test` + `proptest` with shared golden vectors from `contracts/reading/`. |
| `sanguine-reader` | EPUB parsing/style-subset tests on a corpus; pagination determinism; canonical range mapping; reflow equivalence across ≥ 6 layouts; CJK/RTL/combining marks/emoji; image-only spine; malformed/unsupported/DRM files; bounded caches. Headless Rust tests for layout/tracking; Rune headless runtime tests for reader views. |
| Local DB/sync | SQLite schema/migration tests; snapshot/ops/catalog apply transactions; outbox crash matrix; convergence with two simulated clients; 401/409/410/413/timeout paths; HLC clock fuzz. |
| Rune UI | Headless snapshots + element-tree assertions + scripted pointer/key input for shared components and key screens (library, detail, reader chrome, review, settings) on native; Rune Android inspect socket for on-device tree/snapshot checks. |
| Android platform | Instrumented/emulator tests for RuneActivity lifecycle/rotation/deep links, SAF pickers, Keystore credentials, `ScanActivity` (synthetic barcode frames or known test codes), `IntentBridge` with content URIs, optional PDF bridge; permission denial paths. |
| Reader device tests | 10-book EPUB corpus + PDF corpus: open/TOC/search jump/next/prev/scrubber/link/footnote/back, font/theme/rotation/scroll switching, process death, low-memory; golden emitted evidence/positions. PDF zoom/pan/scroll/page restore/memory. |
| Performance | Measure cold start → library first frame, reader open, chapter layout, page turn jank, memory on large EPUB/PDF, APK size; record in `docs/measurements/`. Rune frame profiling (`--profile perf` equivalent on device if available) + Android tools. |
| Accessibility | Written TalkBack script, font scale 200% where applicable, contrast, focus order, reduced motion; manual device sign-off. |
| Security/build | No secrets in logs/backups/exports; TLS failure and fingerprint paths; release APK not debuggable; dependency audit; Rune pin check; `cargo clippy -D warnings`. |

**Quality gates:** `cargo fmt --check`, `cargo clippy --all-targets -- -D warnings`, Rust tests green; Rune Android APK builds and installs; Rune Web admin builds (doc 03/08); instrumented suite green on available device/emulator; no open P0/P1 crash/data-loss bug; budgets measured or explicitly noted as unmet.

---

## 10. Spikes before committing to v1 reader scope (M2)

Each spike writes `docs/measurements/M2-<id>.md` with a go/no-go.

| # | Spike | Pass criterion | Fallback / consequence if it fails |
|---|---|---|---|
| S1 | **Rune-native EPUB flow renderer + canonical tracking** on a 10-book reflowable corpus (jump/TOC/search/link/backward, font/rotation/scroll changes, process kill, large chapter, images/table) | Golden invariants pass (jump to 90% adds zero evidence until dwell; reflow adds none; same passage under ≥ 6 layouts gives identical covered code points; no sequential holes); no visual corruption on the corpus's supported styles; first page ≤ 300 ms [target] after open; page turn ≤ 16 ms [target]; memory bounded. | Narrow the supported-style contract (e.g. defer tables/ruby/advanced CSS to post-v1), optimize layout, or (last resort) revisit format scope with the owner. Do **not** switch to a Kotlin WebView reader; the Rune/Rust direction stands. |
| S2 | **Selection, highlights and notes** over Rune-laid-out text | Exact canonical ranges for word/line/cross-page/cross-paragraph/CJK/emoji selections; no off-by-one; smooth drag/selection handles; highlights stay on the same text across font/theme/rotation/pagination changes; conflict-copy UI; 60 fps on reference device [target]. | Simplify v1 selection (e.g. word/sentence/paragraph-level selection) or improve hit-testing; highlights do not ship until exact mapping passes. |
| S3 | **PDF rasterization**: Rust PDFium vs Kotlin `PdfRenderer` bridge on 20+ real PDFs (textbook, scanned, two-column, CJK/RTL, 100 MB+, 500+ pages) | Choose one backend; agreed max PDF opens without OOM; acceptable open/page-turn latency on reference device; zoom/pan/rotation/scroll/cutouts correct; page count matches server `coord_total`; encrypted PDFs rejected gracefully; APK size impact measured. | Lower documented PDF limits, use the other backend, or defer PDF to v1.1; EPUB work continues. |
| S4 | **Rune Android host + thin bridges**: stock RuneActivity lifecycle/rotation/insets/Back, bundled SQLite (`rusqlite`) open/migrate, Keystore credentials, SAF fd file handles, `IntentBridge` content URI, `ScanActivity` result callback, rustls + system/user CA trust path, JNI error paths | Rotation/process death preserves reader position/outbox; credentials round-trip and are excluded from backup; pick/share flows deliver readable fds; scanner returns ISBNs reliably; HTTPS works against a self-signed server with a user CA or imported fingerprint; no leaked Activity/SurfaceView. | Adapt the Kotlin shell (still thin, no app UI); pin Rune rev or file upstream issue; scanner/intent bridge fallback to simpler Activity flows. |
| S5 | **Rune Web admin** (shared `sanguine-ui`): dual WebGPU/WebGL2 build served at `/admin`; login cookie + CSRF; browser matrix; startup/size; keyboard focus/ARIA | Admin loads and logs in in supported desktop browsers (WebGPU and WebGL2 paths); CSP passes with `wasm-unsafe-eval`; first interactive ≤ 2.5 s LAN warm [target]; bundle sizes recorded; keyboard navigation and labels usable. | Desktop-first supported-browser message + optional native admin CLI for blocked browsers; optimize/split Wasm; web admin remains Rune Web per direction. |
| S6 | **Sync convergence** with two devices and different layouts | Derived read set/coverage/frontier identical; per-device positions preserved; conflict copies preserved; no lost ops after kill/restart, 410 snapshot or epoch change. | Fix protocol/client; sync does not ship until green. |
| S7 | **Performance and accessibility** soak: library scroll, reader open/layout/page turn, stats, scanner/import; TalkBack script; 200% font/display size; low-memory pressure | Budgets measured with numbers; no crashes/OOM over a 30-minute reading session; TalkBack script passes; reduced-motion respected. | Fix the highest-value measured problem, re-run; document any unmet budget with cause/plan. |

---

## 11. Android roadmap slice (detail in doc 08)

1. **M2 — reader proof:** workspace + pinned Rune + Android hello; `sanguine-text`/`sanguine-reader` parsing and EPUB layout prototype; tracking controller + golden vectors; PDF backend bake-off; S1–S5. No full server needed beyond fixtures.
2. **M3 — real client:** Rust server sync available; local SQLite mirror, pairing/login, snapshot + outbox + sync; library, book detail, reader chrome/settings, selection/highlights via S2 path, offline downloads, stats; S6/S7 first pass.
3. **M4 — capture and metadata UI:** ScanActivity + pending scans/review, share/open-with IntentBridge, SAF import, resumable upload + imports review, metadata edit/conflicts, collections, Calibre/import status visibility.
4. **M5 — acquisition UI:** search/request/queue/staged import review (server module/helper first).
5. **M6 — polish:** accessibility sign-off, performance tuning, visual polish, release APK signed and reproducible-ish, store-independent distribution notes, docs/versions.