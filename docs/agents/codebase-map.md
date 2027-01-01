# Redspine Codebase Map (Agent Onboarding Guide)

Last updated: **2027-01-01** (Blood **v0.0.30**, migration **24**, M63–M70: upgrade + adoption/parity + upstream Web host + testing/CI + Hitomi parity/reader crops + image pipeline + first-party HTML/cache simplification).

Use this guide alongside [`blood-reference.md`](blood-reference.md) and [`AGENTS.md`](../../AGENTS.md) to navigate the repository quickly without scanning multi-thousand-line files.

---

## 1. Workspace & Package Architecture

All Blood packages live in one root workspace ([`workspace.blood`](../../workspace.blood)).

```text
                    ┌──────────────────────────────────────────┐
                    │       packages/client (redspine_client)  │
                    │   Pure Blood shared model + UI + theme   │
                    │   (zero platform/network/FS imports)     │
                    └───────────────┬──────────┬───────────────┘
                                    │          │
                   ┌────────────────┘          └────────────────┐
                   ▼                                            ▼
    ┌──────────────────────────┐                 ┌──────────────────────────────┐
    │ packages/web (wasm32)    │                 │ packages/android (arm64-v8a) │
    │ ui.web + web/{host,abi,  │                 │ abi.blood + core/ + C/JNI +  │
    │ bridge,render,window}.js │                 │ RedspineActivity.java (no UI)│
    └──────────────┬───────────┘                 └──────────────┬───────────────┘
                   │ HTTP/JSON + Cookie/CSRF                    │ HTTPS + Bearer token
                   └──────────────────────┬─────────────────────┘
                                          ▼
                    ┌──────────────────────────────────────────┐
                    │       packages/server (redspine_server)  │
                    │   pkg/http + bsqlite + Landlock workers  │
                    └──┬────────────┬────────────┬────────────┬┘
                       │            │            │            │
                       ▼            ▼            ▼            ▼
             packages/store     sync-store     egress     metadata + epub
             (migrations 1–24) (+ sync-engine) (OpenSSL)  (OL/GB/HC + EPUB; shared with Android)
```

> **Note on `spikes/`:** All four former spike libraries (`spike_store`, `spike_sync`, `spike_reader`, `spike_pdf`) have been promoted into first-class packages (`packages/store`, `packages/sync-engine`, `packages/epub`, `packages/pdf-probe`). Production code under `packages/` has **zero** compile dependencies on `spikes/`; `spikes/` is kept solely as historical M1 evidence.

---

## 2. Module Map by Package

### `packages/client/src/` (`redspine_client` — shared Web & Android UI/model)

All model files share `namespace redspine_client.model`; all UI files share `namespace redspine_client.ui`.

