#!/usr/bin/env bash
# Fetch the pinned PDFium Android arm64 prebuilt used for on-device PDF rasterization.
# The binary is not committed; build-apk.sh calls this when libpdfium.so is absent.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="${REDSPINE_PDFIUM_DIR:-$ROOT/third_party/pdfium/arm64-v8a}"
TAG="chromium/8218"
TGZ_SHA256="a6c7d074a41e049d61b6ca748fa87baed9da92db2e70f66e84cfd371db425aa3"
SO_SHA256="42c0c8a165aa161ced8e867f2c3c61a3280c311fee64afee546f90deb4ad353d"
URL="https://github.com/bblanchon/pdfium-binaries/releases/download/${TAG}/pdfium-android-arm64.tgz"

if [ -f "$OUT/libpdfium.so" ] && echo "${SO_SHA256}  ${OUT}/libpdfium.so" | sha256sum -c - >/dev/null 2>&1; then
  exit 0
fi

mkdir -p "$OUT"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
echo "Fetching PDFium ${TAG} (android-arm64)…" >&2
curl -fsSL --retry 3 --retry-delay 2 "$URL" -o "$TMP/pdfium.tgz"
echo "${TGZ_SHA256}  ${TMP}/pdfium.tgz" | sha256sum -c - >/dev/null
mkdir -p "$TMP/lib_unpack"
tar xzf "$TMP/pdfium.tgz" -C "$TMP/lib_unpack"
cp "$TMP/lib_unpack/lib/libpdfium.so" "$OUT/libpdfium.so.tmp"
echo "${SO_SHA256}  ${OUT}/libpdfium.so.tmp" | sha256sum -c - >/dev/null
mv "$OUT/libpdfium.so.tmp" "$OUT/libpdfium.so"
cp "$TMP/lib_unpack/VERSION" "$OUT/VERSION"
cp "$TMP/lib_unpack/LICENSE" "$OUT/LICENSE"
