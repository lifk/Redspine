# 05 — Android app (Redspine Reader: Blood + Blood UI)

**Status:** living Android client contract · updated 2026-12-29 (originally drafted 2026-12-22; current implementation is the shared client shell + native pairing/reader described below and in [design 13](13-screen-catalog.md), with manga/light-novel chapter features in [design 14](14-manga-and-light-novels.md) and remaining work in [design 15](15-unified-roadmap.md))  
**Depends on:** [01-product](01-product.md), [04-reading-sync](04-reading-sync.md), [07-api-contract](07-api-contract.md), [03-server-architecture](03-server-architecture.md).  
**Research input:** [07-blood-v0.0.19-release](../research/07-blood-v0.0.19-release.md) (historical v0.0.19 evaluation), [19-blood-ecosystem-2026-12-30](../research/19-blood-ecosystem-2026-12-30.md) and [M60](../measurements/M60-blood-0.0.28-upgrade-community.md) (current v0.0.28 upgrade; [M42](../measurements/M42-blood-0.0.26-upgrade.md) previous), [06-rune-platform](../research/06-rune-platform.md) (fallback/donor only), [02-android-readers](../research/02-android-readers.md) (reader UX evidence), [04-sync-and-progress](../research/04-sync-and-progress.md).

**As-built status (2026-12-30):** the app is built and verified with **Blood v0.0.28** (upgraded 2026-12-30/M60; originally v0.0.19). The **shared `redspine_client` shell is the Android main shell** (Home/Library/Explore/More at phone, 72pt fold rail at 640–979, sidebar-style workbench where applicable; see [design 13](13-screen-catalog.md)) with online-only management screens and platform-adapted Read/Continue, app options, Unpair, and native media bridges. **Native Android keeps**: Pairing (unpaired/auth lost), Keystore token + HTTPS/CA, the native EPUB/PDF reader with offline reading, reading-progress outbox/sync, and the tiny Java `RedspineActivity` bridge for SAF/MediaStore/share. The server/shared client also provide `media_kind` + ordered `work_chapter` chapters, CBZ ingest/page serving, declarative JSON/HTML source plugins, and online infinite-scroll manga/webtoon and light-novel text chapter readers (designs 14–15); the native offline core reader remains EPUB/PDF. The earlier full native Catalog/Reading/Settings screens are retired. Dedicated barcode-scanner/Review-scans, a full local bsqlite catalog mirror, share-intent intake, offline source-chapter downloads and a separate Stats screen are **not implemented** in the current slice (see §5/§7/§11 notes); management browsing requires a connection, while downloaded books read/record offline. APK build/signing is scripted (`build-apk.sh`).

---

## 1. Role and shape

Redspine Reader is a **Blood-written Android app** using Blood's own UI stack (`pkg/ui` + `pkg/ui.android` + the C23/Vulkan/JNI NDK host). The server, shared core, reader, sync and app UI are all Blood. Rust/Rune are donor code for missing pieces and a gated fallback UI option only (ADR-006/014/016), not part of the baseline.

| Choice | Decision | Why / caveat |
|---|---|---|
| Language / UI | **Blood v0.0.28** (pinned) + **`pkg/ui`** retained GPU UI + **`ui.android`** surface driver + C23/Vulkan/JNI `NativeActivity` host + shared **`redspine_client`** shell | Project purpose is testing Blood; current code runs the shared client UI for app screens and native Blood UI for pairing/reader. Host is compiled with the NDK; APK build/signing is scripted and verified (S4 completed). |
| Android host | `pkg/ui/android/host/*.c` (native_activity, Vulkan renderer, JNI text, text atlas, bootstrap) + Blood `cdylib` entry + tiny Java `RedspineActivity extends NativeActivity` host bridge | The Java bridge has no UI; it only forwards SAF document-picker results, saves downloads to MediaStore Downloads and opens the share chooser/Browser. Build, signing and install are scripted (`build-apk.sh`). |
| Reader engine | **`redspine_android_core`** (`packages/android/core`): reflowable EPUB 2/3 subset + rasterized PDF pages; shared client chapter readers handle online Manga/Webtoons and light-novel text chapters | No Readium/WebView; Blood has no book engine. Owning layout gives exact canonical ranges for truthful progress (doc 04 §2.2). CBZ page serving runs on the server; CBR is unsupported. |
| EPUB parsing | `pkg/zip` + `pkg/xml` (tokens) + **`redspine-xhtml`** parser/CSS subset (Blood; port/build) | XHTML tree building/CSS is a registered gap (G-XHTML); spike S1. |
| PDF | `pkg/pdf` for page count/structure on the server + **PDFium via FFI** on Android (`chromium/8218`, `pdfium_shim.c`) | Implemented backend choice (S3 complete): page count/raster/outline/text search, fit/zoom/pan controls, Dim/Bright veil; PDF rotation/pinch zoom and text highlights/notes remain open. |
| Local data | Native reader state/outbox in app-private storage; **no full local catalog DB mirror** in the current slice | Management/catalog browsing is online-only through the shared client; downloaded books and reading progress/anchor data work offline. The original local bsqlite mirror plan is deferred. |
| Networking | `pkg/http` client + **native TLS egress layer via FFI** (BoringSSL/OpenSSL; Android system/user CA store) | `pkg/http/tls` is unaudited Blood TLS; production uses native TLS. Resumable downloads/uploads; no Rust/reqwest. |
| Token storage | Android Keystore through a thin JNI/Java shim or FFI-backed credential helper | No Blood Keystore API; platform shell gap; never plain prefs. |
| Background work | Android `JobScheduler` services in `RedspineActivity.java`: `RefreshJobService` (job 4204, periodic chapter refresh + private notifications with tap-through) and `OfflineDownloadJobService` (job 4206, persisted background chapter page downloads after process kill), both supporting Keystore token decrypt and custom `ca_file` | Uploads still run while the app process lives (resuming on return); background refresh and offline chapter transfers use minimal `JobService` wrappers with no WorkManager dependency. |
| Scanner | **Deferred / not implemented** — no camera barcode bridge or offline scan queue in the current slice | Original plan retained for a later add-book/capture phase; current add flow is shared Library Add with metadata lookup/manual fields; Android document upload uses the native SAF picker. |
| Blood UI text | `pkg/ui` text shaping/measurement/rendering; extend/port Rune/other text-layout ideas into `packages/reader` if public UI text primitives are insufficient | S1/S2 validate long-form text layout, pagination, selection and highlights. |
| Fallback | If S4 (or S1) proves Blood's Android/web UI cannot meet the bar, an explicit owner decision may keep Blood for server/core/reader and use **Rune** only for the UI shell (ADR-016) | No silent fallback; donor/fallback only. |

