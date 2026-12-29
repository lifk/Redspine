# M42 — Blood v0.0.26 upgrade

**Date:** 2026-12-29  
**Compiler:** Blood v0.0.26 (`blood 0.0.26 (#9278c48e, store vintage #33f2e756)`; release commit `5e39bf1df33b6f948a10ad29dc8060682bf0233d`)  
**Scope:** upgrade from Blood v0.0.25 to v0.0.26, refresh root/nested package locks, adapt manifests and CLI program roots to v0.0.26's stricter dependency/FFI rules, and refresh the vendored Android host/headers.

## Why v0.0.26

- **v0.0.26** (2026-12-28T19:13:20Z) is a broad compiler/stdlib/package release, not a patch: 1,695 commits ahead of v0.0.25.
- Breaking/silent changes: `{ CONST }` patterns always bind a local (#7118); `wyhash`/`WyHash` digest changes and `kv` SST v4; `std.bytes.Writer` dropped; `std.Storable` generic bounds; `blood daemon` removed; package/enum renames; `CACHE_FORMAT` 43 / `WIRE_VERSION` 32 / `FORM_VERSION` 5 / `hot_state_abi` v13; undeclared cross-package refs rejected; dependency-package `main`s cannot carry `needs` or provide Host/FFI (program-root rule).
- Highlights adopted/available: `tls.Tls`/`crypto.Crypto` and Linux OpenSSL 3 backends, Brotli, OTLP/gRPC, `Image16`/TGA/TIFF, `pkg search`, auto-fetch deps. `dev` still carries post-release changes — stay on the v0.0.26 tag.

## Changes applied

### Compiler pin, lockfile and migration

- `.blood-version` bumped `0.0.25` → `0.0.26`; `workspace.blood` pinned `toolchain: "0.0.26"`; local default toolchain moved to 0.0.26.
- Root `package.lock` refreshed by `blood pkg update` to tag `v0.0.26` / commit `5e39bf1df33b`; standalone spike locks `spikes/s4-android/package.lock` and `spikes/s5-web/fallback/package.lock` refreshed too.
- `blood rewrite --to 0.0.26 --from 0.0.25 --apply` reported **0 files changed** and 465 notes (false-positive `sql.Db`/`Odometer`/`FieldSelection`/`ClientError`/`HttpHeader`/`sql.Error` warnings; no rewrite needed).

### Manifest, wiring and root CLI adaptation

- Added explicit workspace deps required by v0.0.26's undeclared-reference rejection: `motion` for `redspine_client` and `redspine_android_core`, `redspine_egress` for `redspine_server`, `sql` for `spike_integration`.
- Fixed scalar map-view ownership in `packages/server/src/duplicates.blood` and `export.blood` (`.to_owned()` → `.clone()` for `u64` map values).
- Added root CLI wrapper package `packages/cli` (`redspine_cli`) with programs `redspine_cli.egress.main`, `redspine_cli.metadata.main`, and `redspine_cli.pdf.main`. v0.0.26 rejects a dependency package's `main` carrying `needs`/providing extern services, and `redspine_egress`/`redspine_metadata`/`spike_pdf` are workspace library deps. Their CLI bodies moved to `pub fn cli_main(...)`; wrappers provide `TlsNative`/`PdfiumLib` + `PdfiumRasterizer` at a true program root.
- Updated `scripts/verify-m2.sh`, `spikes/run-all.sh`, and `scripts/make-release.sh` to build the new targets and name v0.0.26.

### Vendored Android host and headers (v0.0.26)

- Refreshed `packages/android/host/pkg/ui/android/host/` from upstream `ui.android` v0.0.26 (`native_activity.c`, `text_android.c/.h`, `text_atlas_android.c`, `view_jni.inc`, `vulkan_android.c/.h`, `vulkan_text_android.c`) and headers `ui_clips.h`, `ui_host_abi.h`, `ui_ime.h` from `pkg/ui` v0.0.26.
- Preserved Redspine local hooks through a 3-way merge: touch fling/inertia, pinch/double-tap-hold zoom bridge, external texture slots and image-store allocation, serif face slot/weights, reduce-motion JNI flag, and headless `WindowHost`/`ui.Window.adopt` stubs.
- New upstream v0.0.26 host features merged: `blood_android_set_wake_delay`/`set_frame_rate`, `view_presented` tracking, text/font/atlas updates, growable `UiImeBuf` queues, `ui_run_line_pitch`/`ui_line_inset` clip helpers, `UI_CAP_QUAD_FROST`, `UI_EV_HIDDEN`.

### Docs and scripts

- Updated `docs/agents/blood-reference.md`, `AGENTS.md`, `docs/DEVELOPMENT.md`, `docs/decisions.md`, `docs/design/{01,03,04,05,07,08,10,15}`, `THIRD_PARTY_NOTICES.md`, and `docs/measurements/README.md`; added this M42 record. Roadmap item 4.5 is `[DONE]`.

## Verification (2026-12-29, Blood v0.0.26)

| Check | Result |
|---|---|
| Root `blood check` | **ok** |
| `blood rewrite --to 0.0.26 --from 0.0.25 --apply` | **0 files changed**, 465 false-positive notes |
| Full offline gate (`REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 REDSPINE_SKIP_ANDROID=1 bash scripts/verify-m2.sh`) | **PASS=20 FAIL=0** |
| Client model tests | **119/119** |
| Server tests | **68/68** |
| Sync-store tests | **11/11** |
| Egress tests / live TLS | **4/4** / **21/21** |
| Metadata tests | **8/8** |
| Live server contract / sync / ingest / acquisition | **78 / 86 / 120 / 33** passed |
| Backup restore/GC / Calibre import | **26 checks** / **3 works** |
| Web real-browser smoke | **WEB REAL SMOKE OK** |
| Server / web wasm / CLI builds | **ok** (`redspine_cli.egress.main`, `redspine_cli.metadata.main`, `redspine_cli.pdf.main`) |
| Android core tests | **56/56** |
| Android arm64 cdylib + APK build | **ok** (`build-apk.sh`, pre-commit version 0.2.138 / versionCode 1138; local validation only, artifacts unchanged) |

## Evidence

- Root/nested lock diffs: `package.lock`, `spikes/s4-android/package.lock`, `spikes/s5-web/fallback/package.lock`.
- Android host diff: `packages/android/host/pkg/ui/`.
- Web wasm rebuilt: `packages/web/web/surface.wasm`.
- Upgrade context: [research 17](../research/17-blood-ecosystem-2026-12-29.md), [M41](M41-blood-0.0.25-upgrade.md).

## Known limits / follow-ups

- Android emulator UX/reader runtime suites were not rerun in this milestone (no headless AVD run); the APK/C host built and core tests passed, and CI rebuilds the APK on push.
- The upstream `dev` branch has post-v0.0.26 changes; stay pinned to the v0.0.26 tag.