| File | Responsibility |
|---|---|
| `model.blood` | Core enums (`Screen`, `Platform`, `Await`), `Outbox` (64-item FIFO queue), DTO structs, and `struct Model` (with nested domain slices for notices, upload and offline/storage state) |
| `model_state.blood` | Domain state slices (`NoticesState`, `UploadState`, `OfflineState`, `AuthState`, `ReaderPrefsState`, `OptionsState`) extracted from the flat Model |
| `model_offline.blood` | `OfflineDownload`, download queue/retry/pause/delete/range-delete, offline manifest JSON/list serializer and shared page/manifest helpers |
| `model_jobs.blood` | Shared background refresh/offline job settings, interval override/clamp, quiet hours, gating, notification and updates parsing (`model_jobs_tests.blood`) |
| `model_wire.blood` | Typed `@derive(std.Json)` wire DTOs + conversions for catalog/works/detail/chapters/reading/sources with tolerant dynamic fallbacks |
| `model_parsers.blood` | URL/JSON encoders, query builders, JSON response parsers, `builtin_source_templates()`, and pure display helpers |
| `model_reader.blood` | Chapter CRUD/filter/sort, shared chapter reader state machine (vertical/paged/spread/zoom/pan/progress), physical read status |
| `model_actions.blood` | Boot/session/auth, options/tracker/privacy/app-lock, notices, and shortcuts |
| `model_sources.blood` | Source plugin CRUD, `SourceBrowse` feeds/filters, and source/reader actions |
| `model_catalog.blood` | Catalog filtering, libraries/shelves, imports, work detail actions, updates/history |
| `model_workbench.blood` | Desktop workbench (view mode, bulk selection, inspector, command palette) and response helpers |
| `model_responses.blood` | `Model.handle_back` and HTTP response dispatch (`Model.on_response`) |
| `ui.blood` | External image slot constants (`READER_SLOT_BASE/WINDOW`, `candidate_cover_slot`), `enum Msg`, `draw()`, `on()`, `covers_payload()`, and `begin_memo`/`end_memo` chrome regions (desktop nav, mobile topbar/bottom nav, fold rail) with explicit dependency stamps |
| `ui_components.blood` | Formatters, Obsidian & Crimson style builders, badges, progress bars, cover cards, chrome/nav helpers |
| `ui_work_catalog.blood` | Work chapters/metadata/tabs/action-bar/shelves/request panels + catalog toolbar/filters/strips |
| `ui_sources_options.blood` | `SourceBrowse` screen, source series detail, source filters, and Options panels (reader/storage/privacy/app/sources) |
| `ui_sheets.blood` | `ui_overlay_sheet`, confirm sheets, filter/manage/quick-actions/More sheets, command palette, notice rail, desktop table/inspector |
| `ui_screens.blood` | Primary screens: Explore, Home dashboard, Library catalog, History, Updates, and Work Detail (plus personal/tracker panels) |
| `ui_reader.blood` | Shared manga, webtoon, and light-novel chapter reader screen and fullscreen overlay HUD |
| `theme.blood` | Obsidian & Crimson color/spacing/radius tokens (source of truth for `DESIGN.md`) |
| `icons.blood` | Shared vector stroke icon definitions |
| `i18n.blood` | English/Spanish/Arabic localization (`tr()`) and RTL locale detection |
| `model_tests.blood` | Client model unit tests (run native in the gate; `M2_CLIENT_ENGINE=vm` available) |

### `packages/server/src/` (`redspine_server` — `namespace redspine_server`)

| Area | Files |
|---|---|
| **Entrypoint & router** | `main.blood` (CLI flags `--port`, `--job-worker`, `--job-run-id`, 500ms ticker, HTTP `WorkerPool` + `RedspineWorker` for source images), `api.blood` (route IDs, auth middleware, `AssetStream` pull, `RedspineRoutes`, `check_head` ticket creation, security headers) |
| **Domain HTTP handlers** | `auth_api.blood` (setup/login/logout/me/pairing/devices), `works_api.blood` (catalog/work detail/create/refresh overrides), `chapters_api.blood` (work chapters + CBZ asset pages), `sources_api.blood` (source plugins CRUD/search/feeds/image proxy/sync), `sync_api.blood`, `reading_api.blood`, `metadata_api.blood`, `tracker_api.blood`, `uploads.blood`, `static_admin.blood` |
| **Data & schema** | `db.blood` (startup/timestamps/migration delegation; migrations owned by `packages/store`), `model.blood` (DTOs/problem JSON), `auth_store.blood` (Argon2id/sessions/devices/rate limiter, `ServerEnv` `SourceImageTicket` queue), `catalog.blood`, `detail.blood`, `chapters.blood`, `organize.blood`, `personal.blood`, `history.blood`, `updates.blood`, `stats.blood`, `duplicates.blood`, `taxonomy.blood`, `export.blood`, `backup.blood`, `settings.blood` |
| **Ingest, covers & sources** | `cbz.blood` (CBZ ZIP + `ComicInfo.xml` + dimension sniff), `covers.blood` (fetch/variants/ETag), `inbox.blood` (watched `REDSPINE_INBOX_DIR`), `sources.blood` (declarative JSON runner + SSRF/redirect checks + pooled image/text fetch with transient retry), `sources_html.blood` (HTML/CSS selector runner + `pkg/html` entity decoding), `sources_js.blood` (confined PsychoScript JS runner), `source_cookies.blood` (persistent cookie jar), `metadata_store.blood` |
| **Jobs, acquisition & sandbox** | `jobs.blood` (durable queue, lease/retry/cancel, isolated worker dispatch), `sandbox.blood` + `sandbox_shim.c` (fail-closed Linux Landlock + libsodium secretbox FFI), `acquire.blood`, `acquire_protocol.blood`, `acquire_extract.blood`, `tracker.blood`, `tracker_sync.blood`, `kdf.blood` |
| **Tests** | `api_tests.blood`, `sources_tests.blood`, `sources_html_tests.blood`, `sources_js_tests.blood`, `source_cookie_tests.blood`, `cbz_tests.blood`, `kdf_tests.blood`, `model_tests.blood`, plus live Python suites (`live_test.py`, `live_ingest_test.py`, `live_sync_test.py`, `live_acquire_test.py`, `live_metadata_test.py`) |

