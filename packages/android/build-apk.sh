#!/usr/bin/env bash
# Build the Sanguine Reader Blood ui.android cdylib, package a debug-signed NativeActivity APK,
# and record verification logs under artifacts/.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BLOOD_BIN="${BLOOD_BIN:-/tmp/opencode/blood-bin/v0.0.19/blood}"
SDK="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-/tmp/opencode/android-sdk}}"
if [ -z "${ANDROID_NDK_HOME:-}" ]; then
  NDK_DIR="$(ls -d "$SDK"/ndk/* 2>/dev/null | sort -V | tail -1 || true)"
  if [ -n "$NDK_DIR" ]; then export ANDROID_NDK_HOME="$NDK_DIR"; else export ANDROID_NDK_HOME="$SDK/ndk/29.0.14206865"; fi
else
  export ANDROID_NDK_HOME
fi
export ANDROID_HOME="$SDK"
export ANDROID_SDK_ROOT="$SDK"
BT="${ANDROID_BUILD_TOOLS:-$SDK/build-tools/35.0.0}"
JAVA_HOME="${JAVA_HOME:-$SDK/jdk/21}"
export JAVA_HOME
export PATH="$JAVA_HOME/bin:$BT:$SDK/platform-tools:$PATH"
unset BLOOD_CC

cd "$ROOT"
mkdir -p build artifacts build/apk/staging/lib/arm64-v8a

echo "[1/6] Blood cdylib (target android-arm64)"
"$BLOOD_BIN" build sanguine_android --target android-arm64 --emit cdylib -o build/libsanguine_android.so

echo "[2/6] NativeActivity manifest/resources + native lib"
cp build/libsanguine_android.so build/apk/staging/lib/arm64-v8a/libsanguine_android.so
aapt2 compile --dir android/res -o build/apk/res.zip
aapt2 link -o build/apk/base.apk -I "$SDK/platforms/android-35/android.jar" \
  --manifest android/AndroidManifest.xml \
  --min-sdk-version 28 --target-sdk-version 35 \
  --version-code 2 --version-name 0.2.0 build/apk/res.zip
python3 - "$ROOT/build/apk/base.apk" "$ROOT/build/apk/unaligned.apk" "$ROOT/build/apk/staging/lib/arm64-v8a/libsanguine_android.so" <<'PY'
import sys, zipfile
src, dst, so = sys.argv[1], sys.argv[2], sys.argv[3]
with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, 'w') as zout:
    for item in zin.infolist():
        zout.writestr(item, zin.read(item.filename))
    zi = zipfile.ZipInfo('lib/arm64-v8a/libsanguine_android.so', date_time=(2026, 12, 23, 0, 0, 0))
    zi.compress_type = zipfile.ZIP_STORED
    zi.external_attr = 0o100755 << 16
    with open(so, 'rb') as f:
        zout.writestr(zi, f.read())
PY

echo "[3/6] zipalign (16 KiB page alignment)"
zipalign -f -P 16 4 build/apk/unaligned.apk build/apk/aligned.apk

echo "[4/6] debug keystore"
KEYSTORE="$SDK/sanguine-reader-debug.keystore"
if [ ! -f "$KEYSTORE" ]; then
  keytool -genkeypair -keystore "$KEYSTORE" -storepass android -keypass android \
    -alias sanguine -keyalg RSA -keysize 2048 -validity 10000 \
    -dname "CN=Sanguine Reader,O=Sanguine,C=US" >/dev/null 2>&1
fi

echo "[5/6] apksigner sign"
apksigner sign --ks "$KEYSTORE" --ks-pass pass:android --key-pass pass:android \
  --ks-key-alias sanguine --min-sdk-version 28 \
  --v1-signing-enabled true --v2-signing-enabled true --v3-signing-enabled true \
  --v4-signing-enabled false \
  --out artifacts/sanguine-android-debug.apk build/apk/aligned.apk
rm -f artifacts/sanguine-android-debug.apk.idsig

echo "[6/6] verify + record"
apksigner verify --verbose --print-certs artifacts/sanguine-android-debug.apk > artifacts/apk-verify.txt
aapt2 dump badging artifacts/sanguine-android-debug.apk > artifacts/apk-badging.txt
{
  echo "== files =="
  unzip -l artifacts/sanguine-android-debug.apk
  echo
  echo "== zipalign -c -P 16 -v 4 =="
  zipalign -c -P 16 -v 4 artifacts/sanguine-android-debug.apk
  echo
  echo "== ELF exports =="
  "$ANDROID_NDK_HOME/toolchains/llvm/prebuilt/linux-x86_64/bin/llvm-nm" -D --defined-only build/libsanguine_android.so
  echo
  echo "== ELF needed =="
  "$ANDROID_NDK_HOME/toolchains/llvm/prebuilt/linux-x86_64/bin/llvm-readelf" -d build/libsanguine_android.so | grep -E 'NEEDED|SONAME'
} > artifacts/apk-contents.txt
( cd artifacts && sha256sum sanguine-android-debug.apk > SHA256SUMS )
ls -lh artifacts/sanguine-android-debug.apk build/libsanguine_android.so
cat artifacts/SHA256SUMS