**Current identifiers:** package `dev.luis.redspine.app` (placeholder), pinned Blood version in `.blood-version`/`workspace.blood` (currently v0.0.28), Android compile/target SDK 35 and minSdk 28 (see `packages/android/artifacts/` and `build-apk.sh`).

---

## 2. Packages touching the app

**As-built package mapping (2026-12-27):** the workspace does not have separate `core/text/api/store/xhtml/reader/ui/cli` packages; their responsibilities live in `packages/server` (API, SQL, ingest/parsing, sync endpoints, jobs), `packages/sync-store` (op codec/replay/archive), `packages/client` (shared model/UI/theme), `packages/web` (wasm host) and `packages/android` (core reader/outbox, `abi.blood` host, C23/Vulkan/JNI host, vendored HTML parser, Java bridge). The table below preserves the original responsibility sketch:

| Blood package / folder | Responsibility | Notes |
|---|---|---|
| `core` | Domain types, UUIDv7 helpers, HLC, interval/mask algebra, coverage/frontier math, ReaderLocator, tracking state machine | Pure Blood, `caps: []`, property tests, native + wasm |
| `text` | `epub_text_v1` normalization/manifest/hash | Shared server ingest + reader; manifest verified on device before tracking |
| `api` | DTOs, error codes, sync op types, auth payloads, client contracts | Shared server/client; current `packages/client/src/model.blood` + server DTOs, no separate `packages/api` directory |
| `xhtml` | Tolerant XHTML + CSS-subset parser → flow tree with canonical ranges | Built/ported in Blood; gap G-XHTML; fuzz/corpus tests |
| `reader` | EPUB layout/pagination with Blood UI text primitives, page index, selection/hit-testing/highlight geometry, PDF page model, `PageRasterizer` trait, bounded caches | No webview; pure parts testable headlessly with `pkg/ui` headless hosts |
| `ui` | Shared Blood UI theme, tokens, formatting, book card, progress strip, forms, sheets, dialogs, empty/error states | Shared with `web` admin; `ui.kit` where suitable |
| `android` | `ui.android` entry (cdylib), navigation/state, library/detail/reader/scan/import/acquire/stats/settings views, local bsqlite mirror, sync engine, API client, platform bridge declarations | Blood-only app logic; Android entry crate |
| `ffi` | Native boundaries: TLS egress, KDF/token helpers, PDFium wrapper, Android platform bridges | Only package allowed FFI with root grants; gap register + ABI tests |
| `android/` (non-Blood host) | C23/Vulkan/JNI host from `pkg/ui/android/host`, APK manifest/resources, minimal JNI/Java shims for OS APIs lacking an NDK path | No app screens in Java/Kotlin; `RedspineActivity.java` is the minimal Activity-result/MediaStore/share host bridge |

**Dependency rule:** `core`, `text`, `xhtml` are pure; `reader` and `ui` do not touch SQL/sockets; UI never does file/DB/network I/O on the frame/UI thread; results land via `ui.inbox`/`Cmd`s/tasks.

---

## 3. Local storage and offline model

> **As-built status (2026-12-27):** the full local bsqlite catalog mirror, offline local search and pending-scan tables described in §3.1–§3.2 are **not implemented** in the current Android slice. Shared catalog/management screens are online-only; native pairing/reader, downloaded/opened book files, reading progress/annotations and the outbox/sync work offline. Treat §3 as the target offline architecture, not current behavior.

### 3.1 Local bsqlite mirror (target / deferred)