### `packages/web/` (`redspine_web` — WebView WASM host)

- `src/web.blood`: `ui.web` WASM entrypoint bridging `redspine_client` `Outbox`, external covers, upload progress/cancel, and locale-independent `api_screen()` to JS.
- `web/host.js`: Upstream Blood v0.0.29 `pkg/ui/web/js/host.js` browser runtime with a six-line `__redspineHost` attach/frame/detach seam (rendering, accessibility mirror, input, focus, live regions).
- `web/bridge.js`: The only Redspine-specific browser module — API `fetch` pump, chunked upload/cover upload, drag/drop files, `#covers` DOM image layer, `#screen-text` mirror, shell metadata/history/Back, online/cursor polish.
- `web/{abi,render,window}.js`: Blood v0.0.29 WASM plane ABI & canvas renderer; `window.js` is upstream 0.0.29 plus Redspine API/cover/screen extensions; `render.js` keeps Redspine font-role/overflow behavior and awaits upstream WebGPU alignment.
- `web/{index.html,admin.css}`: Shell markup, strict CSP, and responsive chrome styling.
- `web/surface.wasm`: Tracked compiled WASM artifact (rebuild after editing `packages/client` or `packages/web`).

### `packages/android/` (`redspine_android` & `redspine_android_core`)

- `core/`: Pure-Blood offline EPUB/PDF reader state, dwell tracking, reading outbox, and plain-HTTP client (`app.blood` coordinator, `app_state.blood` DTOs/codecs/snapshot, `app_reader.blood` reader transitions/layout/dwell, `app_ui.blood` UI rendering, `reader.blood`, `app_tests.blood`). EPUB container/parser/flow/layout/text model lives in the shared pure `packages/epub` package (`redspine_epub`) instead of duplicated Android copies. Runs native unit tests via `packages/android/run-tests.sh`.
- `abi.blood`, `abi_ffi.blood`, `abi_net.blood`, `abi_reader.blood`: Modularized Android host glue (`abi.blood` `AppHost`/event/tick pump, `abi_ffi.blood` C/JNI externs & log/path helpers, `abi_net.blood` HTTPS/config/outbox/pairing/downloads, `abi_reader.blood` PDFium/EPUB async ticks & `AndroidImgQ` pipeline) connecting `redspine_client` (when paired) and `redspine_android_core` (pairing + native EPUB/PDF reader) to Vulkan/C/JNI.
- `android_platform_shim.c`: C/JNI bridges — cancellable async HTTPS worker pool, Keystore AES-GCM token encryption, `AndroidImgQ` priority pthread fetch/decode queue + bounded disk cache, `BitmapRegionDecoder` tiling, SAF/MediaStore/share/notification/pin bridges.
- `pdfium_shim.c`: Async cancellable PDFium open, TOC/text extraction, and page rasterization.
- `android/java/dev/luis/redspine/app/`:
  - `RedspineActivity.java`: Thin `NativeActivity` host (zero Java UI) — gestures/pinch, `AccessibilityNodeProvider`, SAF/MediaStore/share, salted PBKDF2 PIN lock.
  - `RedspineJobBridge.java`: `System.loadLibrary("redspine_android")` + 4 JNI methods (refresh, offline run, has-queued, foreground flag) registered by Blood `JNI_OnLoad` / `abi_jobs.blood`.
  - `RefreshJobService.java`: Thin background refresh `JobService` shell (job 4204; prefs/ConnectivityManager/Calendar/notification/JobScheduler only; HTTP/JSON/token/config/state in Blood `abi_jobs.blood`/`model_jobs.blood`).
  - `OfflineDownloadJobService.java`: Thin persisted background download `JobService` shell (job 4206; lifecycle/notification/scheduling only; manifest/page fetch/atomic writes shared with foreground in Blood).
  - `abi_jobs.blood`: Blood job drivers + `JNI_OnLoad` C ABI exports (`packages/android/android_platform_shim.c` bridge).
