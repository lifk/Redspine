#!/usr/bin/env bash
# Reproduces the S4 Android runtime smoke test on a running Android 15+ emulator/device
# that accepts the arm64-v8a APK (x86_64 Google Play API 35 image with ARM64 translation, or
# a physical arm64 device). Requires `adb` on PATH (or ANDROID_HOME/platform-tools).
# Evidence is written to artifacts/runtime/.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SDK="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-/tmp/opencode/android-sdk}}"
ADB="${ADB:-$SDK/platform-tools/adb}"
APK="$ROOT/artifacts/sanguine-spike-debug.apk"
PKG="dev.luis.sanguine.spike"
ACT="$PKG/android.app.NativeActivity"
OUT="$ROOT/artifacts/runtime"
mkdir -p "$OUT"

[ -x "$ADB" ] || { echo "adb not found at $ADB; set ADB or ANDROID_HOME" >&2; exit 2; }
"$ADB" wait-for-device
[ "$("$ADB" shell getprop sys.boot_completed | tr -d '\r')" = "1" ] || { echo "device not booted" >&2; exit 2; }
ABI="$("$ADB" shell getprop ro.product.cpu.abilist | tr -d '\r')"
echo "device abilist: $ABI"
echo "$ABI" | grep -q 'arm64-v8a' || { echo "device cannot run arm64-v8a APK" >&2; exit 2; }

"$ADB" install -r "$APK" | tee "$OUT/install.txt"
"$ADB" shell am force-stop "$PKG"
"$ADB" logcat -c
"$ADB" shell am start -W -n "$ACT" | tee "$OUT/launch.txt"
sleep 4
"$ADB" shell pidof "$PKG" | tr -d '\r' > "$OUT/pid.txt"
"$ADB" exec-out screencap -p > "$OUT/launch.png"

# Touch: first visible Read button toggles "Read" -> "Done" and increments the read count.
"$ADB" shell input tap 960 740
sleep 1
"$ADB" exec-out screencap -p > "$OUT/read-tap2.png"
# Scroll the catalogue.
"$ADB" shell input swipe 540 1900 540 700 300
sleep 1
"$ADB" exec-out screencap -p > "$OUT/scrolled.png"
# Offline switch.
"$ADB" shell input tap 850 385
sleep 1
"$ADB" exec-out screencap -p > "$OUT/offline.png"
# Search focus + text (stock host IME gap expected: no text delivered).
"$ADB" shell input tap 400 240
sleep 1
"$ADB" shell input text 'dune'
sleep 1
"$ADB" exec-out screencap -p > "$OUT/search-typed.png"
# Rotation: landscape and back, state retained.
"$ADB" shell settings put system accelerometer_rotation 0
"$ADB" shell settings put system user_rotation 1
sleep 2
"$ADB" exec-out screencap -p > "$OUT/rotated.png"
"$ADB" shell settings put system user_rotation 0
sleep 2
# Back: host does not consume it on this spike; app should go to launcher and stay alive.
"$ADB" shell input keyevent 4
sleep 1
"$ADB" shell dumpsys window | grep -E 'mCurrentFocus' | head -2 > "$OUT/focus-after-back.txt"
"$ADB" logcat -d -b crash > "$OUT/crash.log"
PID="$(cat "$OUT/pid.txt")"
"$ADB" logcat -d --pid="$PID" 2>/dev/null | grep -v 'MESA' > "$OUT/app-logcat.txt" || true
"$ADB" shell dumpsys meminfo "$PKG" 2>/dev/null | grep -E 'TOTAL PSS|TOTAL RSS|Native Heap' > "$OUT/meminfo.txt" || true
echo "runtime smoke complete; evidence in $OUT"