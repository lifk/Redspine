#!/usr/bin/env bash
# Build the Redspine Reader Blood ui.android cdylib, package a debug-signed NativeActivity APK
# (with a tiny Java bridge class for platform activity results/MediaStore), and record
# verification logs under artifacts/.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [ -z "${BLOOD_BIN:-}" ]; then
  if command -v blood >/dev/null 2>&1; then BLOOD_BIN="$(command -v blood)"; else BLOOD_BIN="$HOME/.blood/bin/blood"; fi
fi
if [ -z "${ANDROID_HOME:-}" ]; then
  if [ -n "${ANDROID_SDK_ROOT:-}" ]; then
    ANDROID_HOME="$ANDROID_SDK_ROOT"
  elif [ -d "$HOME/Android/Sdk" ]; then
    ANDROID_HOME="$HOME/Android/Sdk"
  elif [ -d "$HOME/.cache/android-sdk" ]; then
    ANDROID_HOME="$HOME/.cache/android-sdk"
  else
    ANDROID_HOME="$HOME/Android/Sdk"
  fi
fi
SDK="$ANDROID_HOME"
if [ -z "${ANDROID_NDK_HOME:-}" ]; then
  NDK_DIR="$(ls -d "$SDK"/ndk/* 2>/dev/null | sort -V | tail -1 || true)"
  if [ -n "$NDK_DIR" ]; then export ANDROID_NDK_HOME="$NDK_DIR"; fi
fi
export ANDROID_HOME="$SDK"
export ANDROID_SDK_ROOT="$SDK"
BT_RAW="${ANDROID_BUILD_TOOLS:-35.0.0}"
if [ -d "$BT_RAW" ]; then BT="$BT_RAW"; else BT="$SDK/build-tools/$BT_RAW"; fi
JAVA_HOME="${JAVA_HOME:-$SDK/jdk/21}"
export JAVA_HOME
export PATH="$JAVA_HOME/bin:$BT:$SDK/platform-tools:$PATH"
# Always compile with the NDK clang when present so the LLVM IR matches the target linker.
if [ -n "${ANDROID_NDK_HOME:-}" ] && [ -x "$ANDROID_NDK_HOME/toolchains/llvm/prebuilt/linux-x86_64/bin/clang" ]; then
  export BLOOD_CC="$ANDROID_NDK_HOME/toolchains/llvm/prebuilt/linux-x86_64/bin/clang"
else
  unset BLOOD_CC
fi

cd "$ROOT"
mkdir -p build artifacts build/apk/staging/lib/arm64-v8a

PDFIUM_LIB="${REDSPINE_PDFIUM_LIB:-}"
if [ -z "$PDFIUM_LIB" ]; then
  PDFIUM_LIB="$ROOT/third_party/pdfium/arm64-v8a/libpdfium.so"
  if [ ! -f "$PDFIUM_LIB" ]; then
    bash "$ROOT/tools/fetch-pdfium.sh"
  fi
fi
if [ ! -f "$PDFIUM_LIB" ]; then
  echo "libpdfium.so not found at $PDFIUM_LIB" >&2
  exit 1
fi

echo "[1/6] Blood cdylib (target android-arm64)"
"$BLOOD_BIN" build redspine_android --target android-arm64 --emit cdylib -o build/libredspine_android.so

echo "[2/6] NativeActivity manifest/resources + native libs + host bridge DEX"
cp build/libredspine_android.so build/apk/staging/lib/arm64-v8a/libredspine_android.so
cp "$PDFIUM_LIB" build/apk/staging/lib/arm64-v8a/libpdfium.so
rm -rf build/apk/classes build/apk/dex
mkdir -p build/apk/classes build/apk/dex
javac -source 8 -target 8 -encoding UTF-8 -Xlint:-options \
  -classpath "$SDK/platforms/android-35/android.jar" \
  -d build/apk/classes $(find android/java -name '*.java' | sort)
d8 --release --min-api 28 --lib "$SDK/platforms/android-35/android.jar" \
  --output build/apk/dex $(find build/apk/classes -name '*.class' | sort)
COMMIT_COUNT=1
if git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  COMMIT_COUNT="$(git rev-list --count HEAD 2>/dev/null || echo 1)"
  if ! [ "$COMMIT_COUNT" -ge 1 ] 2>/dev/null; then COMMIT_COUNT=1; fi
