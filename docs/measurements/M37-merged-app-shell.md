# M37 — Merged Web/Android app shell and platform adaptation (Phase 3)

**Date:** 2026-12-26
**Scope:** make the shared `redspine_client` screens the Android app's main view, keep Web and Android on one shell skeleton, detect app vs browser and adapt actions/options, and move Android app settings into the shared Options screen.

## What changed

### Shared shell is the Android main view

- Android no longer opens the native Library/Reading/Settings shell when paired. A paired device opens directly into the shared `redspine_client.ui` **Home** screen; `Library`, manage-mode **Imports**, **Activity**, **Devices** and **Options** are the same shared screens as Web.
- Native Android is now used only for **pairing** (unpaired / auth lost), the **EPUB/PDF reader**, and background reading-progress sync/outbox evidence. Returning from the reader refreshes the shared shell's work detail/overview.
- Main-view navigation uses the shared sidebar/bottom-navigation skeleton on both platforms. Android reserves safe top/bottom padding (32 pt top, 20 pt bottom) for the system bars.
- Hardware Back in the shared shell closes editors/panels/screens in order (work detail → Library, Options → Home, panels → closed); root Back is left to Android.

### App vs browser detection and adaptation

- `redspine_client.model.Platform` (`.Web` / `.AndroidApp`) is set by the host; `Model.begin_device_session` marks Android app sessions and the Web host explicitly selects `.Web`.
- **App-only reader handoff:** shared Home/catalog **Continue** actions and work-detail **Read book / Read** buttons open the native Android reader directly; Web continues to open work detail only. App asset rows replace browser **Download** with **Read** for ready EPUB/PDF assets.
- **App-only Options panel:** `Options → Redspine Reader` shows server/device/app version info, native reader appearance controls (theme, page flow, font size, line spacing, margins, paragraph gap, reset), **App updates** (`Check for updates`, update availability and `Open download`) and **Unpair device**. Reader preferences persist to `redspine.conf` and apply to the native reader; updates use the existing edge release `update.json` check.
- **Adapted labels:** Web keeps **Sign out**; Android shows **Unpair device** and clears the saved pairing/config before returning to native pairing.
- Browser-only upload/download bridge behavior is unchanged (Android uploads/covers/downloads still return the explicit 422 problem message pending Phase 4).

### Android host adapter

- `AppHost` frames the shared surface whenever the device is paired and not in native pairing/reader screens; starts/restarts the device session from saved config or pairing; services shared outbox requests with the bearer token; keeps cover fetching/slot uploads.
- Shared actions are bridged to native behavior: Read/Continue → `OpenBook`, Unpair → `Forget`, app update check/open → native manifest check/ACTION_VIEW, reader prefs → `ReaderPrefs` + config save.
- `status.txt` now carries `shared_*` fields (screen, works, overview, options, devices, pairing code, app update/prefs state) so headless emulator checks can assert the merged shell; existing native reader/pairing fields remain.

## Verification (2026-12-26)

| Check | Result |
|---|---|
| Root `blood check` | **ok** |
| Full offline + Android gate | **PASS=22 FAIL=0** |
| Shared-client model tests | **54/54** (platform adapt, update/read/unpair, reader prefs, handle_back) |
| Android core tests | **45/45** |
| Server tests / live suites | **23/23**, contract **78/78**, sync **84/84**, ingest **90/90**, acquire **31/31** |
| Web wasm + real-browser smoke | rebuilt, **WEB REAL SMOKE OK** (platform Web keeps existing options/actions) |
| Android emulator UX runtime | **38/38** (`UX_RUNTIME_OK checks=38 passed=38`) |
| APK | signed arm64 debug, versionCode **1081**, SHA-256 `2aceed700fee160e25cd062aa34045a5ad650b3ab41c2ef435288c361293a880` |

Emulator evidence: `packages/android/evidence/ux/shots/01-pairing.png`, `02-merged-home.png`,
`03-merged-library.png`, `04-work-detail.png`, `05..11-reader-*.png`, `12-after-reader.png`,
`13-library-progress.png`, `14-home-continue.png`, `15..16-pdf-*.png`,
`17-manage-work-detail.png`, `18..20-options-*.png`, `21-devices.png`,
`22-pairing-code.png`, `23-pairing-after-unpair.png`.
Verified: auto-pair opens shared Home with two books/covers/overview; Library main nav;
shared work detail Read → native EPUB reader → Back returns to work detail with refreshed
progress; Home Continue reading opens the native reader directly; PDF reader entry/Back chain;
manage-mode Options app panel changes native reader theme/font in `redspine.conf`; app update
check reports up-to-date; Devices creates a pairing code through bearer auth (DB 1→2);
Unpair device clears config and returns to native pairing; no crash.

## Known limits / next phases

- Phase 4: native document picker/upload and download/save/share bridges (current 422 boundary).
- Phase 5: retire superseded native Android Catalog/Reading/Settings UI code (still compiled but unreachable), dynamic window-inset query (fixed 32/20 pt padding used now), further touch-target/overflow polish, and update older E2E scripts that still drive the retired native catalog layout.
- Blood v0.0.23 remains pinned; v0.0.24 upgrade is a separate migration.