- `build-apk.sh`: Builds `libredspine_android.so`, compiles `RedspineActivity.java` DEX, links manifest (`REDSPINE_RELEASE=1` strips `debuggable`), packs both `.so` libs `ZIP_STORED` with 16 KiB `zipalign`, and signs with the stable debug keystore.

### Other packages & operational directories

- `packages/protocol/`: Pure (`caps: []`) shared route registry (`RouteSpec`: id/method/path/auth class/body plan/response surface), lookup/path builders and policy tests (`redspine_protocol`); drives server route registration, default-deny credential guard, CSP/cache classification, and all client production URL path builders (zero literal `/api/v1` paths remain in client production sources).
- `packages/store/`: SQLite schema and single migration owner (migrations 1–24: base 1–6 in `schema.blood`, product 7–24 in `product_migrations.blood`, combined `migrations()`), FTS5 search, and store helpers (`redspine_store`).
- `packages/sync-engine/`: Pure-Blood reading sync state machine, canonical HLC/op replay, and conflict resolution (`redspine_sync_engine`).
- `packages/sync-store/`: Pure-Blood sync op codec, persistence, replay, snapshot JSON, full-fidelity `state_snapshot` hydration (replays only the tail after `snapshot_seq`), and archive/compaction (`redspine_sync_store`); property tests use `verify` to roundtrip arbitrary LWW/evidence/mask/history state.
- `packages/epub/`: Pure-Blood EPUB parser (incremental + whole-book, TOC/resources, cover extraction, first-party `pkg/html.parse` XHTML DOM adapter), text flow, word-aware layout, and reading coordinate tracker (`redspine_epub`), shared by the server and Android core/host; `verify` property tests cover range normalization and layout determinism/pagination invariants.
- `packages/pdf-probe/`: PDF probing and rasterizer backend abstraction (`redspine_pdf_probe`).
- `packages/egress/`: Pure (`caps: []`) HTTP/1.1 wire framing, URL/SSRF/allowlist/redirect policy, and redirect header sanitization (`redspine_egress`). `packages/egress_tls/`: narrow OpenSSL FFI HTTPS/raw-TLS transport with DNS/IP pinning (`block_private`), no plaintext fallback, and a process-local pooled keep-alive cache (`redspine_tls_connect_pooled`/`_close_pooled`, 64 idle/20 s TTL) (`redspine_egress_tls`).
- `packages/metadata/`: ISBN validation + Open Library, Google Books, Hardcover, and Goodreads/Amazon scraper adapters.
- `packages/cli/`: Root-package CLI wrappers (`egress.blood`, `metadata.blood`, `pdf.blood`) and the native Blood `redspine-backup` CLI (`src/backup.blood`, `src/backup_tests.blood`, namespace `redspine_cli.backup`: online `bsqlite` snapshot, streaming SHA-256, `redspine-backup-v1` manifest backup/verify/restore/gc, staged restore with rollback and sync log epoch rotation), with a direct `bsqlite` dependency (root workspace grant reconciled in `workspace.blood`).
- `plugins/`: Opt-in JSON/HTML source descriptors plus the confined tier-2 PsychoScript JS `hitomi-la` plugin + `README.md`.
- `scripts/`: `verify-m2.sh` (full gate with per-step timeouts/durations, dynamic ports and `--fast` static+unit mode; builds `redspine-backup` and runs cross-compat backup tests), `check_scripts.py` (Python AST + `bash -n`), `check_test_inventory.py` (all Blood test files covered by the gate), `free_ports.py`, `backup.py` (legacy format-compatible Python backup/verify/restore/GC tool), `calibre_import.py`, `preview.sh`, `make-release.sh` (bundles the native `redspine-backup` binary + launcher), `docker-up.sh`. Shared CI setup: `.github/actions/setup-blood/action.yml` (cached pinned toolchain + locked package cache); `ci.yml`, `preview.yml`, `release.yml` add job timeouts, least-privilege permissions, concurrency and CI-gated main edge releases.

