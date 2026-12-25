# M35 — Blood v0.0.23 upgrade, vendored HTML5 parser and external package smoke

**Date:** 2026-12-25  
**Compiler:** Blood v0.0.23 (`blood 0.0.23 (#304e45c1, store vintage #ce5d0f30)`; release commit `f3fc22cb0beab5bef698feaf274a7d472deb61af`; Linux x86-64 archive SHA-256 `22bc7b4896607dfc0d69dab91db54416b94367b81646e77d12054f682866ec9a`)  
**Status:** verified locally: offline gate **22/22**, full public gate **23/23**, package smoke **4/4**.  
**Scope:** jump from Blood v0.0.21 to the latest v0.0.23, refresh every package lock and the vendored Android C23/Vulkan host, migrate the community HTML5 parser to the consolidated `adonm/blood-web` source, fix external package installation, and apply the low-risk follow-ups from research notes 08, 09 and 11.

## Why v0.0.23

- **v0.0.22** (2026-12-24T05:33Z) added cross-package `priv` field enforcement, bsqlite/Fs identity hardening, TLS/IPv4 hardening, Android editor/insets/font-asset/accessibility fixes, and new `pkg/http` Hpack errors.
- **v0.0.23** (2026-12-25T08:48Z) adds compiler/codegen fixes, Android `blood_cnfds_t`/raw-syscall gates, workspace cache relocation, external-namespace checks and scoped dot-call dependency checks. It is the latest stable tag at check time (no newer tag).
- v0.0.23 moves the default workspace store from `<repo>/.blood/` to `<cache>/v1/ws/...` (`~/.cache/blood` on Linux), raises `OLDEST_CHECKOUT_PIN` to `0.0.23`, and bumps cache vintage.

## Changes applied

### Compiler pin, locks and breaking fixes

- `.blood-version` bumped `0.0.21` → `0.0.23`.
- Root `package.lock`, Android workspace/core locks, and every spike lock refreshed to tag `v0.0.23` / commit `f3fc22cb0bea` (the `s4-android` and nested spike locks were refreshed from the resolver's canonical lock entries where local workspace grants would otherwise block standalone `pkg update`).
- Fixed the only v0.0.23 `sealed_field_read` errors: `packages/server/src/covers.blood` now reads PDF arena fields through the public `pdf.ObjArena.{pool,items,entries}` accessors instead of private fields.
- Verified the v0.0.22/v0.0.23 breaking list against the tree: no uses of removed APIs, `HpackError` matches compile, custom `std.sys.Fs` layers unaffected; `pkg fetch` refreshed Git receipts.

### Vendored Android host (v0.0.23)

- Refreshed `packages/android/host/pkg/ui/**` from v0.0.23, including the new `font_assets.h`, `view_jni.inc`, card shader/spirv files, updated `AndroidApp.h`, renderer, text atlas, Vulkan, shaders and shared headers.
- Re-applied Redspine's local hooks on top of upstream v0.0.23 `native_activity.c`:
  - native touch fling/inertia (`touch_velocity_dp_s`, Choreographer fling dispatch) — upstream v0.0.23 still has no touch fling;
  - `blood_ui_capabilities/adopt/panel_origin/set_theme/set_min_size` WindowHost stubs used by `ui.Window.adopt` image uploads;
  - `ANativeActivity_onCreate` bridge hook `redspine_android_platform_set_vm` for the HTTPS/Keystore JNI shims.
- `view_jni.inc` is only compiled under `BLOOD_ANDROID_VIEW`, so the NativeActivity build remains unchanged in shape.

### Community follow-ups from notes 08/09/11

- **Migrated the archived `adonm/blood-html` v0.3.0 dependency** to the consolidated `adonm/blood-web` v0.11.0 `pkg/html` (package version 0.9.0, Apache-2.0). It is vendored as the pure-Blood workspace package `packages/android/vendor/blood_html` (3 source files + upstream `LICENSE`; namespace renamed `html` → `blood_html` to avoid colliding with Blood's built-in template `pkg/html`). `packages/android/core/dom.blood` now uses `blood_html`, and the XHTML regression test also checks `&copy;` and numeric `&#x20AC;` entity decoding.
- **Fixed `redspine_android` external installation / Blood Bank `no-install`:** the repository root `workspace.blood` now lists `packages/android`, `packages/android/core` and `packages/android/vendor/blood_html`, so a fetched monorepo subdirectory resolves its `redspine_android_core` and `blood_html` workspace siblings. The external Git html dependency was removed (no package-name conflict with `pkg/http`'s built-in `html`).
- **Added `scripts/package_smoke.py`** mirroring Blood Bank's `pkg add github:lifk/Redspine@<sha> --path <package>` checks for `redspine_android_core`, `redspine_sync_store`, `redspine_web` and `redspine_android`, followed by `blood check` in each throwaway project. CI runs it on push events (when the commit exists on GitHub).
- **CI cache paths** in `ci.yml`, `preview.yml` and `release.yml` updated from repo-local `.blood/` paths to `~/.cache/blood`, matching Blood v0.0.23's cache relocation.
- **Housekeeping:** `THIRD_PARTY_NOTICES.md` updated for Blood v0.0.23 and the vendored Apache-2.0 `blood_html` source; scripts report v0.0.23; archived `blood-html`/`markitdown-blood` references in research notes point at `adonm/blood-web` and `pcstyleorg/bloody-markitdown`; `blood-pdf` version note updated to v0.2.7.

## Still open (larger follow-ups, not applied here)

- Process-isolated ingest worker/crash test harness (research 08 P0 #1) remains a separate security milestone.
- Adopting `blood-web` `pkg/css`/`pkg/layout` into reader flow layout and benchmarking `adonm/blood-bm25` against `spike_store` ranking remain separate spikes.
- Physical foldable/Android device runtime suites and `scripts/package_smoke.py` against the pushed commit are run after commit/push (see verification log below).

## Verification

- `blood check` at repository root: `ok: check` (includes server, web, sync-store, metadata, egress, Android and vendored HTML packages).
- Targeted tests under Blood v0.0.23: sync-store **11/11**, server **22/22**, Web VM **50/50**, metadata **8/8**, egress **3/3**.
- Android core tests (`packages/android/run-tests.sh`): **42/42**; signed debug APK built with updated vendored host (`versionCode 1070`).
- Offline gate with Android: `REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 bash scripts/verify-m2.sh` → **PASS=22 FAIL=0** (logs: `/tmp/redspine-m2-20261225-111924`): root check, sync-store 11/11, server 22/22, egress 3/3 + local TLS 21/21, server contract 78/78, sync 84/84, ingest 90/90, acquire 31/31, backup 22 checks, Calibre OK, Web real smoke OK, Android core 42/42 + APK build OK.
- Package install smoke against pushed commit `d8a114e`: `python3 scripts/package_smoke.py --ref d8a114e` → **PACKAGE_SMOKE_OK packages=4** (`redspine_android_core`, `redspine_sync_store`, `redspine_web`, `redspine_android` all `pkg add` into throwaway projects; library packages also `blood check` clean; the Android app package resolves `redspine_android_core` and its platform service providers are root-app-only by design). The smoke script supplies the grants/callbacks Blood v0.0.23 now requires on `pkg add`.
- Full public gate: `bash scripts/verify-m2.sh` → **PASS=23 FAIL=0** (logs: `/tmp/redspine-m2-20261225-112640`): egress TLS 25/25 (1 public skip), server contract 78/78, sync 84/84, ingest 90/90, acquire 31/31, backup 22 checks, Calibre OK, metadata live 11/11, Web real smoke OK, Android tests 42/42 + APK build OK.