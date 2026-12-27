# 09 — Shared Web/Android client and feature parity

**Status:** accepted direction; **Phases 1–5 implemented and verified (2026-12-27)**; shared client UI polished and re-verified in commit `6895768` (design 12/13)
**Decision owner:** Redspine maintainer (2026-12-26)
**Current screen/interaction contract:** [design 13 — screen, view and interaction catalog](13-screen-catalog.md)

## 1. Goal and product decisions

The Android app must expose **everything the Web UI exposes**, with mobile layout tweaks where
needed. Rather than maintaining two copies of the catalog/admin screens, both clients use one
Blood client package for the UI screens and state machine:

- **Web** runs the shared client in wasm with the existing browser/JS host bridge.
- **Android** runs the same shared client in `ui.android.Surface` through a native Android host
  bridge, while keeping the Blood-native reader and pairing flow.
- **Management requires a connection.** Catalog management, imports, metadata, devices, jobs,
  acquisition and options use the same online API as Web. The native Android reader and its
  reading-progress outbox/sync remain available offline.
- The shared Web screens **are the Android app's main shell** (Phases 1–5 verified; current phone shell is **Home · Library · Explore · More**, fold rail 640–979, desktop sidebar >=980, book detail tabs About/Reading/Copies/Metadata): native Android keeps pairing (unpaired/auth lost), the EPUB/PDF reader, reading-progress sync/offline outbox, PDFium/Keystore/JNI bridges and the reader/safe-area host handling. See [design 13](13-screen-catalog.md).

Web is a viewing-first/admin UI, not a second reader; Android remains the native reader.

## 2. Target architecture

```text
packages/client  (redspine_client, pure Blood: no std host calls, no ui.web/ui.android deps)
  src/model.blood   state machine, request Outbox, DTO parsing, response handlers
  src/ui.blood      all shared screens: setup/login, Home dashboard, Library + fold inspector,
                    Explore, Work Detail (About/Reading/Copies/Metadata), Imports, Activity,
                    Devices, Options, acquisition/sheets/overlays
  src/model_tests.blood

packages/web     (redspine_web, wasm host)
  src/web.blood     ui.web Surface wrapper + FFI exports (open/step/edit/poll/deliver/covers)
  web/*.js/css      browser DOM host: fetch bridge, file inputs, covers, a11y, scrolling

packages/android (redspine_android + redspine_android_core + redspine_client)
  host/...          C23 NativeActivity + Vulkan + JNI platform bridges
  android/java/...  RedspineActivity (tiny Activity host, no UI) for SAF picker results,
                    MediaStore download save and share chooser
  core/ + abi.blood native pairing, reader, offline reading outbox/sync, PDFium, Keystore
  Android host      drains shared client Outbox via AndroidHttps with bearer token,
                    renders shared UI via ui.android, launches native reader/media bridges
```

### Shared client contract

`redspine_client.model` already separates display state from transport: mutations enqueue
`Req` records in `Outbox`; the host drains `api_poll`, performs HTTP, and returns
`api_deliver`. The shared UI exposes `draw`/`on` over `ui.View<Msg>` and has no host
dependencies.

Each host supplies:

1. **HTTP transport** — Web same-origin fetch with session cookie + CSRF; Android
   `AndroidHttps` with paired device bearer token and configured CA.
2. **Image/cover delivery** — Web DOM `<img>` cover overlay from `api_covers`; Android cover
   texture cache or an equivalent shared cover-image abstraction.
3. **File upload bridge** — Web `<input type="file">`; Android document picker via JNI.
4. **Download bridge** — Web `<a download>`; Android native download/save/share.
5. **Reader handoff** — Android adds Read/Continue actions that open the native EPUB/PDF
   reader using the shared work/asset IDs; Web may hide or present these as view-only.
6. **Platform chrome** — Android Back closes panels/screens first; safe-area insets and
   responsive touch layout.

## 3. Server auth work

Most API routes already use `authenticate_any` or `require_write_auth`, which accept a device
Bearer token and skip CSRF for bearer writes. Remaining session-only routes must be audited and
changed to accept bearer device auth where the app needs them:

- `POST /api/v1/works` (add book)
- work edit/delete/metadata/copy mutations (audit already-bearer coverage)
- `GET/POST/DELETE /api/v1/devices...` and pairing-code creation
- `/api/v1/auth/me` for Android device bootstrap (or a device-auth bootstrap payload)
- upload/import routes (bearer accepted by `require_write_auth`; confirm all steps)

