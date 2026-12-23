# M25 — Blood v0.0.21 upgrade, vendored Android host refresh and community donor adoption

**Date:** 2026-12-24  
**Compiler:** Blood v0.0.21 (`blood 0.0.21 (#ecd70744, store vintage #84dcf744)`; release archive `d04da5052614a835d88a8b8f8e6a49d1a0351bdb8d20b0428f71d397247ab53c`)  
**Scope:** upgrade the pinned compiler from v0.0.19 to v0.0.21, refresh every Blood `package.lock`, refresh the vendored Android C23/Vulkan host, keep the feature work already on `main`, and pull in useful community work from `docs/research/09-blood-ecosystem-2026-12-24.md`.  
**Result:** `REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 bash scripts/verify-m2.sh` → **PASS=22, FAIL=0** (Android core tests + APK build included; public-network checks skipped). Android PDF emulator runtime suite **47/47**.

---

## 1. Compiler and locks

- `.blood-version` bumped `0.0.19` → `0.0.21`.
- Root `package.lock` and every nested/spike lock refreshed to tag `v0.0.21`, commit `37743b769c9addf5c6ed0357caede6d6e8979992` (19 Blood deps in the root workspace, 10 in the Android workspace, plus spike locks).
- Breaking-change check: no uses of removed `std.sync.Mutex.with_try`, `std.meta.value_stack` or removed low-level package APIs. `sql.sqlite.Memory` tests in `packages/sync-store` and `spikes/d1-store` now provide `std.sys.Clock.Live` as v0.0.20+ requires (`packages/sync-store/src/persist_tests.blood`, `spikes/d1-store/src/{store,search}_tests.blood`).
- Updated scripts/docs that reported the old toolchain version; no product code depends on the version string.
- **Upstream caveat (open issue #229):** v0.0.21's hardened external-package flags (`-fno-gnu-inline-asm`) reject `pkg/ui/linux/ui_linux.h`'s `UI_LINUX_DEP_LIB` inline asm when `ui` is consumed as an external `.Blood` dependency. This blocks a bare root `blood test` on Linux (web model packages pull `ui`); the shipped verification script runs `blood check`, targeted package tests and the wasm build instead, all of which pass. Track upstream #229; do not mask it by disabling the hardening.

## 2. Vendored Android host (v0.0.21)

Refreshed `packages/android/host/pkg/ui/**` from upstream v0.0.21:

- New upstream Android host: native image store/renderer (`image_store.h`, image lane in `vulkan_android.c`, `blood_ui_image`/`blood_ui_image_release`), native icon/triangle/stroke lanes, text wrapping/atlas fixes (#1635/#1697/#1725), drag/focus fixes, printable keys/IME/Back improvements (#358/#820/#825/#824), `ui_icons.h`, updated `AndroidApp.h` request bits and shaders/renderer API.
- Removed Redspine's temporary custom image-pass patch (`vulkan_image_android.{c,h}`, `shaders/image.{frag,vert}`, `shaders_image_spv.h`); the PDF page image now rides upstream's image store and Vulkan image pipeline.
- Kept the local Redspine-only hooks in `native_activity.c`: the bridge symbol rename (`ANativeActivity_onCreate` → `blood_redspine_native_activity_on_create` + `host/bridge.c`), the minimal `WindowHost` adopt/capabilities/theme/min-size/panel-origin stubs needed by `ui.Window.adopt` for image upload, and the `redspine_android_platform_set_vm` hook for the HTTPS/Keystore JNI shims. The old custom printable-key helper was removed (upstream v0.0.21 covers printable/HID keys).
- `packages/android/package.blood` drops `vulkan_image_android.c` from `c_sources` and now refers to `redspine_android_core` by workspace name rather than `.Path` (Blood Bank installability finding).

## 3. Community donor adoption and packaging

- **Adopted `adonm/blood-html` v0.3.0** (Apache-2.0, pure Blood `caps: []`, 35/35 tests on v0.0.21; pinned in `packages/android/{package.lock,core/package.lock}`). Added `redspine_android_core.dom.parse_xhtml` as an adapter over the WHATWG HTML5 parser and switched EPUB XHTML content/nav parsing (`epub.blood`, `flow.blood`) to it; XML metadata containers (container/OPF/NCX) still use `pkg/xml`. Added a malformed-XHTML/entity regression test; Android core tests are now **33/33**. Third-party notice added.
- **Evaluated against v0.0.21** (all pass locally after lock refresh, held as next-step donors): `adonm/blood-css` 53/53, `adonm/blood-layout` 57/57, `adonm/blood-bm25` 11/11, `andcross-studio/blood-note` 19/19.
- **Blood Bank findings fixed:** `packages/android/core` engine namespaces are now under `redspine_android_core.*` (formerly `spike_reader.*`); `packages/android` references its core package by locked name; `spike_sync` declares `caps: [.Stdio]` and its dependents grant it.
- **Pre-existing verification drift fixed:** server live test expected the old 12 h session cookie `Max-Age=43200` while the product intentionally moved to 30-day persistent sessions (`Max-Age=2592000`); updated the live test and current design/results references. Android PDF runtime taps updated for the post-M23 card/header layout (Read button now in the 2-column card, Library header button at top, PDF tools at the new rows).

## 4. Verification evidence

`REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 bash scripts/verify-m2.sh` (Blood v0.0.21, `BLOOD_CC=clang`, Android SDK/NDK): **PASS=22 FAIL=0**

- root check: `ok: check`
- sync-store **11/11**; server **21/21**; metadata **8/8**; egress **3/3**; web model VM **43/43**
- live server: contract **78/78**, sync **84/84**, ingest **90/90**, acquire **31/31**; egress local TLS **21/21**; backup **22 checks**; Calibre **18 checks**; real-browser smoke **`WEB REAL SMOKE OK`**
- Android core tests **33/33**; signed debug APK built **5,935,604 B** (sha256 `101e183ab6051b87f5db8e78b69898774b282776eec602b5bb0539d7d1ab867d`)
- Android emulator PDF runtime (`emulator-5554`, API 35): **47/47** — PDFium page upload through the upstream v0.0.21 image lane, 1024×768/2048×1536 renders, seek/turn, resume, outline TOC jump, search jump, zoom/pan/reset, clean logcat/token hygiene.
- `blood test` at workspace root still hits upstream #229 on Linux as noted above; Android folder tests and all verification-script targets pass.

## 5. Open follow-ups

- Re-run/fix Android base + EPUB reader emulator tap coordinates against the M23+ layout when doing the next Android change (PDF runtime coordinates are updated and passing).
- Adopt `blood-css` + `blood-layout` into reader flow layout and benchmark `blood-bm25` against `spike_store` ranking in a dedicated spike; evaluate `blood-note` line breaking for the reader.
- Next feature exploration (requested by owner): multiple libraries/shelves, sharing/organizing books in shelves, automatic classifications by author/series/genre, and persisting metadata scores (ratings) as a library filter in the UI.
