# S4 platform bridge scope (Android)

This is a source-inspection-backed gap list for the Sanguine Android app after building
the S4 spike. It deliberately does **not** claim any runtime behaviour that was not
observed on a device or emulator.

## What the stock C23 host already does

From `host/pkg/ui/android/host/native_activity.c` (staged from Blood v0.0.19):

- `ANativeActivity` lifecycle callbacks, window create/resize/destroy, focus changes,
  `AConfiguration` density -> logical dp/fixed-16 coordinates, `ALooper` input queue,
  `AChoreographer` vsync scheduling, and pause/stop/destroy teardown guards.
- Instance-state snapshot round-trip through `blood_android_open` / `blood_android_snapshot`
  (capped at 512 KiB to stay under Binder limits).
- Touch: pointer down/up/move, drag slop, pinch/scroll axes mapped to `EV_DOWN`/`EV_UP`/
  `EV_MOVE`/`EV_SCROLL`.
- Keys: only `Enter`, `Tab`, `Escape`, `Del` (Backspace), and D-pad arrows are translated
  to `UI_KEY_*` / `EV_KEY`; `Back` only dismisses the soft keyboard and returns unhandled
  (no app Back message). Other hardware keys are left to the system.
- Soft keyboard show/hide via `ANativeActivity_showSoftInput/hideSoftInput`, driven by the
  `REQ_WANTS_KEYBOARD` bit in the `blood_android_event` return value.
- `WindowHost` bridge: `blood_ui_measure_text`, `blood_ui_font_metrics`,
  `blood_ui_present_frame`, `blood_ui_toggle_fullscreen` (no-op), and
  `blood_ui_a11y_update` (no-op returning 0).
- Vulkan 1.1 renderer (`vulkan_android.c`, `vulkan_text_android.c`) and JNI text backend
  (`text_android.c`, `text_atlas_android.c`) with `bootstrap_android.c` constructor
  registration for `hasCode=false`.

## Gaps (registered in `docs/gap-register.md`)

| Area | Status in spike | What is missing / next concrete step |
|---|---|---|
| G-ANDROID-HOST: IME text input | Field renders and focus/keyboard request bit works in pure tests; host has no text input path | Add a thin JNI/Java `InputConnection` (or `EditText` hidden overlay) shim that emits `EV_PREEDIT` / `EV_COMMIT` with UTF-8 payloads and implements `blood_ui_ime_preedit`/`ime_commit`/`set_ime_cursor`. Also map printable hardware `AKEYCODE_*` to `EV_TEXT` scalar or `EV_KEY` char. Until then typing into the search field on a device is not expected to work. |
| G-ANDROID-HOST: clipboard | `blood_ui_clipboard_read/write` not implemented | JNI C shim calling `ClipboardManager` (needs JavaVM/Activity context captured from `ANativeActivity_onCreate`); gate with `CAP_IME`/`CAP_A11Y`-style capability bit. |
| G-ANDROID-HOST: system bars / IME insets | `ui.android.Surface.set_insets` exists and is tested; host never computes insets | JNI `WindowInsets` query (or Java shim) feeding safe-area + IME insets into Blood; app must offset root layout. |
| G-ANDROID-HOST: Back / lifecycle | Back dismisses IME only; `configChanges` avoids activity recreation | Forward Back as `EV_KEY` Escape/HOST_KEY or a dedicated key so app closes sheets/pages first; define process-death restore test (snapshot currently covers app model only, not focus/scroll). |
| G-ANDROID-A11Y (TalkBack) | `ui.android.visible` projects semantic nodes; `blood_ui_a11y_update` is a stub returning 0 | Needs an Android virtual accessibility tree. Because `AccessibilityNodeProvider` must be attached to a real `View`, add a minimal Java/Kotlin shell (no app screens) or a native `AccessibilityNodeProvider`-capable view class that receives a11y updates/actions over JNI and maps them to `EV_A11Y_ACTION`. Validate with a written TalkBack script and 200% font/display scale. |
| G-ANDROID-HOST: Keystore / token storage | Not built | Thin JNI shim using `java.security.KeyStore` AndroidKeyStore provider (AES-GCM hardware-backed key) or Java helper; never plain prefs. Expose encrypt/decrypt(handle, bytes) -> bytes to Blood `ffi` package. |
| G-ANDROID-HOST: SAF / file picker / share-in / open-with | Not built; manifest has only MAIN/LAUNCHER | Add intent-filters for EPUB/PDF MIME + extensions and an exported activity (or JNI hook from NativeActivity) to receive `ACTION_SEND`/`ACTION_VIEW`; SAF `ACTION_OPEN_DOCUMENT` via `Activity.startActivityForResult` JNI bridge returning fd/name/size. Copy to cache, hash, upload in Blood. |
| G-BARCODE: camera + EAN-13 | Not built | Prefer NDK Camera2 + vetted ZXing-C++ over Java CameraX; requests CAMERA permission at runtime and returns ISBN strings on a channel to Blood. Keep preview surface native; queue/review UI stays in Blood. Test 30 real ISBNs, permission denial, 2 s duplicate debounce, torch. |
| Background / connectivity | Not built (v1 exempt) | ConnectivityManager callback JNI bridge for sync triggers; no WorkManager/background scheduler in v1. |
| x86_64 emulator / device matrix | APK contains `arm64-v8a` only (Blood v0.0.19 Android target is AArch64 only) | Smoke-test on a real arm64 device or arm64 emulator; an x86_64 image would require a Blood x86_64-linux-android target or a different build. |

## Packaging notes

- The Blood cdylib version script exports only `@export` symbols and Blood runtime hooks,
  which would hide the raw host `ANativeActivity_onCreate`. The spike compiles
  `native_activity.c` with `-DANativeActivity_onCreate=blood_spike_native_activity_on_create`
  and exports a Blood `@export("ANativeActivity_onCreate")` wrapper calling the C bridge in
  `host/bridge.c`. Upstream should instead make the version script preserve host exports or
  provide an Android link entry in `package.blood`.
- `pkg/ui/android/host` currently has no `android` Link section in Blood manifests; the spike
  puts host `c_sources` in `common`, which forces host tests to compile Android C unless the
  pure app core is split into a separate package (done here: `core/`). Upstream needs an
  Android-specific link section or build script.
- Blood v0.0.19 + NDK r27c (clang 18) fails on generated IR calling undeclared
  `@llvm.fshl.i64` (scalar rotate intrinsic declaration missing); NDK r29 (clang 21) accepts
  it. Prefer NDK r29 until Blood declares scalar rotate intrinsics.