- Local SQLite file (`app files/redspine.db`) via `sql.sqlite.Open` with WAL, **`synchronous=FULL`** on the writer, `foreign_keys=ON`, `busy_ms=5000`, `readers=0` or 1 (phone is single-writer/single-reader mostly), `scratch` in app cache, explicit wall clock.
- Tables mirror server shapes where practical: `works`, `editions`, `copies`, `assets` (coord fields + manifest), `contributors`/credits, `series`, `identifiers`, `genres`/`work_genres`, `tags`/`work_tags`, `collections`/`collection_items`, image refs, `work_card` projections; personal: `reading_state`, `reading_position` (all known devices), `asset_progress`, `read_interval`, `annotations` (+ conflict copies), `reading_sessions`; sync: `pending_ops`, `sync_meta` (`device_id`, `ops_cursor`, `catalog_cursor`, `min_retained_seq`, `genres_revision`, `log_epoch`, timestamps, `needs_snapshot`), `pending_scans`, `local_uploads`; local-only: UI state, reader prefs, layout cache (bounded), download queue.
- **Apply rules:** snapshot/ops/catalog page each apply in one bsqlite transaction, cursor advances in the same transaction. Snapshot install replaces server-mirror tables then reapplies pending outbox ops to the local view (outbox never cleared by snapshot). Pulled ops apply merge semantics locally (evidence union, HLC mask comparison, per-field LWW, session UUID dedupe, collection registers); catalog upserts replace by `revision`, deletes remove rows. Local derived read state must equal the server's computation after a completed sync; otherwise a bug with redacted diagnostic export.
- **Migrations:** numbered SQL migrations embedded in `store`/`android` packages, applied in a transaction; fixture DB migration tests + bsqlite ACID harness on desktop; never discard pending ops/scans without exporting first.
- **SQL subset:** avoid recursive CTE, RIGHT/FULL/NATURAL joins, GLOB/REGEXP/MATCH, custom collations, other virtual tables, UTF-16, general correlated subqueries, virtual columns. Local search uses FTS5 external-content `unicode61` + Blood-side ranking (G-FTS-RANK), with simple `LIKE`/identifier-index fallback for ISBN/short queries.

### 3.2 Files and caches (current behavior)

- Current Android stores opened/downloaded reading files in app-private storage and exposes native reader/outbox state; shared Download saves to MediaStore Downloads and Share uses the chooser. The original local mirror/cache schema (`files/library/...`, local pending_scans, local_uploads) is target architecture; verify exact native storage paths in `packages/android/core` before relying on them.
- Resumable downloads via `HEAD` ETag + `Range` (Blood `pkg/http` handler support built as needed); ETag change restarts.
- Covers/images decoded through `pkg/image` (PNG/JPEG/GIF/WebP/BMP/QOI/PPM) with pixel/byte caps and a bounded cache; layout/chapter caches bounded by bytes/entries; evict on memory pressure/background (platform callback).
- Removing a download deletes only local file; progress/annotations remain. No automatic eviction in v1; Settings shows storage.
- Shared/opened imports are copied to app cache via the platform bridge, hashed, uploaded; cache copies removed after completion.

### 3.3 Snapshot and delta

1. **Pair/login** → `GET /sync/snapshot` (compressed by server/proxy) → install catalog + personal baseline in one transaction; store `ops_cursor`, `catalog_cursor`, `min_retained_seq`, `log_epoch`; then start pulls.
2. **Reconcile:** push outbox (≤500 ops / ≤1 MiB per batch) → pull `GET /sync/ops?after=<ops_cursor>` until caught up → pull `GET /sync/catalog?after=<catalog_cursor>` until caught up; fetch `GET /genres` when `genres_revision` changes. Each page transactionally advances its cursor.
3. **Recovery:** `410 cursor_expired` on pull or `409 epoch_mismatch` on push → snapshot (keep outbox/pending scans), reapply outbox locally, push again, continue.
4. **Optimistic writes:** local reading action updates local state + appends `pending_ops` in one transaction; UI never waits for network. Echoed/pulled copies are idempotent (union/LWW/UUIDs).

All file, DB, and network work runs on worker tasks (not the UI frame); results land as state/messages via `ui.inbox`/`Cmds`/channels.

---

## 4. Sync engine

- **Triggers:** app foreground/resume, connectivity regained (Android connectivity callback via host bridge), after personal mutations with short debounce (~2 s [target] while active), reader page flush, manual Sync now. Background sync while the app is closed is not v1; sync resumes on next open, uploads/downloads resume from recorded offsets; a minimal platform scheduler is a later gap.
- **Order:** push outbox → pull personal ops → pull catalog. Reading data is pushed even if pull fails. Snapshot only when no cursor or on 410/epoch mismatch.
- **Outbox:** doc 04 §6.2 op types (`position.update`, `read.evidence`, `read.mask`, `annotation.create|patch|delete`, `reading_state.patch`, `collection.upsert|delete|item.set`, `session.record`); `op_id` assigned at enqueue, payload immutable.
- **Coalescing:** only qualified evidence ranges are coalesced in memory before enqueueing: adjacent/overlapping `read.evidence` ranges with the same asset/source/session merge (cap ~200 ranges/op); gaps never bridge. Other ops never coalesced.
- **Flush points:** qualified page evidence flushed on leaving the page, pause/background, and at least every 2 s while pending; positions sent when navigation settles; annotation/reading-state edits enqueue after local commit.
- **Retries/clock:** network/5xx/429 → backoff + `Retry-After` (retry on next trigger/timer while active); 401 → stop, mark needs re-pair, keep outbox; `409 epoch_mismatch` → snapshot + re-push; `413 batch_too_large` → split; retryable `clock_out_of_range` → reset HLC physical from `server_time`, regenerate HLCs for unsent ops; permanent per-op rejection → dead-letter + diagnostic + non-blocking notice. `accepted`/`duplicates` clear the outbox row. Advance HLC on every `server_hlc`; capture local timezone offsets for sessions.
- **Sessions:** UUID per reader-active period; `active_ms` accrues only while reader content is visible and foreground; emit `session.record` at end or every 10 minutes as a fresh chunk UUID; server flags impossible durations (doc 04 §5.5).
- **Diagnostics:** Settings → Sync shows `log_epoch`, cursors, `min_retained_seq`, pending/dead-letter counts, last push/pull, clock-skew estimate, download status, redacted export.

