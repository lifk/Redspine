# M41 — Blood v0.0.25 upgrade

**Date:** 2026-12-27  
**Compiler:** Blood v0.0.25 (`blood 0.0.25 (store vintage #e480e909)`; release commit `427981f4d5a53da52eaa1f70b75170bd23c2de46`; Linux x86-64 archive SHA-256 `0c5e90877eda2a174500dbe02f37b35b0c5e771a7e60919b3eb42cb517fd7e84`)  
**Scope:** jump from Blood v0.0.23 to v0.0.25 (via the v0.0.24 migration rules and fixes), refresh root/nested package locks and the vendored Android C23/Vulkan host, and clear the v0.0.24 ownership fallout exposed by Blood Bank.

## Why v0.0.25

- **v0.0.25** (2026-12-27T06:47Z) is a targeted patch over v0.0.24 (29 commits; 1,055 ahead of v0.0.23) with **no new breaking changes**: loop-body temporary `view_escapes` false-positive fix (#8147/#8021), cold-check performance (#8148), test-batch `test_caps` honors (#8143), ThinLTO cold trap globals (#8352), batched query/check layout demands (#8367), and API-diff baseline (#8331).
- v0.0.24's ownership rules still apply from v0.0.23 (clone owned parts from borrows; read-only result writes use `.view_of_mut()`; external `@derive` grants; raw `std.tasks.Tasks` restrictions; `pkg/ui` split into `pkg/motion`/`pkg/color`/`pkg/gpu`; `http.Pool`/`FetchRequest` removed; `CACHE_FORMAT` 37).
- Blood Bank re-indexed 2026-12-27T00:32Z on 0.0.24 showed `redspine_sync_store` failing `view_escapes` at `persist.blood:520`; fixing that ownership issue was required for the upgrade.

## Changes applied

### Compiler pin, toolchain, locks and migration

- `.blood-version` bumped `0.0.23` → `0.0.25`; `workspace.blood` pinned with `toolchain: "0.0.25"`.
- Root `package.lock` and nested locks (`spikes/s4-android`, `spikes/s4-android/core`, `spikes/s5-web/fallback`) refreshed by v0.0.25 `blood pkg update` to commit `427981f4d5a5` / `refs/tags/v0.0.25`; adds locked `color`, `gpu`, `motion` dependencies.
- `blood rewrite --to 0.0.24 --from 0.0.23` preview reported **0 source files would change** and 53 notes; every note was a false positive on `Vec`/`Map.clear`, `std.sys.Net.send`, `TlsNative.close`, or scoped-id `.child(...)` (no real `http.Pool`, `http.TraceContext`, or `ui.motion` uses). No rewrites applied.
- **Ownership fixes** (the only v0.0.25 check refusals):
  - `packages/sync-store/src/persist.blood`: clone borrowed `row` string fields (`op_id`, `op_type`, `hlc`, `payload_json`) when building `SyncOpRow` in `load_pull_page`.
  - `spikes/d1-store/src/store.blood`: clone `r.checksum` when inserting the migration checksum into `applied`.
- Root `blood check` under v0.0.25: `ok: check`; no other source edits needed.

### Vendored Android host (v0.0.25)

- Refreshed `packages/android/host/pkg/ui/**` from upstream tag v0.0.25, preserving Redspine's local hooks:
  - native touch fling/inertia (`touch_velocity_dp_s`, `fling_active`, Choreographer scroll frames);
  - external texture slots `blood_ui_upload_external_pixels` / `blood_ui_clear_external_texture` and `android_image_put_slot`;
  - `blood_ui_capabilities/adopt/panel_origin/set_theme/set_min_size` WindowHost stubs;
  - serif `Typeface` face slot for native reader typography.
- Upstream v0.0.25 host changes brought in: keyboard show-rejection tracking/reset sequences in `native_activity.c`, text atlas/android improvements, card/quad/text shader updates, Vulkan renderer/text updates, and refreshed `ui_host_abi.h` / `mac/ui_types.h` headers. Upstream-only test-stub/README files were left out of the production vendor tree.

### Docs and scripts

- Updated `scripts/verify-m2.sh` required-toolchain message, `THIRD_PARTY_NOTICES.md` pinned version, `docs/agents/blood-reference.md`, `AGENTS.md`, and measurements index.
- Added this M41 record; no app behavior or API changes beyond the two ownership clones and host refresh.

## Verification (2026-12-27)

| Check | Result |
|---|---|
| Root `blood check` (v0.0.25) | **ok** |
| Shared-client model tests | **61/61** |
| Server tests | **23/23** |
| Sync-store tests | **11/11** |
| Metadata tests | **8/8** |
| Egress tests | **3/3** |
| Android core tests | **45/45** |
| Web wasm build | **ok** (v0.0.25) |
| Web real-browser smoke | **WEB REAL SMOKE OK** with `REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1` |
| Android emulator UX runtime | **90/90** (`UX_RUNTIME_OK checks=90 passed=90`, upgraded APK) |
| Package install smoke | **PACKAGE_SMOKE_OK packages=4** on pushed commit `8382f87` (`redspine_android_core`, `redspine_sync_store`, `redspine_web`, `redspine_android`; app external check skipped by design) |
| APK | signed arm64 debug, versionCode **1087** (Blood v0.0.25), SHA-256 `9e84a17557448a364c0ef13c09f721a9a1f384496fe5b79c62d2b10742e799e5` |

## Evidence

- Android emulator shots/log: `packages/android/evidence/ux/shots/`, `ux-runtime-test.txt`.
- Web real-smoke evidence: `packages/web/evidence/`, `web-real-smoke.txt`.
- Lock/toolchain diffs: `.blood-version`, `workspace.blood`, root and nested `package.lock`.
- Upgrade research context: [research 15](../research/15-blood-ecosystem-2026-12-27.md), [research 13](../research/13-blood-ecosystem-2026-12-26.md).

## Known limits / follow-ups

- Package smoke passed **4/4** on pushed commit `8382f87`; Blood Bank re-index is asynchronous, so confirm `redspine_sync_store` moves from fails to works on the next Bank index. The known `redspine_android` external `Pdfium` `.Unsafe` capability failure is unchanged (package smoke skips the app's external check by design; local signed APK build does not exercise it).
- Existing `blood lint` warnings (pre-existing needless clones, silent catch arms, unused needs) were not mass-fixed in this upgrade; `blood check` and `blood test` are the required gates.
- The full offline `verify-m2.sh` gate was not rerun end-to-end for M41; focused upgrade tests, Web wasm/real-browser smoke and the Android emulator UX suite were run instead (the prior full M38 gate remains PASS=22).
