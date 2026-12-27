# M38 — Android native media bridges and retirement of native management UI (Phases 4–5)

**Date:** 2026-12-27  
**Scope:** complete shared Web/Android parity Phases 4–5: native document/cover picker and
chunked upload progress/cancel, MediaStore download/save/share, cover slot lifecycle, full
management-action audit on Android, retirement of the superseded native Catalog/Reading/Settings
UI, and shared-shell updates to the older emulator E2E scripts.

## What changed

### Android host bridge and media actions

- **`RedspineActivity extends NativeActivity`** (`packages/android/android/java/dev/luis/redspine/app/RedspineActivity.java`,
  compiled to `classes.dex`; `hasCode="true"`, manifest activity `.RedspineActivity`). The Java
  class has no UI: it handles `ACTION_OPEN_DOCUMENT` (with `ACTION_GET_CONTENT` fallback) for
  EPUB/PDF and images, enforces 32 MiB book / 2 MiB cover limits, writes `files/bridge_pick.bin`
  + metadata polled over JNI, saves downloads to MediaStore `Downloads/Redspine` (API 29+) with
  app-external fallback, and opens the `ACTION_SEND` share chooser with `ClipData` grant.
- **C/JNI shim** (`android_platform_shim.c`) adds picker/save/share JNI calls and HTTPS request
  body content-type/extra headers.
- **ABI media state machine** (`abi.blood`): `MediaStage`
  `None/PickingBook/UploadingBook/CompletingBook/AnalyzingBook/PickingCover/UploadingCover`;
  book upload uses `POST /api/v1/uploads`, chunked `PUT` with `Content-Range`, `POST /complete`
  and async import polling; Cancel calls `DELETE /uploads/{id}` and reports `Upload canceled`.
  Cover picks upload through the shared work cover panel and refresh the preview.
- **Download/share actions** fetch the asset with the paired device bearer token into app cache,
  save via MediaStore and expose `Share` only after the saved URI matches the current asset;
  notices report `Saved <name> to Downloads`.
- **Cover slot lifecycle:** `client_cover_slots` tracks `slot|url`; removed/changed slots clear
  external textures and retry markers so covers refetch cleanly.
- **Shared client model/UI** (`packages/client/src/model.blood`, `ui.blood`,
  `model_tests.blood`): upload progress/phase/filename/cancel state and Cancel control; cover
  phase; download name/mime/saved URI/share state; mobile asset actions Read/Download/Share;
  audit/status text for upload/cover/download/imports/metadata/options/devices/sync/acq/jobs;
  model tests now **56/56**.

### Phase 5 cleanup and shared-shell retry

- Removed native Catalog/Reading/Settings draw branches and superseded UI helpers from
  `packages/android/core/app.blood`; native `Screen` is `Pairing/Main/Reader`. Android keeps
  only pairing, native EPUB/PDF reader, reading sync/outbox and platform bridges.
- Shared-shell requests (for example shared Refresh) also trigger retry of queued native reading
  outbox operations when online.
- Older emulator E2E scripts updated to use shared Library/work detail Read entry, shared topbar
  Refresh for outbox retry, and shared Options Unpair instead of retired native catalog buttons:
  `runtime_test.py`, `reader_runtime_test.py`, `pdf_runtime_test.py`, `tls_runtime_test.py`.

### Emulator parity audit added to `ux_runtime_test.py`

Covers: shared Compact sync log; seeded second device refresh + Revoke device + rejected revoked
bearer; Options Amazon toggle + Google Books API key save with no key leak in status/options;
document-picker EPUB upload → needs_review import; cover file picker upload → changed server
cover image; MediaStore download byte equality + share chooser; metadata Re-enrich → Accept claim
→ Unlock with server lock verification; two-step delete confirm/cancel + confirmed delete;
large-file upload progress + Cancel + canceled upload session; acquisition search via mock TLS
IRC/DCC → result selection → staged `The Quiet River.epub` import.

## Verification (2026-12-27)

| Check | Result |
|---|---|
| Root `blood check` | **ok** |
| Full offline + Android gate (`REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 bash scripts/verify-m2.sh`) | **PASS=22 FAIL=0** |
| Server tests / live suites | **23/23**; contract **78/78**, sync **84/84**, ingest **90/90**, acquire **31/31**, egress live TLS **21/21**, backup **22 checks**, Calibre **18 checks** |
| Shared-client model tests | **56/56** (upload progress/cancel, cover phase, download/share actions, platform adaptation) |
| Android core tests | **45/45** |
| Web wasm + real-browser smoke | rebuilt; **WEB REAL SMOKE OK** |
| Android emulator UX runtime | **75/75** (`UX_RUNTIME_OK checks=75 passed=75`) covering shared shell/reader, upload/cancel, cover upload, download/share, metadata claims/locks, Options keys, delete confirm, acquisition selection, device revoke, sync compact, Unpair |
| APK | signed arm64 debug, versionCode **1082** (Blood v0.0.23), SHA-256 `ef7fd6f69728439ba04cd7782a39ba9bcd86308e84fac2a44540443b526a0d98` |
| Visual checks | new emulator shots reviewed: revoked device notice, Options saved/key configured, distinct uploaded cover, system share chooser, upload progress/Cancel, acquisition results and staged import |

## Evidence

Emulator UX shots: `packages/android/evidence/ux/shots/01..23` (existing shell/reader/pairing)
plus `24-device-revoked.png`, `25-options-edit-keys.png`, `26-options-saved.png`,
`27-upload-complete.png`, `28-cover-uploaded.png`, `29-download-saved.png`,
`30-share-chooser.png`, `31-metadata-accepted.png`, `32-delete-confirm.png`,
`33-upload-progress.png`, `34-acquisition-results.png`, `35-acquisition-staged.png`;
log in `packages/android/evidence/ux/ux-runtime-test.txt`.

## Known limits / follow-ups

- Management screens remain online-only by product decision; native reader/progress outbox stay
  offline and retry through shared shell activity or reader actions.
- Dynamic window-inset query (fixed 32/20 pt padding), physical-device testing and additional
  PDF/touch polish remain follow-ups outside parity Phases 4–5.
- The older native-reader E2E scripts (`reader_runtime_test.py`, `pdf_runtime_test.py`,
  `tls_runtime_test.py`) still carry pre-M28 native reader-chrome coordinates beyond the shared
  shell entry that was updated here; the verified parity/reader/PDF coverage is
  `ux_runtime_test.py`. `runtime_test.py` was updated for shared-shell Home/Library/Refresh/
  rotation/Unpair and passed those checks, then stopped at the legacy native pairing typed-field
  step after Unpair during this pass.
- Blood remains pinned to **0.0.23**; v0.0.24 needs a separate migration/upgrade.
