#!/usr/bin/env bash
# Build a self-contained runnable preview bundle (real Blood server + WebView + demo fixtures).
# Usage: bash scripts/make-preview-bundle.sh [output-dir]
# Produces dist/redspine-preview.tar.gz (+ .sha256) by default.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="${1:-$ROOT/dist/redspine-preview}"
DIST_DIR="$(dirname "$OUT")"
TARBALL="$DIST_DIR/$(basename "$OUT").tar.gz"
if [ -n "${BLOOD_BIN:-}" ]; then BLOOD="$BLOOD_BIN"
elif command -v blood >/dev/null 2>&1; then BLOOD="$(command -v blood)"
elif [ -x "$HOME/.blood/bin/blood" ]; then BLOOD="$HOME/.blood/bin/blood"
else echo "Blood v0.0.23 not found (set BLOOD_BIN)" >&2; exit 1
fi
mkdir -p "$DIST_DIR"
rm -rf "$OUT"
mkdir -p "$OUT/web" "$OUT/scripts" "$OUT/fixtures"
if [ -n "${REDSPINE_SERVER_BIN:-}" ] && [ -x "$REDSPINE_SERVER_BIN" ]; then
  echo "Using prebuilt redspine-server…" >&2
  cp "$REDSPINE_SERVER_BIN" "$OUT/redspine-server"
else
  echo "Building redspine-server…" >&2
  ( cd "$ROOT" && BLOOD_BIN="$BLOOD" bash "$ROOT/scripts/build-server.sh" --release redspine_server.main -o "$OUT/redspine-server" ) >&2
fi
mkdir -p "$OUT/lib"
ldd "$OUT/redspine-server" 2>/dev/null | awk '{for (i=1; i<=NF; i++) if ($i ~ /^\//) print $i}' | while read -r lib; do
  base="$(basename "$lib")"
  case "$base" in
    libc.so*|libm.so*|ld-linux*|libpthread.so*|libdl.so*|librt.so*|linux-vdso*) continue ;;
  esac
  cp -L "$lib" "$OUT/lib/$base"
done
cp -a "$ROOT/packages/web/web/." "$OUT/web/"
cp "$ROOT/spikes/s1-s2-reader/fixtures/mini.epub" "$OUT/fixtures/mini.epub"
cp "$ROOT/spikes/s3-pdf/fixtures/simple_2page.pdf" "$OUT/fixtures/simple_2page.pdf"
cp "$ROOT/scripts/preview.sh" "$ROOT/scripts/preview_seed.py" "$OUT/scripts/"
chmod +x "$OUT/scripts/preview.sh" "$OUT/scripts/preview_seed.py" "$OUT/redspine-server"
cat > "$OUT/README.txt" <<'EOF'
Redspine preview bundle
========================
This bundle runs the real Blood Redspine server with the real WebView, seeded with
demo books (EPUB + PDF) so you can give feedback quickly.

Requirements: Linux x86-64 with glibc 2.39+ (Ubuntu 24.04 or newer), python3 and curl.
Runtime libraries (libsodium, OpenSSL and their non-glibc dependencies) are bundled in lib/.

Quick start:
  tar xzf redspine-preview-linux-x86_64.tar.gz
  cd redspine-preview
  ./scripts/preview.sh

Then open http://127.0.0.1:8090/view/ and log in with:
  username: demo
  password: redspine-demo

The launcher prints a single-use pairing code for the Android reader and keeps the demo
library in ./.preview between runs. Pass --reset for a fresh seed, --smoke for a CI check.
Set REDSPINE_PREVIEW_PORT to change the default port 8090.
EOF
tar -C "$DIST_DIR" -czf "$TARBALL" "$(basename "$OUT")"
( cd "$DIST_DIR" && sha256sum "$(basename "$TARBALL")" > "$(basename "$TARBALL").sha256" )
echo "Bundle: $TARBALL"
echo "SHA256: $TARBALL.sha256"