---

## 3. Android Runtime & Host Boundaries

### Text Input & IME Pipeline

Redspine does **not** implement `InputConnection.commitText` / `deleteSurroundingText` in Java. `RedspineActivity.java` installs a hidden 1×1 `RpTextInputEditText` (`EditText`, added to the `DecorView` by `rpInstallTextInput`) so Android's IME creates and drives a real `InputConnection` on that view. The bridge is:

`RedspineActivity.java` (`RpTextInputEditText` `TextWatcher` / `onSelectionChanged` / Enter `dispatchKeyEvent` → `rpOnTextInputChanged` grapheme diff → `rpNativeEditorSelect` / `rpNativeEditorReplace` / `rpNativeEditorKey(13)`) → `packages/android/host/pkg/ui/android/host/native_activity.c` (`blood_android_jni_editor_host` / `_select` / `_replace` / `_key` → `blood_android_dispatch_pinned`) → `abi.blood` `blood_android_event` (`android_event`) → `ui.android.route` (`ui.ios.route`) → focused field in either `redspine_client` or `redspine_android_core`.

Key details:
- Java→native edits become wire events: selection is `BLOOD_ANDROID_EV_SELECT` (`256`, matching `ui.ios.EV_SELECT`, UTF-16 offsets), UTF-8 code points are `BLOOD_ANDROID_EV_TEXT` (one scalar per event), backspace is `BLOOD_ANDROID_EV_KEY` + `UI_KEY_BACKSPACE`, Enter is `UI_KEY_ENTER`. `ui.ios.route` intercepts `EV_SELECT` with `select_utf16` before normal field dispatch; `EV_TEXT` / `EV_KEY` drive the focused `TextField`.
- Native→Java state sync: `blood_ui_a11y_update` detects `ui.ios.Surface.push_editor`'s lone zero-area `TextField` node (role `8`, value bytes + UTF-16 selection) and calls `blood_android_jni_editor_state` → Java `rpSetEditorState`, guarded by `rpTextInputSyncing` / `rpTextInputApplying` and queued pending updates so IME edits do not loop.
- `rpShowTextInput` / `rpHideTextInput` are the IME visibility path (called by `blood_android_jni_keyboard` on the `EditText`); `native_surface_requests` / `client_surface_requests` advertise a `4096`-byte editor budget while `ime_cursor.active`.
- Hardware keys and Back still arrive through `AInputQueue` (`blood_android_on_input` → `blood_android_handle_key` / `blood_android_handle_character_key`): printable keys → `BLOOD_ANDROID_EV_TEXT`, named keys → `BLOOD_ANDROID_EV_KEY` (Back → Escape; `RpTextInputEditText.dispatchKeyEvent` intercepts Enter for the active editor). This is the fallback for physical keyboards; IME text never traverses `AInputQueue`.
- `android_event` builds `ui.engine.HostEvent` and routes by mode: paired shared UI (including the shared online chapter reader) uses `handle_client_event` → `h.client_surface` (`redspine_client`); native pairing and the native EPUB/PDF reader use `h.surface` (`redspine_android_core`). `EV_KEY` `27` in shared UI calls `client.handle_back()`.