---

## 5. UI: Blood `pkg/ui` on Android

- The app is a `pkg/ui` application (`ui.App<Msg>`/`Window`/`ui.Scene` + `ui.android.Surface` via `AndroidApp.h` ABI; no Java/Kotlin UI screens). State lives in one app model with pure selectors/memos; `ui.VList`/virtual rows for long lists; theme tokens/components from `packages/ui` shared with WebView.
- **Layout/shell:** edge-to-edge, safe area/insets, soft keyboard inset (host toggles keyboard), scroll/fling/touch from `ui` input events; Android Back mapped to closing sheets/pages first; configuration/rotation and background/resume handled by the C23 `ANativeActivity` host (state/snapshot round-trip). Exact lifecycle/insets/IME behavior is validated in S4.
- **Screens:**
  - **Shared client shell (current main UI):** the Android app shows the shared `redspine_client` screens documented in [design 13](13-screen-catalog.md): Boot/session handling, Home, Library (+ fold split inspector when wide), Explore, Imports, Activity, Devices, Options, acquisition sheets, and Book Detail (About/Reading/Copies/Metadata). Online management uses the same API as Web; platform detection adapts Read/Continue reader handoff, WorkDetail Read/Download/Share, Unpair, and an Android-only Options app panel (reader appearance, update check + in-app APK download/install, Unpair, device info). The shared shell also hosts Sources browsing, chapter lists and the online manga/webtoon/light-novel chapter readers (design 14). The native SAF picker/upload/cancel, cover upload, MediaStore download/save and outbound share chooser bridges are wired through shared client actions.
  - **Native Pairing:** shown before the shared shell when unpaired/auth lost; vector emblem/tagline, Server URL, 8-char single-use code, Device name, Pair device, inline errors, help steps and version footer.
  - **Native Reader:** §6 (EPUB and PDF). Offline reading and the reading-progress outbox/sync remain native; returning to the shared shell refreshes overview.
  - **Original native screens retired/deferred:** the early native Catalog/Reading/Settings screens are retired in favor of the shared shell; a dedicated local-mirror Library/Search, offline scan queue, and standalone Stats/heatmap screen are not part of the current slice. Home/reading overview counts, activity bars and Work Detail Reading cover the current read-state views.
  - **Imports / Acquire:** handled by the shared Imports, acquisition request sheet, and Explore/Library request actions (see design 13 §3.5–3.6); no separate native Stats/Settings screens remain besides the app options panel inside shared Options.
- **Accessibility (gap):** `pkg/ui` has accessibility diffing and some platform bridges; Android `NativeActivity` host TalkBack integration is not documented as built-in — S4/S7 must validate and, if missing, build/port Android `AccessibilityNodeProvider`/semantics in the host or use JNI helpers. Every control gets labels/roles/states; reader custom actions (next/previous page); progress strips have textual descriptions; 200% font/display scale, contrast, reduced motion, focus order; written TalkBack script before v1.

---

## 6. Blood-native reader (`redspine_android_core`, as built)

### 6.1 Why Blood-native

- No Readium/WebView path is available or wanted; the project tests Blood, so the reader is a Blood package using `pkg/ui` text/rendering plus our layout. Blood owns the canonical ranges, so progress truth, highlight anchors and in-book search share one coordinate model (doc 04 §2.2).
- What Blood does not give us for free (and we must build/port): a tolerant XHTML + CSS flow parser, long-form pagination/justification/selection/highlight layout on top of `pkg/ui` text primitives, and PDF rasterization. These are the reader spikes S1–S3.

### 6.2 Supported formats and EPUB style subset (v1)

