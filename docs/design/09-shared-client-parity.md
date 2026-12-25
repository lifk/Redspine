# 09 — Shared Web/Android client and feature parity

**Status:** accepted direction; Phase 1 implemented, Phases 2–5 planned  
**Decision owner:** Redspine maintainer (2026-12-26)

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
- The shared Web screens **replace** the current native Android Library/Settings management
  screens. Native Android keeps pairing, the EPUB/PDF reader, reading-progress sync/offline
  outbox, PDFium/Keystore/JNI bridges and Android layout/Back/inset handling.

Web is a viewing-first/admin UI, not a second reader; Android remains the native reader.

## 2. Target architecture

```text
packages/client  (redspine_client, pure Blood: no std host calls, no ui.web/ui.android deps)
  src/model.blood   state machine, request Outbox, DTO parsing, response handlers
  src/ui.blood      all shared screens: setup/login, dashboard, catalog, work detail,
                    imports, metadata, shelves/libraries, devices, jobs, options, acquisition
  src/model_tests.blood

packages/web     (redspine_web, wasm host)
  src/web.blood     ui.web Surface wrapper + FFI exports (open/step/edit/poll/deliver/covers)
  web/*.js/css      browser DOM host: fetch bridge, file inputs, covers, a11y, scrolling

packages/android (redspine_android + redspine_android_core + redspine_client)
  host/...          C23 NativeActivity + Vulkan + JNI platform bridges
  core/ + abi.blood native pairing, reader, offline reading outbox/sync, PDFium, Keystore
  Android host      drains shared client Outbox via AndroidHttps with bearer token,
                    renders shared UI via ui.android, launches native reader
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

### Phase 2 — Android host adapter for the shared client

- Add `redspine_client` as a dependency of `redspine_android` (client package must not depend
  on `ui.android`/`ui.web`).
- Extend the shared model boot path for device-authenticated mode: Android supplies the paired
  server URL + bearer token and gets user identity without starting a cookie web session.
- Implement an Android outbox runner in `packages/android/abi.blood` (or a small host module):
  drains `outbox.take()`, maps methods/paths/body/CSRF to `http_request` with bearer token,
  streams uploads/downloads where needed, and calls `model.on_response` with the status/body.
- Add `ui.android.Surface<redspine_client.ui.Msg>` wrapper (shared `draw`/`on`) and route
  Android input through it for shared screens.
- Keep native pairing before entering shared UI; keep native reader state/host paths isolated
  from the shared client model; define the Read/Continue handoff message/host event.
- Support shared screens' cover images on Android (external texture slots or a host cover
  resolver), and downloads (native file/save bridge).
- Add server bearer route coverage and tests.

### Phase 3 — Android shell and mobile layout

- Replace native Android Library/Settings management screens with shared screens; keep native
  Pairing and Reader.
- Apply Android layout tweaks: safe-area/edge-to-edge insets, bottom navigation/touch targets
  (`44dp+`), soft keyboard/IME behavior, portrait/landscape, Android Back (close panels then
  pop screen), overflow menus instead of hover-only actions, responsive breakpoints, reduced
  motion.
- Add Read/Continue entry from shared work detail/catalog to the native reader; preserve return
  state and update reading progress on return.

### Phase 4 — Native file/media bridges

- Add Android document picker/upload bridge (JNI `ACTION_OPEN_DOCUMENT`/`GET_CONTENT` or
  equivalent), including chunked upload progress/cancel and cover upload; wire into shared
  client upload/cover-upload messages.
- Add cover image decoding/cache and download/save/share bridge; respect app storage and
  permissions.
- Audit every Web action (including destructive confirmations, metadata claims/locks, option
  keys, acquisition selection, device revoke, sync compact) on Android and add emulator tests.

### Phase 5 — Cleanup, parity verification and retirement

- Remove superseded native Android catalog/settings UI code once shared screens pass all checks;
  keep only pairing, reader, sync/outbox and platform bridges.
- Keep optional offline management cache out of scope unless requested; reader/offline progress
  remains the offline path.
- Verify with the full gate (`scripts/verify-m2.sh`), Android core tests, emulator UX runtime
  (including Back, pairing, reader, upload/download and management screens), Web real smoke and
  targeted visual checks; update README/docs/evidence.

## 5. Verification matrix

| Layer | Tests after Phase 1 | Later phases add |
|---|---|---|
| Shared model/UI | `cd packages/client && blood test src/model_tests.blood --engine vm` (50/50) | Android host adapter tests, bearer auth model tests |
| Web host | wasm build, `web_real_smoke`, full offline gate | shared client screen parity checks |
| Android | `run-tests.sh` core tests (44/44), APK build | emulator UX parity, Back/layout, upload/download |
| Server | live contract/sync/ingest/acquire suites | bearer mutation route tests for newly opened routes |

## 6. Risks and mitigations

- **Cover image path:** Web uses `ExternalSlot`/<img> overlays; Android Vulkan host has numeric
  image slots and no external-texture implementation yet. Either implement external texture
  storage in the vendored Android host or add a shared cover-image abstraction; decide in
  Phase 2 before UI swap.
- **Uploads:** Android has no general document picker bridge yet; implement with JNI/SAF and
  test cancellation/resume before claiming full Web parity.
- **Offline expectation:** management screens will fail gracefully when offline; native reader
  and reading-progress sync stay offline. If offline browsing becomes required, add a bounded
  response cache later.
- **Admin power on phone:** destructive actions must keep their existing confirmation steps;
  layout tweaks must not remove safeguards.
- **Workspace flattening:** single root workspace removes nested lockfiles; CI and local scripts
  must use root locks and package-scoped test targets (done in Phase 1).