### Vendored Host Override (do not grep `.blood/pkgs/`)

`packages/android/package.blood` compiles the C host from **`packages/android/host/`**: `Ffi.common.Link.c_sources` lists `host/bridge.c` plus `host/pkg/ui/android/host/{native_activity,vulkan_android,vulkan_text_android,text_android,text_atlas_android,bootstrap_android}.c`, includes `host/pkg/ui` and `host/pkg/ui/android`, and defines `-DANativeActivity_onCreate=blood_redspine_native_activity_on_create`. `host/bridge.c` re-exports `blood_redspine_activity_entry` to `AndroidActivityEntry.on_create` → `@export("ANativeActivity_onCreate") native_activity_on_create` in `abi.blood`.

These files are a locally patched copy of Blood's `pkg/ui/android` host (refreshed from upstream on each Blood upgrade). Cached copies under `.blood/pkgs/` / toolchain package caches are **not compiled**; `spikes/s4-android/host/` is historical only. Inspect and edit `packages/android/host/` when debugging IME, gestures, renderer, a11y, or window-host behavior. Preserve Redspine's local hooks across upgrades: bridge symbol rename, a11y/announce bridge, editor state sync, fling/pinch/double-tap reader gestures, external texture slots, `WindowHost` adopt/capabilities shims, and the `redspine_android_platform_set_vm` / `set_activity` hooks.

### Async Reader State Machine

- **Open stages (`AppHost.open_stage`)**: `1` GET work detail; `2` GET asset file (atomically cached at `files/books/<asset>.<ext>`); `3` GET reading resume/annotations; `4` incremental EPUB parse/layout. `process_pending_host` → `open_poll_stage` is called on events and, at the top of an `EV_TICK` when `open_stage != 0` (`had_open_stage`). Stage 4 alternates incremental parser steps (`redspine_android_core.epub.step_epub_parse(..., 2)`), then layout steps (`reader.step_reader_book_build(..., 2)`), at most `2` spine items per call, so large books never parse/layout on the UI thread in one go. Completion calls `open_loaded_reader` (`ReaderLoaded`), clears `open_stage`, and triggers `sync_reader_images`.
- **`pdf_sync` job invariants**: the three single-slot handles `pdf_open_job`, `pdf_content_job`, `pdf_render_job` come from `Pdfium.async_*` (`pdfium_shim.c`) and are polled on frame ticks in reader mode and on non-tick events. A `0` poll status is pending and keeps `REQ_WANTS_FRAME`; a finished job clears its handle. `pdf_doc_path` is set when `async_open_path` starts and **kept** while the open is in flight (and after failure) so ticks do not cancel/restart the same open; only a changed `pdf_path` calls `pdf_close_doc` (cancel+wait/release render → content → open, then `Pdfium.close`) and starts a new open. On open success, `Pdfium.page_count` is validated against server `reader_total` (`pdf_page_count_matches` / `PdfPageCountMismatch`), then `async_content_start` extracts TOC + per-page text (`pdf_finish_content` → `PdfContentLoaded`). When `pdf_needs_image`, `async_render_start` renders `page`/`zoom`/`pan` at max dim `1024` (`2048` above `100%` zoom); on completion the RGBA pixels are uploaded via `pdf_upload_image` → `PdfPageReady` only if the page is still current, otherwise the stale result is released. Leaving PDF (`!state_pdf`) closes the doc and releases `pdf_image`.
- **Frame requests**: `native_surface_requests` ORs `REQ_WANTS_FRAME` whenever `open_stage != 0`, any `pdf_*_job != 0`, or `images_busy`; `sync_reader_images` decodes/upload at most `1` image on busy ticks / `2` per tick or event and keeps `images_busy` while work remains.
- **`AndroidImgQ` (async covers/pages)**: pthread queue in `android_platform_shim.c` (`4` workers, `48`-slot pending + ready rings, desired-key ranks published by `AndroidImgQ.retain`; rank-0 current page downloads alone first). `sync_client_covers` builds `ui.covers_payload`, enqueues missing slots via `AndroidImgQ.enqueue` (`slot`, key, URL, bearer, CA, max_dim, crop_y/crop_h), and `poll_async_imgq` detaches RGBA and uploads zero-copy through `AndroidGpu.upload_external_owned`. Reader pages decode at `1536` px (`2048` for the zoomed current page), covers at `256` px; rank-0 exclusive scheduling applies only to `max_dim > 256` reader pages, so source-browse covers fan out across all 4 workers; tall webtoon strips use `BitmapRegionDecoder` + disk/strip caches. Failed keys stay in `client_cover_tried` for retry; leaving the reader calls `AndroidImgQ.clear()`. `AndroidImgQ.busy()` feeds `covers_pending` and `REQ_WANTS_FRAME`.
- **Shared reader loop**: `client_frame_and_requests` handles ticks: within a `140 ms` quiet-scroll window it skips network/media/status I/O and only renders/polls image uploads; otherwise it runs `AndroidImgQ` polls, reader scroll/restore/jump tokens, auto-scroll, and `AndroidPlatform.poll_reader_zoom/pan_x/pan_y` gestures.

