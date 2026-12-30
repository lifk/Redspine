# Redspine Codebase Map (Agent Onboarding Guide)

Last updated: **2026-12-30** (Blood **v0.0.28**, migration **23**, post-M62 modularization).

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
    │ render,window}.js        │                 │ RedspineActivity.java (no UI)│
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
             (migrations 1–6)  (+ sync-engine) (OpenSSL)  (OL/GB/HC + EPUB)
```

> **Note on `spikes/`:** All four former spike libraries (`spike_store`, `spike_sync`, `spike_reader`, `spike_pdf`) have been promoted into first-class packages (`packages/store`, `packages/sync-engine`, `packages/epub`, `packages/pdf-probe`). Production code under `packages/` has **zero** compile dependencies on `spikes/`; `spikes/` is kept solely as historical M1 evidence.

---

## 2. Module Map by Package

### `packages/client/src/` (`redspine_client` — shared Web & Android UI/model)

All model files share `namespace redspine_client.model`; all UI files share `namespace redspine_client.ui`.

| File | Responsibility |
|---|---|
| `model.blood` | Core enums (`Screen`, `Platform`, `Await`), `Outbox` (64-item FIFO queue), DTO structs, and `struct Model` |
| `model_offline.blood` | `OfflineDownload`, download queue/retry/pause/delete/range-delete, and offline manifest JSON |
| `model_parsers.blood` | URL/JSON encoders, query builders, JSON response parsers, `builtin_source_templates()`, and pure display helpers |
| `model_reader.blood` | Chapter CRUD/filter/sort, shared chapter reader state machine (vertical/paged/spread/zoom/pan/progress), physical read status |
| `model_actions.blood` | Boot/session/auth, options/tracker/privacy/app-lock, notices, and shortcuts |
| `model_sources.blood` | Source plugin CRUD, `SourceBrowse` feeds/filters, and source/reader actions |
| `model_catalog.blood` | Catalog filtering, libraries/shelves, imports, work detail actions, updates/history |
| `model_workbench.blood` | Desktop workbench (view mode, bulk selection, inspector, command palette) and response helpers |
| `model_responses.blood` | `Model.handle_back` and HTTP response dispatch (`Model.on_response`) |
| `ui.blood` | External image slot constants (`READER_SLOT_BASE/WINDOW`, `candidate_cover_slot`), `enum Msg`, `draw()`, `on()`, `covers_payload()` |
| `ui_components.blood` | Formatters, Obsidian & Crimson style builders, badges, progress bars, cover cards, chrome/nav helpers |
| `ui_work_catalog.blood` | Work chapters/metadata/tabs/action-bar/shelves/request panels + catalog toolbar/filters/strips |
| `ui_sources_options.blood` | `SourceBrowse` screen, source series detail, source filters, and Options panels (reader/storage/privacy/app/sources) |
| `ui_sheets.blood` | `ui_overlay_sheet`, confirm sheets, filter/manage/quick-actions/More sheets, command palette, notice rail, desktop table/inspector |
| `ui_screens.blood` | Primary screens: Explore, Home dashboard, Library catalog, History, Updates, and Work Detail (plus personal/tracker panels) |
| `ui_reader.blood` | Shared manga, webtoon, and light-novel chapter reader screen and fullscreen overlay HUD |
| `theme.blood` | Obsidian & Crimson color/spacing/radius tokens (source of truth for `DESIGN.md`) |
| `icons.blood` | Shared vector stroke icon definitions |
| `i18n.blood` | English/Spanish/Arabic localization (`tr()`) and RTL locale detection |
| `model_tests.blood` | VM unit tests (`blood test src/model_tests.blood --engine vm`) |

### `packages/server/src/` (`redspine_server` — `namespace redspine_server`)

| Area | Files |
|---|---|
| **Entrypoint & router** | `main.blood` (CLI flags `--port`, `--job-worker`, `--job-run-id`, 500ms ticker), `api.blood` (route IDs, auth middleware, `AssetStream` pull, `RedspineRoutes`, security headers) |
| **Domain HTTP handlers** | `auth_api.blood` (setup/login/logout/me/pairing/devices), `works_api.blood` (catalog/work detail/create/refresh overrides), `chapters_api.blood` (work chapters + CBZ asset pages), `sources_api.blood` (source plugins CRUD/search/feeds/image proxy/sync), `sync_api.blood`, `reading_api.blood`, `metadata_api.blood`, `tracker_api.blood`, `uploads.blood`, `static_admin.blood` |
| **Data & schema** | `db.blood` (migrations 7–23; 1–6 in `packages/store`), `model.blood` (DTOs/problem JSON), `auth_store.blood` (Argon2id/sessions/devices/rate limiter), `catalog.blood`, `detail.blood`, `chapters.blood`, `organize.blood`, `personal.blood`, `history.blood`, `updates.blood`, `stats.blood`, `duplicates.blood`, `taxonomy.blood`, `export.blood`, `backup.blood`, `settings.blood` |
| **Ingest, covers & sources** | `cbz.blood` (CBZ ZIP + `ComicInfo.xml` + dimension sniff), `covers.blood` (fetch/variants/ETag), `inbox.blood` (watched `REDSPINE_INBOX_DIR`), `sources.blood` (declarative JSON runner + SSRF/redirect checks), `sources_html.blood` (HTML/CSS selector runner), `source_cookies.blood` (persistent cookie jar), `metadata_store.blood` |
| **Jobs, acquisition & sandbox** | `jobs.blood` (durable queue, lease/retry/cancel, isolated worker dispatch), `sandbox.blood` + `sandbox_shim.c` (fail-closed Linux Landlock + libsodium secretbox FFI), `acquire.blood`, `acquire_protocol.blood`, `acquire_extract.blood`, `tracker.blood`, `tracker_sync.blood`, `kdf.blood` |
| **Tests** | `api_tests.blood`, `sources_tests.blood`, `sources_html_tests.blood`, `source_cookie_tests.blood`, `cbz_tests.blood`, `kdf_tests.blood`, `model_tests.blood`, plus live Python suites (`live_test.py`, `live_ingest_test.py`, `live_sync_test.py`, `live_acquire_test.py`, `live_metadata_test.py`) |

### `packages/web/` (`redspine_web` — WebView WASM host)

- `src/web.blood`: `ui.web` WASM entrypoint bridging `redspine_client` `Outbox`, external covers, upload progress/cancel, and locale-independent `api_screen()` to JS.
- `web/host.js`: Browser runtime, API `fetch`/upload/download bridge, screen state derivation (prefers `ui.screen()` from `api_screen()`), accessibility announcements, and history/Back handling.
- `web/{abi,render,window}.js`: Blood v0.0.26+ WASM plane ABI & canvas renderer.
- `web/{index.html,admin.css}`: Shell markup, strict CSP, and responsive chrome styling.
- `web/surface.wasm`: Tracked compiled WASM artifact (rebuild after editing `packages/client` or `packages/web`).

### `packages/android/` (`redspine_android` & `redspine_android_core`)

- `core/`: Pure-Blood offline EPUB/PDF reader state, layout, dwell tracking, reading outbox, and plain-HTTP client (`app.blood`, `reader.blood`, `app_tests.blood`). Runs native unit tests via `packages/android/run-tests.sh`.
- `abi.blood`: Android host glue connecting `redspine_client` (when paired) and `redspine_android_core` (pairing + native EPUB/PDF reader) to Vulkan/C/JNI.
- `android_platform_shim.c`: C/JNI bridges — cancellable async HTTPS worker pool, Keystore AES-GCM token encryption, `AndroidImgQ` priority pthread fetch/decode queue + bounded disk cache, `BitmapRegionDecoder` tiling, SAF/MediaStore/share/notification/pin bridges.
- `pdfium_shim.c`: Async cancellable PDFium open, TOC/text extraction, and page rasterization.
- `android/java/dev/luis/redspine/app/`:
  - `RedspineActivity.java`: Thin `NativeActivity` host (zero Java UI) — gestures/pinch, `AccessibilityNodeProvider`, SAF/MediaStore/share, salted PBKDF2 PIN lock.
  - `RefreshJobService.java`: Background chapter refresh `JobService` (job 4204) with Keystore token decrypt, custom `ca_file` TLS trust, and private notifications.
  - `OfflineDownloadJobService.java`: Persisted background chapter download `JobService` (job 4206) with custom `ca_file` trust and foreground re-checks.
- `build-apk.sh`: Builds `libredspine_android.so`, compiles `RedspineActivity.java` DEX, links manifest (`REDSPINE_RELEASE=1` strips `debuggable`), packs both `.so` libs `ZIP_STORED` with 16 KiB `zipalign`, and signs with the stable debug keystore.

### Other packages & operational directories

- `packages/store/`: Core SQLite schema (migrations 1–6), FTS5 search, and store helpers (`redspine_store`).
- `packages/sync-engine/`: Pure-Blood reading sync state machine, canonical HLC/op replay, and conflict resolution (`redspine_sync_engine`).
- `packages/sync-store/`: Pure-Blood sync op codec, persistence, replay, snapshot JSON, and archive/compaction (`redspine_sync_store`).
- `packages/epub/`: Pure-Blood EPUB parser, text flow, layout, and reading coordinate tracker (`redspine_epub`).
- `packages/pdf-probe/`: PDF probing and rasterizer backend abstraction (`redspine_pdf_probe`).
- `packages/egress/`: OpenSSL FFI HTTPS + raw TLS client with DNS/IP pinning (`block_private`) and no plaintext fallback.
- `packages/metadata/`: ISBN validation + Open Library, Google Books, Hardcover, and Goodreads/Amazon scraper adapters.
- `packages/cli/`: Minimal root-package CLI wrappers (`egress.blood`, `metadata.blood`, `pdf.blood`) satisfying Blood's root capability model.
- `plugins/`: Opt-in declarative JSON/HTML source descriptors + `README.md`.
- `scripts/`: `verify-m2.sh` (full gate), `backup.py` (backup/verify/restore/GC), `calibre_import.py`, `preview.sh`, `make-release.sh`, `docker-up.sh`.

---

## 3. Cookbook: Where to Make Common Changes

1. **Add a server HTTP endpoint:**
   - Add a `ROUTE_*` constant and register it in `RedspineRoutes.routes` + `on_request` in [`packages/server/src/api.blood`](../../packages/server/src/api.blood).
   - Implement the handler in the matching domain `*_api.blood` file (always use `require_write_auth` for mutating endpoints and `?`-bound SQL).
   - Add a test in [`packages/server/src/api_tests.blood`](../../packages/server/src/api_tests.blood).
2. **Add a SQLite migration:**
   - Add `migration_N_up()` and push it in `all_migrations()` in [`packages/server/src/db.blood`](../../packages/server/src/db.blood).
   - Update `assert prepare_database()? == <N>u64` in `api_tests.blood` and the migration count in [`OPERATIONS.md`](../../OPERATIONS.md).
   - **Trap:** Blood's `bsqlite` does **not** support `ALTER TABLE ... RENAME TO ...`. To rebuild a table, copy into a temp table, `DROP TABLE`, `CREATE TABLE` with the original name, copy back, and `DROP TABLE` temp.
3. **Add a shared client screen, sheet, or action:**
   - Add state fields in `model.blood`, transitions in `model_actions.blood` (or `model_reader.blood` / `model_offline.blood`), response handling in `model_responses.blood`, and parsers in `model_parsers.blood`.
   - Add `Msg` variants and `on()` arms in `ui.blood`, and render functions in `ui_screens.blood`, `ui_sheets.blood`, `ui_work_catalog.blood`, `ui_sources_options.blood`, or `ui_reader.blood`.
   - Add VM tests in `model_tests.blood` and rebuild `packages/web/web/surface.wasm`.
4. **Add or update a source plugin:**
   - Follow [`.agents/skills/port-source-plugin/SKILL.md`](../../.agents/skills/port-source-plugin/SKILL.md).
   - Add the descriptor JSON under `plugins/`, mirror it in `builtin_source_templates()` in `packages/client/src/model_parsers.blood`, and add validation/parser tests in `packages/server/src/sources_html_tests.blood` or `sources_tests.blood`.

---

## 4. Critical Invariants & Traps

- **External image slot map (`packages/client/src/ui.blood`):**
  - `1..20`: catalog/library grid covers
  - `21..29`, `35..39`, `100+`: metadata lookup candidate covers (`candidate_cover_slot`)
  - `30..34`: logo / Explore tiles
  - `40..59`: chapter reader rolling window (`READER_SLOT_BASE = 40`, `READER_SLOT_WINDOW = 20`)
  - `60`: Work Detail cover
  - `61..64`: Home Continue Reading covers
  - Never expand `READER_SLOT_WINDOW` past `20` without moving `60..64`.
- **Blood visibility across split files:** Inside a shared namespace, default `fn`/`const`/`struct` is namespace-visible across all files in that namespace; `priv` is strictly file-private.
- **Linear types (`std.sys.Fs.Lock`, `std.os.Fd`):** Must be consumed via `move` on every exit path (use a small helper `match move opt { .Some(x) => release(move x), .None => () }` rather than `if opt is .Some(x)` which borrows).
- **Landlock (`sandbox_shim.c` / `sandbox.blood`):** `ruleset_attr.handled_access_fs` must include `LANDLOCK_ACCESS_FS_EXECUTE` so the kernel enforces no-exec on RW paths (where `add_path_rule` strips `LANDLOCK_ACCESS_FS_EXECUTE`) while allowing library mapping on RO paths.
- **Android custom CA & foreground sync:** Both `android_platform_shim.c` and the Java `JobService` classes (`RefreshJobService`, `OfflineDownloadJobService`) read `ca_file` from `redspine.conf`. Any background service writing `offline_downloads.json` must re-check `RedspineActivity.rpInForeground`.
- **Verification commands:** See [`AGENTS.md`](../../AGENTS.md#build-and-verify) and [`docs/DEVELOPMENT.md`](../DEVELOPMENT.md#local-build-and-verification-requires-blood-v0028). Always run `REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 bash scripts/verify-m2.sh` before claiming done.
