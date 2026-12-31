# M63 — Blood v0.0.29 upgrade

**Date:** 2027-01-01  
**Compiler:** Blood v0.0.29 (`blood 0.0.29 (#60aab0c7, store vintage #0a10e4f8)`; release tag commit `e81cbcb1b714fe58b5f7105029795fb684385674`, published 2026-12-31T20:45:43Z)  
**Scope:** Upgrade Redspine from Blood v0.0.28 to v0.0.29 (including the new module/build semantics and first-party package updates), refresh vendored Android UI headers, and re-verify the full local gate.

## Why v0.0.29

- New first-party packages/features now available on the pin: `pkg/epub` (bounded EPUB 2/3 reader + deterministic EPUB 3 writer), `pkg/html` (bounded tolerant HTML parser + flat-arena DOM), `pkg/pdf` Info metadata/page boxes/outline reader, `pkg/s3/sigv4`, RSA/P-256/P-384 operations on `crypto.Crypto`, `std.Log.Sim`, per-target `Ffi.links`, and `--emit staticlib` for `android-arm64`.
- Language/toolchain behavior affecting Redspine: test batches must carry `.Test` (not only `.Leaf`); fetched packages must declare `allow_ffi` for `ui.web`; `zip.Options.validate_paths` now defaults to `true` on read; `std.ffi.CStr` is scope-bound; `ui.UI_SCALE_MAX_MILLI` raised to 2000 with `UI_SCALE_PANEL_MAX_MILLI` 1600; `View.editor` unified (no Redspine code used the removed forms).
- No behavioral regressions observed in the existing client/server/sync/ingest/egress/metadata/Android suites.

## Upgrade changes applied

### Toolchain, lock and manifests

- `.blood-version` `0.0.28` → `0.0.29`; `workspace.blood` `toolchain: "0.0.29"`.
- `package.lock` refreshed with `BLOOD_TOOLCHAIN=local blood pkg update`; 25 direct/transitive first-party packages moved to tag `v0.0.29` / commit `e81cbcb` (including `ui`, `ui.android`, `ui.web`, `pdf`, `image`, `html`, `http`, `bsqlite`, `sql.sqlite`, `zip`, `xml`).
- Added `allow_ffi: true` to `ui.web` dependencies in `packages/web/package.blood` and `spikes/s5-web/package.blood` (new v0.0.29 authority requirement; `blood pkg update` refused without it).
- Updated production/test batch declarations in 9 packages (`packages/{server,sync-store,egress,egress_tls,metadata,protocol,epub,client,android/core}/package.blood`) from `marks: [.Leaf]` to `marks: [.Test, .Leaf]`; v0.0.29 otherwise loads test files during production `blood build` (Android/server builds failed on test-only `verify` imports before this).

### Vendored Android UI host

- Refreshed `packages/android/host/pkg/ui/{ui_clips.h,ui_host_abi.h,ui_host_abi_gen.h}` from v0.0.29 `pkg/ui` (window host ABI 60 → 62 functions, clip snap coverage, scale caps/constants). Upstream `ui.android` C host files and `AndroidApp.h` were unchanged between v0.0.28 and v0.0.29; upstream Java `BloodView.java`/`BloodEditor.java` changes are not used by Redspine's own NativeActivity/Java bridge. Redspine's vendored custom host files (`native_activity.c`, `image_store.h`, `vulkan_android.c`, `text_android.c`) remain intact.
- Remaining v0.0.29 notes reviewed: `zip.Options.validate_paths: true` is now the default and existing CBZ/acquire archive code/tests pass with it enabled; `kdf.blood` `std.ffi.CStr` uses stay inside their `std.mem.Arena` provide blocks; no `Ffi.common/linux` → `Ffi.links` rewrite was required (legacy sections remain accepted).

### Gate and docs

- Updated `scripts/verify-m2.sh` / `scripts/make-release.sh` pin diagnostics, `THIRD_PARTY_NOTICES.md`, `docs/DEVELOPMENT.md`, `docs/agents/blood-reference.md` and `AGENTS.md` to v0.0.29.

## Files

- Root/upgrade: `.blood-version`, `workspace.blood`, `package.lock`, `AGENTS.md`, `THIRD_PARTY_NOTICES.md`, `docs/DEVELOPMENT.md`, `docs/agents/blood-reference.md`, `scripts/verify-m2.sh`, `scripts/make-release.sh`.
- Package manifests: `packages/{web,server,sync-store,egress,egress_tls,metadata,protocol,epub,client,android/core}/package.blood`, `spikes/s5-web/package.blood`.
- Android headers: `packages/android/host/pkg/ui/{ui_clips.h,ui_host_abi.h,ui_host_abi_gen.h}`.
- Rebuilt artifacts: `packages/web/web/surface.wasm`, `packages/android/artifacts/*` (APK 0.2.214).

## Verification (2027-01-01, Blood v0.0.29)

| Check | Result |
|---|---|
| Root `blood check` | **ok** |
| Client model tests | **157/157** |
| Server tests | **92/92** |
| Sync-store / protocol / epub tests | **15/15**, **3/3**, **2/2** |
| Egress / egress_tls / metadata tests | **8/8**, **1/1**, **8/8** |
| Android core tests | **57/57** |
| `blood lint --format=compact` | exit 0 (existing baseline advice only) |
| Live contract / sync / ingest / acquire | **78/78**, **86/86**, **120/120**, **33/33** |
| Backup restore / Calibre import | **27 checks**, **3 works** |
| Live TLS egress | **21/21** |
| Web real smoke | **OK** (one timeout on first full-gate run at import save; passed standalone and on rerun with same env) |
| Web wasm rebuild | **ok** — `surface.wasm` 4,231,232 bytes |
| Android arm64 cdylib + APK | **ok** — **0.2.214** / versionCode **1214**, SHA-256 `bba763e653cbdb0485ad6b18cabfd1f56db79164acd67a06eb90ff8029ec084b` |
| Agent docs check | **ok** (links=457, migrations=24, env=34, research note 25) |

## Known limits / follow-ups

- The web real smoke produced one transient 25 s timeout waiting for `Saved import metadata` during the first full-gate run; standalone runs with the same env passed. Treat as a pre-existing browser-smoke timing race to harden (wait for input/commit settle or retry click) during the next Web work.
- `blood lint` baseline advice now includes new 0.0.29 rules; no errors, no gate failure.
- Next work belongs to the v0.0.29 + research 24/25 opportunity program: adopt community packages (Heme/image, security/Argon2/XChaCha, backup/SQLite tooling, EXIF/URL helpers), move Android JobService/ImgQ logic out of Java/C, reduce client hand-written JSON parsing, and shrink Web host JS toward shared `redspine_client` semantics.