### Telemetry & Debugging

- Android subsystem logs: `adb logcat -s RedspineInput:D RedspineReader:D RedspinePdf:D RedspineNet:D RedspineImgQ:D` (plus existing tags `RedspineJob` for `JobService`/refresh scheduling, `RedspinePlatform` for JNI/HTTPS/`AndroidImgQ` warnings in `android_platform_shim.c`, and `BloodAndroid` for the vendored host/Vulkan/text logs).
- Server diagnostics are written to stderr with `[redspine.job]` (enqueue/claim/retry/worker), `[redspine.acquire]` (IRC/DCC/search/download), and `[redspine.sandbox]` (Landlock) prefixes, alongside `redspine_server:` lifecycle/Landlock lines such as `worker Landlock confinement failed`, `worker Landlock confinement self-check failed`, and `continuing worker WITHOUT Landlock (REDSPINE_WORKER_ALLOW_UNSANDBOXED set)`.

---

## 4. Cookbook: Where to Make Common Changes

1. **Add a server HTTP endpoint:**
   - Add a `ROUTE_*` constant and a `RouteSpec` entry (method, path, auth class, body flag, response surface) in [`packages/protocol/src/routes.blood`](../../packages/protocol/src/routes.blood); `RedspineRoutes.routes`, the default-deny credential precheck, and `on_send` CSP/cache classification all derive from that table.
   - Add the dispatch branch in `RedspineRoutes.handle` in [`packages/server/src/api.blood`](../../packages/server/src/api.blood) and implement the handler in the matching domain `*_api.blood` file (continue using `require_write_auth` for mutating endpoints and `?`-bound SQL).
   - Add/extend tests in [`packages/protocol/src/tests.blood`](../../packages/protocol/src/tests.blood) (table invariants) and [`packages/server/src/api_tests.blood`](../../packages/server/src/api_tests.blood) (HTTP behavior). Rebuild `packages/web/web/surface.wasm` when changing `packages/client/src` or `packages/web/src`.
2. **Add a SQLite migration:**
   - Add `migration_N_up()` and push it in `migrations()` in [`packages/store/src/product_migrations.blood`](../../packages/store/src/product_migrations.blood) (single migration owner; update `SCHEMA_VERSION` in `schema.blood`). `packages/server/src/db.blood` only delegates `all_migrations()` to the store.
   - Update `assert prepare_database()? == <N>u64` in `api_tests.blood` and the migration count in [`OPERATIONS.md`](../../OPERATIONS.md) and `docs/DEVELOPMENT.md`.
   - **Trap:** Blood's `bsqlite` does **not** support `ALTER TABLE ... RENAME TO ...`. To rebuild a table, copy into a temp table, `DROP TABLE`, `CREATE TABLE` with the original name, copy back, and `DROP TABLE` temp.