Security rules stay unchanged: the device token is user-scoped with the owner's permissions,
revocation immediately invalidates it, CSRF remains mandatory for cookie-authenticated writes,
and no plaintext token may be logged or exported.

## 4. Phased implementation plan

> **Reading note:** Phases 1–5 below are chronological implementation records. Early-phase details such as a Manage-mode 6-item nav or fixed 32/20pt safe padding were later superseded by the four-tab shell/More sheet, live JNI WindowInsets and visual revamps in designs 10–13. Current screens/interactions are defined by [design 13](13-screen-catalog.md).

### Phase 1 — Workspace flattening and shared client extraction (done)

- Flatten the nested Android workspace into the root workspace so one local workspace resolves
  Web, Android and shared packages. Root `package.lock` is now the single external lock; the
  duplicate nested `packages/android/package.lock` and `packages/android/core/package.lock`
  are removed.
- Extract `packages/client` (`redspine_client`) from Web:
  - `model.blood` moved from `packages/web/src` and renamed to `redspine_client.model`.
  - shared screens moved from `packages/web/src/web.blood` to `redspine_client.ui`.
  - `model_tests.blood` moved to the client package.
  - `packages/web/src/web.blood` is now a small wasm host wrapper around
    `redspine_client.model`/`redspine_client.ui`; the browser bridge is unchanged.
- Update build/test scripts and CI cache paths for the root workspace and client test location.
- Keep behavior unchanged: Web smoke/visuals and Android core tests still pass.

### Phase 2 — Android host adapter for the shared client (done 2026-12-26)

**Implemented and verified:**

- `redspine_android` depends on `redspine_client`; `Model.begin_device_session` restores a
  bearer-token dashboard without web login; shared UI implements `ui.App<Msg>` and exposes
  `covers_payload`.
- Android `AppHost` owns a second `ui.android.Surface<redspine_client.ui.Msg>` and shared
  `Model`; Settings → **Manage library** opens it over the native app. The host drains the
  shared `Outbox` through `http_request` with the device bearer token, closes Back to Settings,
  and returns to Settings on Login/Setup/logout.
- Covers: Web `covers_payload` slots are parsed on Android, fetched/decoded, uploaded to
  external texture slots via `ui.Window.upload_external`; reserved image lanes 961–1024 and
  `blood_ui_upload_external_pixels`/`clear_external_texture`/`gpu_fence` support them.
- File/media boundary: shared `UPLOAD`/`COVER_UPLOAD`/`DOWNLOAD` requests currently return
  a clear 422 problem message (native picker/download bridge is Phase 4).
- Server: `POST /works`, pairing-code creation, `GET /devices` and `DELETE /devices/{id}` accept
  device bearer auth through `require_write_auth`/`authenticate_any` (cookie writes still
  require CSRF); covered by a new server integration test.
- App update check: native Settings panel (`Check for updates`, `Open download`) + manifest
  parser/state/tests; JNI platform bridge reads PackageManager versionCode/versionName and
  opens URLs; Android HTTPS adds User-Agent + follows redirects. Release workflow attaches
  `apk-badging.txt` and generates/uploads `update.json` (versionName/versionCode/commit/APK URL/
  SHA-256); the app fetches the `edge` manifest. Failure/offline path verified on emulator
  (HTTP 404 before the first `update.json` publish); success/update-available path is unit-tested
  against the versionCode comparison and will be exercised by the next release publish.
- Android shared UI verified on emulator: Home dashboard, Library cover grid with real cover
  via external texture lanes, admin Manage toggle with 6-item nav, Devices screen and bearer
  `Create pairing code` action (DB count 1→2), hardware Back returns to native Settings,
  native reader/pairing/regression flow intact.
- **Verification:** full offline+Android gate **PASS=22 FAIL=0** (server **23/23**,
  shared-client model **51/51**, Android core **45/45**, live contract/sync/ingest/acquire all
  green, Web real smoke OK, signed APK built version 1079); Android emulator UX runtime
  **32/32** including Phase 2 Manage/covers/update/back/pairing-code checks; evidence
  `packages/android/evidence/ux/shots/22..27`.

**Deferred to later phases:** file upload/download native bridges (Phase 4), retirement of the
now-unreachable native Catalog/Reading/Settings UI code and broader touch/overflow polish
(Phase 5).

### Phase 3 — Merged app shell, platform adaptation and mobile layout (done 2026-12-26)

**Implemented and verified:**