**Reflowable EPUB 2/3**:
- Container/OPF/spine/manifest (`pkg/zip` + `redspine-xhtml`), NCX + EPUB 3 nav TOC, metadata extraction, cover, `linear="no"` parsed but not linear; DRM-protected EPUB rejected at ingest/app open with a clear message.
- XHTML structure: `body`, `section`/`div`/`article` blocks, `p`–`h1`–`h6`, `em`/`i`, `strong`/`b`, `u`/`s`, `sub`/`sup`, `span`, `br`, `hr`, `blockquote`, `ul`/`ol`/`li`, `pre`/`code`, `a` (internal/external/footnote), local `img`, simple `table`/`tr`/`td`/`th`, `ruby` fallback. Unknown inline elements flatten; unknown blocks become generic blocks.
- CSS subset: font family/size/weight/style, colour, limited background, text alignment, line-height, margins/padding, text-indent, list style/indent, basic borders, image width/max-width/height, `page-break-*`/`break-*`, `display:none` (hidden elements stay in canonical model but aren't laid out visible). Ignored with documented fallback: floats, absolute/fixed positioning, transforms, animations, multi-column, grid/flex page layout, generated content, remote fonts. User theme/typography overrides win where appropriate.
- **No scripts, no remote resources, no iframes/forms/audio/video** in v1; remote images blocked with placeholder; unsupported items ignored safely, never executed.

**Not in v1 native core:** fixed-layout EPUB, CBR/comics archives, MOBI/AZW3, PDF reflow/annotations/TTS. **CBZ and web novels/manga:** CBZ ingest (`ComicInfo.xml`, natural page order), `media_kind` + `work_chapter` chapters and online manga/webtoon/light-novel chapter reading are implemented in the server/shared client (designs 14–15); CBR remains unsupported, and offline source-chapter downloads/paged RTL/LTR mode remain open. **PDF current implementation:** page-faithful PDFium-rasterized pages with fit/zoom (+/- controls)/pan, outline/TOC and text search, page slider, Dim/Bright veil and page-exact progress/bookmarks; **still open** are rotation/pinch zoom and PDF text selection/highlights/notes/TTS.

### 6.3 Layout and rendering pipeline

1. **Open (worker task):** parse EPUB via `pkg/zip` + `redspine-xhtml`; verify per-spine weights/hashes against the server manifest with shared `text` package; parse first spine item(s) + CSS subset into style/flow trees; land `OpenBook` state via the UI inbox.
2. **Flow tree:** blocks + inline runs with resolved style, link targets, image refs, canonical global ranges; image-only spine items get the synthetic unit.
3. **Layout:** use `pkg/ui` text shaping/metrics/line-breaking primitives (or extend `packages/reader` with ported Rune-text/Parley-style logic if UI's public text API is too widget-oriented) at current width/style; measure images (`pkg/image` decode off-thread, cached); split flow into pages (paginated) or rows (scroll). Page/row index stores per-run canonical `[start,end)` + geometry; simple heading/keep and forced-break rules.
4. **Paint:** draw current page/visible rows via `pkg/ui` elements/canvas with theme colours, highlights, selection, link hit areas; page turns swap page index; reduced-motion respected.
5. **Caches:** bounded LRU of laid-out chapters/pages keyed by asset hash + style hash + viewport/font metrics; image cache bounded by bytes; evict on memory pressure/background. Layout invalidation on font/theme metrics/margins/orientation/mode re-runs step 3 from the flow tree.
6. **Performance targets:** parse/layout off the UI/frame thread; first page visible ≤ 300 ms [target] after opening a typical chapter; page turn ≤ 16 ms [target] for laid-out pages; measured in S1/S7.

### 6.4 Reader chrome and controls (current)

- **Floating HUD:** center tap toggles translucent top/bottom HUD overlays over the reading canvas; no permanent top/bottom chrome. Back returns to shared shell (Library), title/authors, `Marks N` toggle and `Aa` display sheet are in the HUD.
- **Progress/navigation:** progress label + 11-segment scrubber (10% jump segments; drag/release jumps), `Prev/Next` shown in Pages mode, tools `Contents / Search / Highlight / Bookmark` laid out as a 2×2 grid below 380pt width and a row otherwise. All page turns/jumps use position + zero evidence except dwell-qualified visibility.
- **Display sheet:** five reading themes **Dark / Sepia / Paper / OLED / Warm**, typeface **Serif / Sans / Mono**, font size, line spacing, margins and paragraph gap steppers, Scroll/Pages flow, and **1/2 columns** when `vw >= 640 && !continuous` (two-column spreads use a 44pt center hinge gutter). Current reader does not expose custom color pickers, alignment/hyphenation/publisher-style toggles, or an in-reader brightness slider beyond the PDF dim veil.
- **TOC/bookmarks/search/highlights:** nav/NCX TOC; bookmark current locator with list jump/delete; EPUB in-book search over normalized text plus **PDF text-layer search** (scanned-page fallback message) with results/excerpts and jump; highlights/notes list with delete; EPUB highlight mode supports selection controls, optional note, Save highlight/Cancel. Highlight/annotation conflict rows are kept per doc 04.
- **Native Back stack:** highlight mode → display sheet → marks sheet → search sheet → TOC → HUD chrome → shared shell (refresh overview on return). Android system Back is handled natively inside the reader and by `Model.handle_back` in the shared shell.
- **PDF controls:** fit/zoom (+/-) controls, pan above 100% zoom, page progress/scrubber, outline/TOC and text search, Dim/Bright veil, page-exact progress. Pinch zoom and rotation are still open; PDF text selection/highlights/notes/TTS are not implemented.
- **Manga/Webtoon and light-novel chapters:** online chapter reading uses the shared client's infinite-scroll image reader and text chapter reader (fullscreen HUD, center-tap controls, cached server image proxy, pinch/double-tap zoom bridge); CBZ books are served page-by-page by the server. Embedded EPUB/Light-Novel illustrations open in a full-screen tap-to-zoom lightbox (`50–400%` zoom/pan, Back/Escape close, pinch/double-tap-drag bridge, on-demand 1024px hi-res decode). Seamless next-chapter auto-append is implemented in the shared reader; offline chapter downloads and paged RTL/LTR manga mode remain open (design 15).
- **Unsupported/DRM/error books:** opening explains unsupported/DRM failure with a clear state and back action; never crashes. TTS, dictionaries, translation, fixed-layout EPUB and CBR remain unsupported. CBZ is supported via the server ingest/shared chapter reader rather than the native EPUB/PDF core.

### 6.5 Tracking controller (current: `redspine_android_core`)

`TrackingController` lives in `packages/android/core` (`redspine_android_core`) and implements doc 04 §4 with these as-built details:

1. **Inputs:** reader visible (foreground, unobscured), page/row layout index (canonical ranges of visible runs), settled position + `page_turn`/`jump` reason, layout-changed, flush requests.
2. **Exposure:** accumulate visible time per canonical unit while visible; qualify at `PAGE_DWELL_NS = 2_000_000_000` (**2000 ms fixed in the current reader**; the 1000 ms default and 500 ms/1 s/2 s advanced setting remain design targets). Backgrounding, screen-off, dialogs, page change or layout change ends accumulation; reflow starts unqualified. Scroll uses periodic exposure sampling; fast flings do not qualify.
3. **Emit:** qualified-but-unflushed units become one `read.evidence` op (`source=page_view`, ranges, session ID, layout fingerprint) on page leave/hide/flush (at least every 2 s while pending [target]). Settled navigation emits `position.update` with reason; jumps add position and zero evidence until the destination dwells. Foldable 2-column spreads step two pages and emit ranges for both visible pages.
4. **Local state:** native reader state/outbox persist locally and sync through the shared API; offline progress/annotations survive and retry via the outbox. No automatic `finished`; only derived `suggested_finish` may suggest confirmation.
5. **Mismatch:** text-model manifest or PDF page-count mismatch disables evidence for that asset with a diagnostic + notice; reading/display works; never guess.

Tests: Android core tests include reader tracking/spread/PDF suites, server sync live suite and client model tests cover sync/outlier paths; convergence/outbox crash matrices and golden vectors remain part of the verification gate. Run `scripts/verify-m2.sh` and see [DEVELOPMENT](../DEVELOPMENT.md) for current verification rather than relying on stale per-doc counts.

### 6.6 Selection, highlights and notes (EPUB, implemented)

- Selection uses the current page/row layout: pointer down starts a run/code-point offset, drag extends, long-press selects word/sentence; selection controls/highlight mode are Blood UI/canvas with optional note entry and Save highlight/Cancel.
- Highlights split styled runs at canonical boundaries and paint backgrounds/underlines; multi-page highlights resolve by canonical range on paint. Notes attach to the same range/locator; the marks sheet lists bookmarks/highlights with jump/delete; Copy uses the host clipboard bridge.
- Canonical ranges refer to immutable asset text, so no quote re-matching is needed; quote/context are stored for export/readability. Cross-page selection/note edit is a known open test-discovered gap; performance/CJK/RTL targets are tracked in measurements/evidence rather than claimed as complete.

### 6.7 PDF page pipeline (PDFium implemented)

- **Chosen backend:** PDFium via Blood FFI (prebuilt `chromium/8218`; `packages/android/pdfium_shim.c`), exposing page count, rasterized RGBA page rendering, outline/TOC extraction and text-layer search. The original S3 comparison with Android `PdfRenderer` JNI or a pure port is historical.
- Render off the UI thread; bounded page cache under a configured RGBA ceiling; display via the Blood UI image/Vulkan pass; gestures/cached fit/zoom/pan through Blood UI. Page turns update position/coverage after dwell; page count is validated against `coord_total` before enabling evidence.
- **Current PDF features:** dynamic fit, zoom +/- controls, pan above 100%, page slider/Prev-Next, outline/TOC, text search with scanned-page fallback message, Dim/Bright veil, page-exact progress. **Open:** pinch zoom, rotation, PDF text selection/highlights/notes, TTS. Current PDF limits/failures are covered by Android core tests/live evidence.

---

## 7. Fast add: scanner, imports and share

### 7.1 ISBN scanner (original design — currently deferred, not implemented)

- Blood UI opens Add → Scan; a **platform scanner bridge** (minimal C/JNI service, or vetted native barcode library) provides CameraX/NDK camera preview + EAN-13 decoding with continuous mode, 2 s duplicate debounce, torch toggle, haptic/beep, Cancel, returning ISBN strings to Blood. All queue/review UI in Blood. No Play Services dependency preferred; if a vetted decoder is wrapped, record it in the gap register.
- Blood controller normalizes ISBNs (ISBN-10/13, check digits, 10→13 matching), checks local bsqlite identifier index instantly, shows "Already in your library — N copies" with Add another copy (local pending scan) or Skip. Unknown scans queue as `pending_scans` offline or resolve online via `POST /scans/resolve`.
- Outcomes map to doc 07 §5: `created` saved quietly; `copy_added` saved; `already_owned` → Review scans (Add copy / Different edition / Skip), never auto-creates a copy; `ambiguous` candidate picker; `not_found` manual title/author or explicit ISBN-only; `invalid_isbn` re-enter; provider failure keeps pending. Batches ≤50 on reconnect; `scan_id` idempotent 24 h+.
- Camera permission requested by the platform bridge; denial leaves manual ISBN entry. Camera not held open outside scan flow.

### 7.2 Import, share and open-with (current slice)

- **Implemented:** shared Imports `Upload file` uses the native SAF document picker (`RedspineActivity` Java bridge), chunked upload with visible progress/Cancel, EPUB/PDF/CBZ analysis, staged review, auto-approve toggle, and shared Book Detail asset Download → MediaStore Downloads + outbound Share chooser. Cover files use the native picker/upload bridge. Inbound `ACTION_SEND`/`ACTION_VIEW` share-intent intake and background upload resumption remain deferred from the original design.
- **File picker:** platform SAF bridge (JNI/Java) returning URI/fd/name/size to Blood; shared client streams chunks through the host bridge.
- **Upload:** create session → contiguous chunks from worker task with UI progress → complete → server returns approved / needs-review / duplicate. Resumable from recorded offset after interruption/app return; cancel removes local part + server session.
- **Auto-approve:** only when server says embedded metadata is complete, no duplicate/conflict, and user kept preference; otherwise Imports → Review (proposed metadata, candidates, choose existing/new, approve/reject). Share flow deep-links to import/book.
- Uploads run while app process lives; leaving/resuming resumes. No WorkManager/background upload v1.

---

## 8. Security, privacy and data ownership

- No analytics/crash reporting/ads/third-party telemetry. Network calls only to configured server; provider keys stay server-side.
- **Transport:** HTTPS with **native TLS egress (OpenSSL via FFI)** loading Android system/configured CA; cleartext HTTP is development/loopback only and production requires HTTPS (no silent downgrade). The shared Devices screen displays pairing code + server URL for manual entry in native Pairing; QR/fingerprint display is not rendered in the current UI.
- **Token storage:** Android Keystore-backed key via minimal JNI shim/FFI; token never in plain prefs/logs/backups (Auto Backup exclusion for app secrets/prefs); re-pair if Keystore data can't decrypt after restore.
- App-private storage for downloads/cache/DB; exported components only where Android requires (launcher, share/view filters) with strict MIME/type filtering; validate all incoming intents/fds.
- Deleting app removes local data; server untouched. Removing download never deletes server data; "Delete everywhere" explicit owner confirmation. Screenshot blocking in reader not v1 unless host exposes a supported flag.
- Reading data stays on user's server/device; export/delete flows mirrored from server settings.

---

## 9. Testing, quality and performance

| Area | Tests |
|---|---|
| Pure Blood logic | Interval/mask algebra, coverage metrics, exposure qualification, HLC, ISBN normalization, ReaderLocator mapping — `blood test` inline/property tests with shrinking + shared golden vectors (`contracts/reading/`); `@budget` on hot paths. |
| `xhtml`/`reader` | EPUB parsing/style-subset corpus; pagination determinism; canonical range mapping; reflow equivalence across ≥6 layouts; CJK/RTL/combining marks/emoji; image-only spine; malformed/unsupported/DRM files; bounded caches; headless UI host tests. |
| Local DB/sync | bsqlite schema/migration tests; snapshot/ops/catalog apply transactions; outbox crash matrix; convergence with two simulated clients; 401/409/410/413/timeout paths; HLC clock fuzz. |
| Blood UI | Headless `ui.FakeShell`/`Window.headless`/`OutlineText` + element/tree/outline assertions + scripted pointer/key input for key screens; web wasm browser tests for shared components/WebView; Android emulator/device screenshots/trees where host supports debug capture. |
| Android platform | Emulator/device tests for C23 host lifecycle/rotation/insets/Back, IME/text fields, SAF, Keystore shim, scanner bridge (synthetic codes/test images), share intent bridge, optional PDF bridge; permission denial paths. |
| Reader device tests | 10-book EPUB corpus + PDFs: open/TOC/search jump/next/prev/scrubber/link/footnote/back, font/theme/rotation/scroll switching, process death, low memory; golden emitted evidence/positions. PDF zoom/pan/scroll/page restore/memory. |
| Performance | Cold start → library first frame, reader open, chapter layout, page turn jank, memory on large EPUB/PDF, APK size; `blood bench`/`profile`, Android perf tools; `docs/measurements/`. |
| Accessibility | TalkBack script, font/display scale, contrast, focus order, reduced motion; manual device sign-off (Android a11y bridge may need building/porting — S4/S7). |
| Security/build | No secrets in logs/backups/exports; TLS failure/fingerprint paths; release APK not debuggable; dependency/gap-register review; pinned compiler + `package.lock`; `blood check`/`lint` clean. |

**Quality gates (current):** `blood check` + `blood test` suites green; Web wasm builds; Android core tests and APK build/install pass; shared Web real smoke/phone evidence pass; no open P0/P1 crash/data-loss bug; budgets measured or explicitly flagged. (`blood lint` warnings are tracked, not blocking; older scanner/share-intent instrumented tests do not exist until those features land.)

---

## 10. Spikes before committing to v1 (M1)

Each spike writes `docs/measurements/M1-<id>.md` with numbers and go/no-go.

| # | Spike | Pass criterion | If it fails |
|---|---|---|---|
| S4 (run first) | **Blood Android host + platform bridges**: compile `pkg/ui/android` C23/Vulkan/JNI host with NDK + Blood cdylib; package/sign/install minimal NativeActivity APK; lifecycle/rotation/insets/Back, IME/text field, touch scroll, text rendering, clipboard, perf, a11y inspection; minimal C/JNI or Java shim for Keystore/SAF/share/scanner hooks | APK installs and runs on reference Android device/emulator; 60 fps basic scroll [target]; text input/IME and lifecycle works; touch targets usable; native host size/perf recorded; gaps list with concrete build/port plans; no app screens in Java/Kotlin. | Build/fix the missing host pieces in `android/` + Blood (preferred; file upstream issues). If Blood UI Android is irrecoverable within the timebox, present measured options to owner; Rune UI fallback only by explicit decision (ADR-016), with Blood server/core/reader retained. |
| S1 | **Blood-native EPUB flow renderer + canonical tracking** on a 10-book reflowable corpus (jump/TOC/search/link/backward, font/rotation/scroll changes, process death, large chapter, images/table) using `redspine-xhtml` + `pkg/ui` text | Golden invariants pass (jump to 90% adds zero evidence until dwell; reflow adds none; same passage under ≥6 layouts gives identical covered code points; sequential reading has no holes); no visual corruption on corpus's supported styles; first page ≤300 ms [target] after open; page turn ≤16 ms [target]; memory bounded. | Narrow supported-style contract (defer tables/ruby/advanced CSS), optimize/port text layout from Rune-text/Parley ideas, or revisit format scope with owner. No Kotlin/Rust WebView reader. |
| S2 | **Selection, highlights and notes** over Blood-laid-out text | Exact canonical ranges for word/line/cross-page/cross-paragraph/CJK/emoji selections; no off-by-one; smooth drag/selection handles; highlights stay on same text across font/theme/rotation/pagination; conflict-copy UI; 60 fps drag [target]. | Simplify v1 selection (word/sentence/paragraph-level) or improve hit-testing; highlights don't ship until exact mapping passes. |
| S3 | **PDF rasterization**: PDFium via FFI vs platform `PdfRenderer` JNI bridge on 20+ real PDFs (textbook, scanned, two-column, CJK/RTL, 100 MB+, 500+ pages) | One backend chosen; agreed max PDF opens without OOM; acceptable open/page-turn latency; zoom/pan/rotation/scroll/cutouts correct; page count matches server `coord_total`; encrypted PDFs rejected gracefully; APK size impact measured. | Lower documented PDF limits, use the other backend, or defer PDF to v1.1; EPUB work continues. |
| S5 | **Blood WebView** (`pkg/ui` web): build wasm + JS host, serve at `/view`; login cookie + CSRF; browser matrix; startup/size; keyboard focus/ARIA; static CSP (`wasm-unsafe-eval`) | Admin loads and logs in in supported desktop browsers; CSP passes; first interactive ≤2.5 s LAN warm [target]; bundle sizes recorded; keyboard navigation and labels usable. | Fallback to Blood `pkg/http` server-rendered HTML + minimal JS (still Blood-first); keep Blood Web as experimental admin path. |
| S6 | **Sync convergence** with two devices and different layouts | Derived read set/coverage/frontier identical; per-device positions preserved; conflict copies preserved; no lost ops after kill/restart, 410 snapshot or epoch change. | Fix protocol/client; sync doesn't ship until green. |
| S7 | **Performance and accessibility** soak: library scroll, reader open/layout/page turn, stats, scanner/import; TalkBack script; large font/display settings; low memory | Budgets measured; no crash/OOM over 30-minute reading session; TalkBack script passes (after building missing Android a11y bridge if needed); reduced motion respected. | Fix highest-value measured problem, re-run; document unmet budget with cause/plan. |

---

## 11. Android roadmap slice (detail in doc 08)

1. **M1 spikes:** S4 first (Blood Android host/APK + platform gaps), then S1–S3, S5; build `xhtml` parser and reader prototype; decide go/no-go paths with owner.
2. **M2 server foundation in Blood:** bsqlite schema/FTS5 + pkg/http API + auth; WebView login/basic catalog if S5 passes.
3. **M3 core client + sync + reader:** pairing/login, local bsqlite mirror, snapshot/outbox/sync, library/detail, reader chrome/settings, selection/highlights via S2, offline downloads, stats; S6/S7 first pass.
4. **M4 capture/metadata UI:** scanner bridge + pending scans/review, share/import bridge, SAF upload, imports review, metadata edit/conflicts, collections, Calibre status.
5. **M5 acquisition UI:** search/request/queue/staged import review.
6. **M6 polish:** accessibility sign-off, performance tuning, release APK signing/packaging, docs/versions/gap register, soak tests.

> This M1–M6 list is the original Android roadmap slice kept for ordering history; current Done/TODO status for manga/source readers, hardening and remaining Android gaps lives in [design 15](15-unified-roadmap.md).