3. **Add a shared client screen, sheet, or action:**
   - Add state fields in `model.blood`, transitions in `model_actions.blood` (or `model_reader.blood` / `model_offline.blood`), response handling in `model_responses.blood`, and parsers in `model_parsers.blood`.
   - Add `Msg` variants and `on()` arms in `ui.blood`, and render functions in `ui_screens.blood`, `ui_sheets.blood`, `ui_work_catalog.blood`, `ui_sources_options.blood`, or `ui_reader.blood`.
   - Add VM tests in `model_tests.blood` and rebuild `packages/web/web/surface.wasm`.
4. **Add or update a source plugin:**
   - Follow [`.agents/skills/port-source-plugin/SKILL.md`](../../.agents/skills/port-source-plugin/SKILL.md).
   - Add the descriptor JSON under `plugins/`, mirror it in `builtin_source_templates()` in `packages/client/src/model_parsers.blood`, and add validation/parser tests in `packages/server/src/sources_html_tests.blood` or `sources_tests.blood`.

---

## 5. Critical Invariants & Traps

- **External image slot map (`packages/client/src/ui.blood`):**
  - `1..20`: catalog/library grid covers
  - `21..29`, `35..39`, `100+`: metadata lookup candidate covers (`candidate_cover_slot`)
  - `30..34`: logo / Explore tiles
  - `40..59`: chapter reader rolling window (`READER_SLOT_BASE = 40`, `READER_SLOT_WINDOW = 20`)
  - `60`: Work Detail cover
  - `61..64`: Home Continue Reading covers
  - Never expand `READER_SLOT_WINDOW` past `20` without moving `60..64`.
- **Source image worker lane:** `ROUTE_SOURCE_IMAGE` is `BodyPlan.Worker {}`; `RedspineRoutes.check_head` resolves SQL-backed auth/source/allowlist data and stores a bounded `SourceImageTicket` in shareable `ServerEnv`, and `RedspineWorker` consumes it without touching `sql.Db` (non-shareable). Keep worker handlers free of DB access and keep the inline `WorkerLane.None` fallback functional for tests.
- **Blood visibility across split files:** Inside a shared namespace, default `fn`/`const`/`struct` is namespace-visible across all files in that namespace; `priv` is strictly file-private.
- **Linear types (`std.sys.Fs.Lock`, `std.os.Fd`):** Must be consumed via `move` on every exit path (use a small helper `match move opt { .Some(x) => release(move x), .None => () }` rather than `if opt is .Some(x)` which borrows).
- **Landlock (`sandbox_shim.c` / `sandbox.blood`):** `ruleset_attr.handled_access_fs` must include `LANDLOCK_ACCESS_FS_EXECUTE` so the kernel enforces no-exec on RW paths (where `add_path_rule` strips `LANDLOCK_ACCESS_FS_EXECUTE`) while allowing library mapping on RO paths.
- **Android custom CA & foreground sync:** Both `android_platform_shim.c` and the Java `JobService` classes (`RefreshJobService`, `OfflineDownloadJobService`) read `ca_file` from `redspine.conf`. Any background service writing `offline_downloads.json` must re-check `RedspineActivity.rpInForeground`.
- **Architecture fitness gates (`scripts/check_architecture.py` + `blood-lint.json` + `blood lint`):** pure packages (`redspine_protocol`, `redspine_egress`, `redspine_sync_engine`, `redspine_epub`, `redspine_client`) may not declare caps/FFI; forbidden package edges (client/server/Android/epub/egress layering) fail; Android core must depend on `redspine_epub` with no duplicated reader files; required packages declare production/test `batches` with a `.Leaf` test batch; production files stay <= 4,000 lines. Run `python3 scripts/check_architecture.py` and `blood lint` with `blood check`.
- **Verification commands:** See [`AGENTS.md`](../../AGENTS.md#build-and-verify) and [`docs/DEVELOPMENT.md`](../DEVELOPMENT.md#local-build-and-verification-requires-blood-v0028). Use `bash scripts/verify-m2.sh --fast` for quick static+unit iteration and always run `REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 bash scripts/verify-m2.sh` before claiming done.