- **Shared shell is the Android main view.** When a device is paired (saved token or fresh
  pairing), Android opens directly into the shared `redspine_client.ui` Home screen with the
  same shell as Web (sidebar on wide screens, shared mobile top bar + bottom navigation on
  phones; current four-tab shell Home/Library/Explore/More and fold rail). Library is a
  first-class main nav destination; Imports/Activity/Devices/Options are under the More sheet
  on phone/fold and under MANAGE on desktop sidebar. Native screens remain only for pairing
  (unpaired/auth lost) and the native EPUB/PDF reader. (The early Manage-mode/6-item nav was
  retired in designs 10/11.)
- **App vs browser detection and adaptation.** `Model.platform: Platform` (`.Web` /
  `.AndroidApp`) is supplied by the host and `begin_device_session` marks app sessions.
  - App: Home/catalog Continue actions and work-detail **Read book / Read** buttons hand off
    directly to the native reader; ready EPUB/PDF asset rows show **Read** instead of browser
    **Download**; sidebar/options sign-out is **Unpair device** (clears config and returns to
    native pairing).
  - App Options includes a **Redspine Reader** panel with server/device/app versions, native
    reader appearance controls (theme, page flow, font size, line spacing, margins, paragraph
    gap, reset) persisted to `redspine.conf`, **App updates** (`Check for updates` /
    `Open download` from the edge `update.json` manifest), and Unpair device.
  - Web retains browser upload/download controls, Download actions, Sign out and existing
    Options; app-only panel/actions are hidden, keeping the shell skeleton unchanged.
- **Reader handoff.** Read/Continue opens the native reader with its return state preserved;
  returning refreshes shared work detail or Home/Library progress and overview through the
  shared outbox.
- **Android Back and mobile layout.** Hardware Back closes shared editors/panels and pops
  Options/Devices/Imports/Activity → Home and WorkDetail → Library, while reader Back first
  closes reader chrome and then returns to the shared shell. Shared shell applies live JNI
  WindowInsets (cached from an OnApplyWindowInsetsListener and re-read on every viewport sync;
  the earlier fixed 32/20pt padding was replaced in follow-up ab1c975); page flow remains responsive.
- **Host status/evidence.** Android `status.txt` exposes `shared_*` fields for emulator checks
  alongside native pairing/reader fields; shared outbox uses the paired device bearer token,
  external cover textures continue to work from the main shell.

**Verification:** full offline+Android gate **PASS=22 FAIL=0** (server **23/23**, shared-client
model **54/54**, Android core **45/45**, live contract/sync/ingest/acquire green, Web real smoke
OK, signed APK version 1081); Android emulator UX runtime **38/38**
(`UX_RUNTIME_OK checks=38 passed=38`) covering shared Home/Library navigation, work detail
Read → EPUB/PDF reader and return, Home Continue reading, Options app prefs/update check,
Devices bearer pairing code, manage nav and Unpair → native pairing; evidence
`packages/android/evidence/ux/shots/01..23` (merged shots documented in
[M37](../measurements/M37-merged-app-shell.md)).

**Deferred:** Phase 4 native picker/download bridges; Phase 5 retirement of dead native
Catalog/Reading/Settings UI and dynamic inset/IME/touch-target polish.

### Phase 4 — Native file/media bridges (done 2026-12-27)

**Implemented and verified:**

- **Document/cover picker and chunked upload:** `RedspineActivity extends NativeActivity`
  (compiled to `classes.dex`, no Java UI; `hasCode=true`) handles `ACTION_OPEN_DOCUMENT` with
  `ACTION_GET_CONTENT` fallback, size/type checks and copies the selected URI to
  `files/bridge_pick.bin` + metadata polled over JNI by `abi.blood`. Book uploads are validated
  against the 32 MiB limit and sent in server chunks (`POST /uploads`, `PUT` with
  `Content-Range`, `POST /complete`, async import polling) with progress phase/percent and a
  Cancel action that deletes the remote upload session. Cover picks (2 MiB limit) upload through
  the shared work cover panel and refresh the cover preview.
- **Download/save/share:** shared `DOWNLOAD` fetches the asset with the device bearer token
  into app-private cache, then `RedspineActivity.rpSaveDownload` writes it to MediaStore
  `Downloads/Redspine` (API 29+) or app external downloads fallback and returns the content URI;
  `Share` launches the system chooser with `ACTION_SEND`, MIME type and `ClipData` grant.
  Extra HTTPS request headers/content-type support was added to the platform shim for upload PUT bodies.
- **Cover slot lifecycle:** `client_cover_slots` tracks slot URL; slots no longer desired or
  with changed URLs clear the external texture and retry marker, so covers re-fetch cleanly
  instead of sticking on stale/failed images.
