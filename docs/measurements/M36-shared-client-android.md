# M36 — Shared client extraction and Android parity (Phase 1 + Phase 2)

**Date:** 2026-12-26  
**Scope:** start the Web/Android feature-parity program from [design 09](../design/09-shared-client-parity.md): one shared Blood client UI/model, flattened workspace, Android host adapter, bearer-token management, external cover textures, app update check, and release manifest.

## Phase 1 — shared client + workspace (committed `5342199`)

- Flattened the nested Android workspace into the single root workspace; removed `packages/android/workspace.blood`, `packages/android/package.lock` and `packages/android/core/package.lock`.
- Extracted `packages/client` (`redspine_client`):
  - `model.blood` + `model_tests.blood` moved from `packages/web/src` and renamed to `redspine_client.model` / `redspine_client_tests`.
  - Web UI screens moved from `packages/web/src/web.blood` to `redspine_client.ui`; `packages/web/src/web.blood` is now only the `ui.web` host/FFI wrapper.
- Updated `scripts/verify-m2.sh`, `packages/android/run-tests.sh`, CI caches and workflow fetch paths for the single root workspace.
- At `5342199`: full offline+Android gate **PASS=22 FAIL=0**; shared-client model **50/50**, Android core **44/44**, Web real smoke OK, signed APK built.

## Phase 2 — Android host adapter + update check

### Shared client in Android

- `redspine_android` depends on `redspine_client`. Native Settings → **Manage library** opens a second `ui.android.Surface<redspine_client.ui.Msg>` over the native app (Home/Library/Imports/Activity/Devices/Options screens and admin Manage toggle).
- `Model.begin_device_session` restores the shared dashboard from the paired device token without web login/cookie; `service_client_requests` drains the shared outbox via `http_request` with the bearer token and invalidates/rebuilds the client scene after responses.
- Native Android host syncs the client surface viewport from `WindowHost.window_display`, routes Back (Escape) from Manage back to native Settings, and returns to Settings on Login/Setup/logout.
- Server bearer coverage: `POST /api/v1/works`, pairing-code creation, `GET /api/v1/devices` and `DELETE /api/v1/devices/{id}` now accept device bearer tokens via `require_write_auth`/`authenticate_any`; cookie writes still require CSRF. New server test: **23/23**.
- File/media boundary: shared `UPLOAD`/`COVER_UPLOAD`/`DOWNLOAD` requests return explicit 422 problem messages until native picker/download bridges (Phase 4).

### Cover textures

- Shared `covers_payload` moved into `redspine_client.ui`; Android parses slot|URL entries, fetches/decodes covers and uploads to external texture slots in 2-item batches with `REQ_WANTS_FRAME` until drained (disabled during move/scroll events).
- Vendored Android host maps external slots to reserved image lanes 961–1024, adds `blood_ui_upload_external_pixels`, `blood_ui_clear_external_texture`, `blood_ui_gpu_fence`, exposes `CAP_EXTERNAL_TEX`, and teaches the Vulkan packer to render external image IDs.

### App update check

- Native Settings App updates panel: **Check for updates**, `UpdateManifest` parsing/state/tests, installed versionCode/versionName via JNI PackageManager, **Open download** via Android `ACTION_VIEW` intent.
- Android HTTPS shim adds `User-Agent: Redspine-Android` and follows redirects.
- Release workflow uploads `apk-badging.txt` with the APK artifact, generates `update.json` (versionName, versionCode, commit, APK URL, SHA-256) and publishes it as a release asset on `edge`/tag releases.
- Unit tests cover manifest parsing and newer-version comparison; emulator verified the live failure path (GitHub 404 before first `update.json` publish). Success path activates once the release workflow publishes `update.json` (next push); check `Open download` opens the APK URL in the browser.

## Verification (2026-12-26)

| Check | Result |
|---|---|
| Full offline+Android gate | **PASS=22 FAIL=0** |
| Server unit tests | **23/23** (new bearer works/pairing/devices test) |
| Live contract / sync / ingest / acquire | 78/78 · 84/84 · 90/90 · 31/31 |
| Shared-client model | **51/51** |
| Android core | **45/45** |
| Android emulator UX runtime | **32/32** |
| APK | signed debug arm64, versionCode 1079, SHA-256 `be1beb33933ab5d4b856e1c4d2a801dc095dc0eca352e243d5a6ac61588d3b84` |
| Web wasm + real browser smoke | rebuilt, **WEB REAL SMOKE OK** |

Emulator evidence: `packages/android/evidence/ux/shots/01..17` refreshed and new
`22-settings-update-check.png`, `23-manage-home.png`, `24-manage-library.png`,
`25-manage-admin.png`, `26-manage-devices.png`, `27-manage-pairing-code.png`.
The shared manager created a pairing code through device bearer auth (DB count 1→2), showed the uploaded cover through external textures, and Back returned to native Settings.

## Known limitations / next phases

- Shared UI renders edge-to-edge under the Android status bar until Phase 3 applies safe-area/inset layout; Back inside shared inner screens currently returns to native Settings.
- Native file picker/upload and download/save bridges are Phase 4.
- Native reader handoff/Read/Continue action is Phase 3; native pairing, reader, highlights/bookmarks/PDF and reading-progress sync remain intact and pass the existing 27 UX checks plus new ones.
- Blood v0.0.23 remains pinned; v0.0.24 upgrade is a separate migration commit.