fi
VERSION_CODE="${REDSPINE_VERSION_CODE:-$((1000 + COMMIT_COUNT))}"
VERSION_NAME="${REDSPINE_VERSION_NAME:-0.2.${COMMIT_COUNT}}"
echo "versionCode=$VERSION_CODE versionName=$VERSION_NAME"
MANIFEST_TO_LINK="android/AndroidManifest.xml"
if [ "${REDSPINE_RELEASE:-0}" = "1" ]; then
  MANIFEST_TO_LINK="build/apk/AndroidManifest.release.xml"
  sed 's/android:debuggable="true"/android:debuggable="false"/g' android/AndroidManifest.xml > "$MANIFEST_TO_LINK"
fi
aapt2 compile --dir android/res -o build/apk/res.zip
aapt2 link -o build/apk/base.apk -I "$SDK/platforms/android-35/android.jar" \
  --manifest "$MANIFEST_TO_LINK" \
  --min-sdk-version 28 --target-sdk-version 35 \
  --version-code "$VERSION_CODE" --version-name "$VERSION_NAME" build/apk/res.zip
python3 - "$ROOT/build/apk/base.apk" "$ROOT/build/apk/unaligned.apk" "$ROOT/build/apk/staging/lib/arm64-v8a/libredspine_android.so" "$ROOT/build/apk/staging/lib/arm64-v8a/libpdfium.so" "$ROOT/build/apk/dex/classes.dex" <<'PY'
import sys, zipfile
src, dst, so, pdfium, dex = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5]
with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, 'w') as zout:
    for item in zin.infolist():
        zout.writestr(item, zin.read(item.filename))
    for name, path, method in [
        ('classes.dex', dex, zipfile.ZIP_DEFLATED),
        ('lib/arm64-v8a/libredspine_android.so', so, zipfile.ZIP_STORED),
        ('lib/arm64-v8a/libpdfium.so', pdfium, zipfile.ZIP_STORED),
    ]:
        zi = zipfile.ZipInfo(name, date_time=(2026, 12, 23, 0, 0, 0))
        zi.compress_type = method
        zi.external_attr = 0o100755 << 16
        with open(path, 'rb') as f:
            zout.writestr(zi, f.read())
PY

echo "[3/6] zipalign (16 KiB page alignment)"
zipalign -f -P 16 4 build/apk/unaligned.apk build/apk/aligned.apk

echo "[4/6] stable debug keystore"
# Public, non-secret debug key shared by local and CI builds so APK updates install
# over previous builds without an uninstall (signature must stay identical).
KEYSTORE="${REDSPINE_KEYSTORE:-$ROOT/android/redspine-debug.keystore}"
KEYSTORE_PASS="${REDSPINE_KEYSTORE_PASS:-android}"
KEY_PASS="${REDSPINE_KEY_PASS:-android}"
KEY_ALIAS="${REDSPINE_KEY_ALIAS:-redspine}"
if [ ! -f "$KEYSTORE" ]; then
  echo "Stable debug keystore not found at $KEYSTORE (set REDSPINE_KEYSTORE to override)" >&2
  exit 1
fi

echo "[5/6] apksigner sign"
apksigner sign --ks "$KEYSTORE" --ks-pass "pass:$KEYSTORE_PASS" --key-pass "pass:$KEY_PASS" \
  --ks-key-alias "$KEY_ALIAS" --min-sdk-version 28 \
  --v1-signing-enabled true --v2-signing-enabled true --v3-signing-enabled true \
  --v4-signing-enabled false \
  --out artifacts/redspine-android-debug.apk build/apk/aligned.apk
rm -f artifacts/redspine-android-debug.apk.idsig

echo "[6/6] verify + record"
apksigner verify --verbose --print-certs artifacts/redspine-android-debug.apk > artifacts/apk-verify.txt
aapt2 dump badging artifacts/redspine-android-debug.apk > artifacts/apk-badging.txt
{
  echo "== files =="
  unzip -l artifacts/redspine-android-debug.apk
  echo
  echo "== zipalign -c -P 16 -v 4 =="
  zipalign -c -P 16 -v 4 artifacts/redspine-android-debug.apk
  echo
  echo "== ELF exports =="
  "$ANDROID_NDK_HOME/toolchains/llvm/prebuilt/linux-x86_64/bin/llvm-nm" -D --defined-only build/libredspine_android.so
  echo
  echo "== ELF needed =="
  "$ANDROID_NDK_HOME/toolchains/llvm/prebuilt/linux-x86_64/bin/llvm-readelf" -d build/libredspine_android.so | grep -E 'NEEDED|SONAME'
} > artifacts/apk-contents.txt
( cd artifacts && sha256sum redspine-android-debug.apk > SHA256SUMS )
ls -lh artifacts/redspine-android-debug.apk build/libredspine_android.so
cat artifacts/SHA256SUMS
