# S4 — Blood Android host + platform bridges (spike results)

**Date:** 2026-12-22 · **Compiler:** Blood v0.0.19 (#5e13f0cd) at `/tmp/opencode/blood-bin/v0.0.19/blood`

## Verdict

**Build/package path passes.** A real Blood `ui.android` app was compiled as an
`aarch64-linux-android` cdylib, linked with the stock C23 NativeActivity/Vulkan/JNI host from
`pkg/ui/android/host`, packaged as a `hasCode=false` `android.app.NativeActivity` APK, debug-signed,
and verified with `apksigner`/`aapt2`/zipalign. Pure Blood checks and 4 tests pass.

**Runtime verification on Android 15 (API 35) emulator: PASS for launch, render, touch/scroll,
toggle, rotation and state retention.** No physical arm64 device was attached, so the arm64-only
APK was installed on the official x86_64 Google Play API 35 image (which includes ARM64 binary
translation) under KVM + SwiftShader. `adb install` succeeded, the `NativeActivity` launched
cold in 572 ms, the Blood/Vulkan UI rendered and stayed alive with no crash entries. Touch
(`Read` toggle -> `12 books · 1 read`, `Done`), vertical scroll, the Offline switch, and
portrait/landscape rotation (layout reflows, state retained) were verified with screenshots.

**Still not verified / known host gaps:** No physical arm64 device; IME text entry fails because
the stock host never serves the Android input view (`Ignoring showSoftInput() as view=
android.app.NativeActivity$NativeContentView is not served`), so the search field cannot accept
text; Back moves the app to the launcher instead of being handled in-app; clipboard, insets,
Keystore/SAF/share/camera/barcode/background bridges and TalkBack (`blood_ui_a11y_update` is a
no-op) remain unbuilt (see `PLATFORM-BRIDGES.md`). Android framework `gfxinfo` reports 0 tracked
frames for the native Vulkan surface; no on-device frame-time profile was measured.

## Deliverables

| Path | Purpose |
|---|---|
| `package.blood`, `workspace.blood`, `abi.blood` | Root `spike_android` package: `AndroidApp.h` `@export` ABI (`blood_android_open/close/event/snapshot`, `ANativeActivity_onCreate` bridge) + manifest linking staged host C into the cdylib. |
| `core/` (`spike_core`) | Pure-Blood UI/model package used by the cdylib: header, search field, kit switch, buttons, progress strip, scrolling book list, snapshot codec, `impl ui.App<Msg>`. Also the runnable test package. |
| `host/pkg/ui/...`, `host/bridge.c` | Verbatim staging of `pkg/ui/android/AndroidApp.h`, `host/*.c,h`, shaders, `ui_host_abi*.h`, `ui_clips.h`, `ui_types.h` from Blood v0.0.19 (tag v0.0.19, commit `2d107f1`); `bridge.c` exposes the renamed host activity entry. |
| `android/AndroidManifest.xml`, `android/res/values/strings.xml` | Zero-Java NativeActivity manifest (`hasCode=false`, `android.app.lib_name=spike_android`, API 28..35, `extractNativeLibs=true`) and app label. |
| `build-apk.sh`, `run-tests.sh`, `tools/clang-gnu` | Reproducible build/sign/verify script, pure checks/tests script, and host-test clang wrapper workaround. |
| `artifacts/sanguine-spike-debug.apk` | Debug-signed arm64-v8a APK (993 KiB / 1,016,227 bytes). |
| `artifacts/apk-verify.txt`, `apk-badging.txt`, `apk-contents.txt`, `SHA256SUMS`, `tests.txt` | Captured verification evidence. |

The ABI export uses the handle store pattern from `watch.cabi` (`std.hot` box) with one
`SpikeHost { surface: ui.android.Surface<Msg>, state: SpikeState }`. Events route through
`ui.android.route`, frames through `ui.android.Surface.frame` inside `provide { ui.WindowHost }`;
`blood_android_event` returns `Surface.requests(editor_bytes, false)` with
`editor_bytes = 4096` while `shown.ime_cursor.active != 0`. Snapshots encode
`S4|offline|selected|read_mask|added|qlen|query` and survive `onSaveInstanceState`.

## Toolchain installed (no sudo, under `/tmp/opencode/android-sdk`)

| Component | Version | Source |
|---|---|---|
| Android command-line tools | 11076708 | `commandlinetools-linux-11076708_latest.zip` |
| Android SDK platform | `platforms;android-35` rev 2 | sdkmanager |
| Android build-tools | `build-tools;35.0.0` (`aapt2`, `zipalign`, `apksigner`) | sdkmanager |
| Android platform-tools | 37.0.3 (`adb`) | sdkmanager |
| NDK (working) | r29 `29.0.14206865`, clang 21.0.0 | `android-ndk-r29-linux.zip` |
| NDK (initial, rejected IR) | r27c `27.2.12479018`, clang 18.0.3 | `android-ndk-r27c-linux.zip` |
| JDK | Temurin JRE 21.0.13.1+2 | Adoptium API |
| Host clang | clang 23.1.5 | system |

Setup commands (timeboxed; ~40 s of downloads total including the r29 retry):
```sh
SDK=/tmp/opencode/android-sdk; mkdir -p "$SDK/dl"; cd "$SDK/dl"
curl -fLO https://dl.google.com/android/repository/commandlinetools-linux-11076708_latest.zip
curl -fLO https://dl.google.com/android/repository/android-ndk-r29-linux.zip
curl -fLo jre21.tar.gz "https://api.adoptium.net/v3/binary/latest/21/ga/linux/x64/jre/hotspot/normal/eclipse"
unzip -q commandlinetools-linux-11076708_latest.zip -d "$SDK/cmdline-tools-tmp"
mv "$SDK/cmdline-tools-tmp/cmdline-tools" "$SDK/cmdline-tools/latest"
unzip -q android-ndk-r29-linux.zip -d "$SDK/ndk"
mv "$SDK/ndk/android-ndk-r29" "$SDK/ndk/29.0.14206865"
mkdir -p "$SDK/jdk"
tar -xzf jre21.tar.gz -C "$SDK/jdk"; mv "$SDK/jdk"/jdk-21* "$SDK/jdk/21"
export ANDROID_HOME=$SDK JAVA_HOME=$SDK/jdk/21
export PATH=$JAVA_HOME/bin:$SDK/cmdline-tools/latest/bin:$PATH
yes | sdkmanager --sdk_root="$SDK" --licenses
sdkmanager --sdk_root="$SDK" "platform-tools" "platforms;android-35" "build-tools;35.0.0"
```

**NDK r27c blocker (worked around with r29):** building the Blood cdylib with NDK r27c failed in
clang's LLVM IR parser on `error: use of undefined value '@llvm.fshl.i64'` for a scalar
`std.u64.rotate_left` (used by `ui.Id` hashing). Blood v0.0.19 does not emit a scalar
`@llvm.fshl.i64` declaration; clang 21/23 accepts the undeclared intrinsic, clang 18 rejects it.

## Commands and results

### 1. Blood locks, check, tests

```sh
cd /home/luis/Projects/sanguine/spikes/s4-android
PATH=/tmp/opencode/blood-bin/v0.0.19:$PATH
blood pkg lock                # 8 verified deps (ui, ui.android, ui.tokens, ...)
# core tests need a host-test-only clang wrapper that restores GNU inline asm
# (Blood passes -fno-gnu-inline-asm, which rejects pkg/ui/linux/ui_linux.h .deplibs)
BLOOD_CC=tools/clang-gnu blood check core/
BLOOD_CC=tools/clang-gnu blood test  core/
blood check                   # root package: ok: check
```

Observed (`artifacts/tests.txt`):
```
ok: check
ok listed=0 picked=4 executed=2 passed=4 failed=0 skipped=0 refused=0 cached=2
ok: check
```
The 4 tests cover book filtering/model transitions, snapshot roundtrip (including `|` in the
query) and junk rejection, host-free draw declaration counts, and `ui.android.Surface`
`requests`/insets/route with the app `Msg` type. Root check compiles the ABI/exports against
the fetched `ui.android` package. (`core/.blood` and root `.blood` are ignored, not committed.)

### 2. Host C strict compile checks (NDK r29)

```sh
NDK=/tmp/opencode/android-sdk/ndk/29.0.14206865
CC=$NDK/toolchains/llvm/prebuilt/linux-x86_64/bin/aarch64-linux-android28-clang
clang -std=c23 -Wall -Wextra -Werror -x c-header -fsyntax-only host/pkg/ui/android/AndroidApp.h
"$CC" -std=c23 -Wall -Wextra -Werror -x c-header -fsyntax-only -I host/pkg/ui host/pkg/ui/android/host/android_renderer.h
for src in native_activity vulkan_android vulkan_text_android text_android text_atlas_android bootstrap_android; do
  "$CC" -std=c23 -Wall -Wextra -Werror -fPIC -I host/pkg/ui -I host/pkg/ui/android     -c "host/pkg/ui/android/host/$src.c" -o "/tmp/opencode/s4-host-obj/$src.o"
done
"$CC" -std=c23 -Wall -Wextra -Werror -fPIC -I host/pkg/ui -I host/pkg/ui/android   -DANativeActivity_onCreate=blood_spike_native_activity_on_create -c host/pkg/ui/android/host/native_activity.c -o /tmp/opencode/s4-host-obj/native_activity_renamed.o
"$CC" -std=c23 -Wall -Wextra -Werror -fPIC -c host/bridge.c -o /tmp/opencode/s4-host-obj/bridge.o
```
Result: all headers and all C files compile cleanly with `-Wall -Wextra -Werror`.
Upstream host C unit tests also pass on the host:
```
clang-23 ... -DTEST_VK_TEXT vulkan_android_test.c -lm -o s4-vk-text && ./s4-vk-text
  -> vulkan_android_test[text]: ok
clang-23 ... -DTEST_VK_RENDERER vulkan_android_test.c -lm -ldl -pthread -o s4-vk-ren && ./s4-vk-ren
  -> vulkan_android_test[renderer]: ok
```

### 3. Cdylib build

```sh
unset BLOOD_CC
export ANDROID_HOME=/tmp/opencode/android-sdk
export ANDROID_NDK_HOME=/tmp/opencode/android-sdk/ndk/29.0.14206865
blood build spike_android --target android-arm64 --emit cdylib -o build/libspike_android.so
# also accepted: --target aarch64-linux-android (built 989,736-byte .so)
```
Output: `build/libspike_android.so`, 989,736 bytes, ELF64 AArch64 `ET_DYN`, 16 KiB `PT_LOAD`
alignment (`0x4000`), SONAME `libspike_android.so`, NEEDED `libm.so libandroid.so liblog.so
libdl.so libc.so`. No unresolved `blood_ui_*` symbols (host symbols resolved internally).
Defined dynamic exports (exact):
```
ANativeActivity_onCreate  blood_android_open  blood_android_close  blood_android_event
blood_android_snapshot    blood_last_trap_code  blood_last_trap_msg  blood_cdylib_last_trap
blood_thread_enter        blood_thread_leave
```

### 4. APK packaging/signing

`./build-apk.sh` runs `blood build`, `aapt2 compile/link`, adds the lib via Python `zipfile`
(`zip` binary is absent), `zipalign -f -P 16 4`, generates `/tmp/opencode/android-sdk/debug.keystore`
with `keytool`, signs with `apksigner`, and writes `artifacts/apk-*.txt`.

Evidence:
- APK: `artifacts/sanguine-spike-debug.apk`, **1,016,227 bytes** (993 KiB),
  SHA-256 `95eae125fe169b9293ac8e5a7b813f6c3932be4cae71f1678ef920f43d8d096d`.
- `apksigner verify --verbose --print-certs`: **Verifies**; v3 scheme true (v1/v2/v4 false),
  1 signer, RSA 2048, DN `CN=Sanguine Spike, O=Sanguine, C=US`, cert SHA-256
  `9e005ec1b18d7d5c8f6e98ac3080d97f20bad9d2147a808aa1d093557a995d26`.
- `aapt2 dump badging`: package `dev.luis.sanguine.spike`, versionCode 1, versionName 0.1.0,
  minSdk 28, targetSdk 35, label `Sanguine Spike`, launchable-activity
  `android.app.NativeActivity`, `native-code: 'arm64-v8a'`.
- `unzip -l` (6 entries, no `classes.dex`, confirming zero Java code):
  `AndroidManifest.xml`, `resources.arsc`, `lib/arm64-v8a/libspike_android.so` (989,736 B,
  stored at offset 16,384 aligned), `META-INF/MANIFEST.MF`, `META-INF/SPIKE.SF`,
  `META-INF/SPIKE.RSA`.
- `zipalign -c -P 16 -v 4`: Verification successful (16 KiB alignment for .so).

## What works / what is not proven

**Verified:**
- Android NDK/SDK install without sudo; exact Blood compiler Android target and NDK discovery.
- Blood `@export` ABI + host C in one cdylib; version-script symbol export of the Blood wrapper
  `ANativeActivity_onCreate` and `blood_android_*`; bootstrap Vulkan/JNI host objects compiled
  into the same `.so`; strict C23 host compilation; upstream Vulkan C unit tests.
- Pure Blood UI/model logic, snapshot codec, draw declarations, and `ui.android.Surface`
  routing/requests/insets tests; root package check.
- Valid signed NativeActivity APK with manifest/resources and arm64 native lib.

**Not proven (explicit gaps):**
- Runtime launch/rendering/touch/lifecycle/rotation/IME/text shaping/perf: no device/emulator run.
- IME/text entry: stock host maps only named keys; no printable-key `EV_TEXT` or JNI
  `InputConnection` / preedit-commit bridge, and `blood_ui_set_ime_cursor/ime_preedit/ime_commit`
  are absent from the host. Soft keyboard show/hide request bit is emitted but text delivery is
  not implemented.
- Accessibility: `blood_ui_a11y_update` is a no-op returning 0 (G-ANDROID-A11Y); no TalkBack
  virtual tree.
- Clipboard, insets, Back-to-app, capabilities/now_ns/screenshot/read_pixels host functions are
  absent from the stock Android host (unused by this UI path, so the link succeeds).
- No Java/Kotlin shims built for Keystore, SAF/file picker, share/open-with, camera/barcode,
  or background scheduler. See `PLATFORM-BRIDGES.md` for minimal plans per gap.
- Blood v0.0.19 compiler emits undeclared `@llvm.fshl.i64` for scalar rotate; requires NDK r29
  (clang 21+) or an upstream compiler fix. `blood test` needs a host clang wrapper because
  Blood passes `-fno-gnu-inline-asm` to `pkg/ui/linux/ui_linux.h`.

## Next steps

1. Install an arm64 emulator image or attach a device and run the APK: capture `logcat` for
   `BloodAndroid`, verify Vulkan renderer creation, touch scroll, rotation/snapshot restore.
2. Add a minimal JNI IME/clipboard shim so the search field works on device; then test focus,
   `EV_PREEDIT`/`EV_COMMIT`, and Back dismissal.
3. Add the accessibility `View`/provider shim and write the TalkBack script (S7).
4. Build the Keystore/SAF/share/camera bridges as separate small JNI/Java shims tracked in
   the gap register, keeping all screens in Blood.
5. Report upstream: Android Link section in manifests, host export preservation under the
   cdylib version script, scalar rotate intrinsic declaration, and the Linux host
   `-fno-gnu-inline-asm` / `.deplibs` conflict.

## Runtime verification (2026-12-23, API 35 emulator under ARM64 translation)

Environment: x86_64 host with `/dev/kvm`; AVD `sanguine35x` from
`system-images;android-35;google_apis_playstore;x86_64`; emulator 37.3.10 headless
(`-no-window -gpu swiftshader_indirect -memory 3072 -cores 4`). Guest `ro.product.cpu.abilist =
x86_64,arm64-v8a`, Android 15. Full transcript: `artifacts/runtime/SUMMARY.txt`; screenshots
`launch.png`, `read-tap2.png`, `scrolled.png`, `offline.png`, `rotated.png`, `search-typed.png`.

```text
adb install -r artifacts/sanguine-spike-debug.apk                          -> Success
adb shell am start -W -n dev.luis.sanguine.spike/android.app.NativeActivity -> Status: ok, TotalTime: 572 ms
pid alive after touch/scroll/rotation/back                                     -> 5755
input tap 960 740 (Read on The Dispossessed)  -> Done + "12 books · 1 read" (read-tap2.png)
input swipe 540 1900 540 700 300               -> list scrolled (scrolled.png)
input tap 850 385 (Offline mode)               -> Offline badge + switch on (offline.png)
user_rotation 1 -> landscape layout reflows, state retained (rotated.png); rotation 0 restores
input keyevent 4 (Back)                        -> launcher focused, app pid alive (not consumed by host)
input text dune after focusing search          -> no text delivered; logcat:
  W/InputMethodManager: Ignoring showSoftInput() as view=...NativeContentView is not served
meminfo: TOTAL PSS 54031 kB, TOTAL RSS 149244 kB, Native Heap 10480 kB
logcat -b crash: empty
```

Caveats: ARM64 translation on an x86_64 image validates the arm64-v8a ABI and Vulkan/NDK path,
not physical-device GPU drivers or arm64 performance. The stock-host IME/Back/a11y gaps are
confirmed on-device; closing them is M2/M3 host work.