- **Management action audit:** shared UI/Android host exercises metadata claims/locks
  (Re-enrich → Accept claim → Unlock against fixture provider claims), option keys/toggles
  (Amazon disable + Google Books API key saved, key not echoed in status/API), destructive
  delete two-step confirm/cancel + confirmed delete, device revoke (revoked bearer rejected),
  sync log compact, acquisition search → result selection → staged import via mock TLS IRC/DCC,
  upload/cover/download/share and native cancel. Back/panel behavior and reader handoff remain
  intact.

### Phase 5 — Cleanup, parity verification and retirement (done 2026-12-27)

**Implemented and verified:**

- Removed the superseded native Android Catalog/Reading/Settings draw branches and UI helpers;
  native `Screen` is now `Pairing/Main/Reader` and Android keeps only pairing, the native
  EPUB/PDF reader, reading sync/outbox and platform/ABI bridges. Shared-shell activity is also a
  retry point for queued native reading outbox ops (for example shared Refresh).
- Kept offline management cache out of scope; management screens fail gracefully offline while
  native reader/outbox remain offline-capable.
- Updated the older emulator scripts (`runtime_test.py`, `reader_runtime_test.py`,
  `pdf_runtime_test.py`, `tls_runtime_test.py`) to enter the shared shell Library/work detail
  for reading and use shared Unpair/Refresh instead of retired native catalog buttons, and
  extended `ux_runtime_test.py` with the Phase 4/5 audit and bridge checks.
- Updated README, design docs, AGENTS, Blood reference, Android RESULTS and measurements (M38);
  verified full gate, core/client tests, emulator UX runtime, Web real smoke and visual checks.

## 5. Verification matrix

| Layer | Latest verified (2026-12-27 polish pass) |
|---|---|
| Shared model/UI | `cd packages/client && blood test src/model_tests.blood --engine vm` (**67/67**); shared screens, fold split inspector with cached `InspectorDetail`, platform adaptation, app prefs/update/read/unpair, upload progress/cancel, cover phase, download/share actions, Back tests; screen catalog in [design 13](13-screen-catalog.md) |
| Web host | wasm build **ok**, `web_phone_shots.py` **PHONE SHOTS OK** (344×882–1440×900), `web_real_smoke.py` **WEB REAL SMOKE OK**, full offline gate **PASS=22 FAIL=0** (platform `.Web`) |
| Android | `run-tests.sh` core tests **51/51**; APK build **ok** (`0.2.100` / versionCode **1100**); manual emulator install/launch and Home → Library → More → Back sanity OK with no crash/FATAL/JNI errors. The older emulator UX runtime script was last recorded **90/90** before the polish pass and still targets retired 5-tab/manage-mode details, so refresh it before relying on it again |
| Server + packages | server unit tests **23/23**, live contract **78/78**, sync **84/84**, ingest **90/90**, acquire **31/31**, local TLS **21/21**, backup **22**, Calibre OK; sync-store **11/11**, egress **3/3**, metadata **8/8** |
| Evidence | `packages/web/evidence/phone-*.png`, `phone-real-*.png`, `real-*.png`, `web-phone-shots.txt`, `web-real-smoke.txt`; `packages/android/artifacts/`; [M38](../measurements/M38-android-bridges-retirement.md), [M40](../measurements/M40-dark-phone-phases-bcd.md), [M41](../measurements/M41-blood-0.0.25-upgrade.md), [design 13](13-screen-catalog.md) |

## 6. Risks and mitigations

- **Cover image path (verified):** Web uses `ExternalSlot`/<img> overlays; Android maps
  external slots to reserved image lanes 961–1024 and uploads decoded covers. Slot URLs are
  tracked so removed/changed slots clear textures and retry state and re-fetch cleanly.
- **Uploads/downloads (verified):** shared `UPLOAD`/`COVER_UPLOAD`/`DOWNLOAD` use the Android
  SAF picker/MediaStore/share host bridge with chunked progress and Cancel; emulator tests cover
  upload, cancel, cover upload, MediaStore save byte equality and the share chooser.
- **Offline expectation:** management screens will fail gracefully when offline; native reader
  and reading-progress sync stay offline. If offline browsing becomes required, add a bounded
  response cache later.
- **Admin power on phone:** destructive actions must keep their existing confirmation steps;
  layout tweaks must not remove safeguards.
- **Workspace flattening:** single root workspace removes nested lockfiles; CI and local scripts
  must use root locks and package-scoped test targets (done in Phase 1).
