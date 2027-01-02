#!/usr/bin/env bash
# Build simple no-Blood release bundles:
#   redspine-server-linux-x86_64.tar.gz  (real server + WebView + native backup/Calibre helpers + launcher)
#   redspine-preview-linux-x86_64.tar.gz (seeded demo bundle from scripts/make-preview-bundle.sh)
# Both are written to dist/release/ with .sha256 files.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT_DIR="${1:-$ROOT/dist/release}"
if [ -n "${BLOOD_BIN:-}" ]; then BLOOD="$BLOOD_BIN"
elif command -v blood >/dev/null 2>&1; then BLOOD="$(command -v blood)"
elif [ -x "$HOME/.blood/bin/blood" ]; then BLOOD="$HOME/.blood/bin/blood"
else echo "Blood v0.0.30 not found (set BLOOD_BIN)" >&2; exit 1
fi
WORK="$(mktemp -d "${TMPDIR:-/tmp}/redspine-release-XXXXXX")"
trap 'rm -rf "$WORK"' EXIT
rm -rf "$OUT_DIR"
mkdir -p "$OUT_DIR"

SERVER_STAGE="$WORK/redspine-server"
mkdir -p "$SERVER_STAGE/web" "$SERVER_STAGE/scripts"
echo "Building redspine-server (release)…" >&2
( cd "$ROOT" && BLOOD_BIN="$BLOOD" bash "$ROOT/scripts/build-server.sh" --release redspine_server.main -o "$SERVER_STAGE/redspine-server" ) >&2
echo "Building redspine-backup (release)…" >&2
( cd "$ROOT" && "$BLOOD" build --release redspine_cli.backup.main -o "$SERVER_STAGE/redspine-backup" ) >&2
mkdir -p "$SERVER_STAGE/lib"
ldd "$SERVER_STAGE/redspine-server" 2>/dev/null | awk '{for (i=1; i<=NF; i++) if ($i ~ /^\//) print $i}' | while read -r lib; do
  base="$(basename "$lib")"
  case "$base" in
    libc.so*|libm.so*|ld-linux*|libpthread.so*|libdl.so*|librt.so*|linux-vdso*) continue ;;
  esac
  cp -L "$lib" "$SERVER_STAGE/lib/$base"
done
cp -a "$ROOT/packages/web/web/." "$SERVER_STAGE/web/"
cp "$ROOT/scripts/calibre_import.py" "$SERVER_STAGE/scripts/"
cat > "$SERVER_STAGE/scripts/run-server.sh" <<'EOF'
#!/usr/bin/env bash
# Start Redspine using files relative to this bundle. The server and backup binary load
# their runtime libraries from lib/.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PORT="${REDSPINE_PORT:-8080}"
export REDSPINE_DB="${REDSPINE_DB:-$HERE/data/redspine.db}"
export REDSPINE_BLOB_DIR="${REDSPINE_BLOB_DIR:-$HERE/data/blobs}"
export REDSPINE_WEB_DIR="${REDSPINE_WEB_DIR:-$HERE/web}"
export REDSPINE_BIND="${REDSPINE_BIND:-127.0.0.1}"
if [ -d "$HERE/lib" ]; then
  export LD_LIBRARY_PATH="$HERE/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
fi
mkdir -p "$(dirname "$REDSPINE_DB")" "$REDSPINE_BLOB_DIR"
exec "$HERE/redspine-server" --port "$PORT"
EOF
cat > "$SERVER_STAGE/scripts/redspine-backup" <<'EOF'
#!/usr/bin/env bash
# Native Blood backup CLI launcher using the runtime libraries bundled in lib/.
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"
if [ -d "$HERE/lib" ]; then
  export LD_LIBRARY_PATH="$HERE/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
fi
exec "$HERE/redspine-backup" "$@"
EOF
chmod +x "$SERVER_STAGE/redspine-server" "$SERVER_STAGE/redspine-backup" "$SERVER_STAGE/scripts/run-server.sh" "$SERVER_STAGE/scripts/redspine-backup" "$SERVER_STAGE/scripts/calibre_import.py"
cat > "$SERVER_STAGE/README.txt" <<'EOF'
Redspine server (Linux x86-64)
==============================
This bundle contains the real Redspine self-hosted library server, the WebView assets,
a launcher plus the backup/restore and read-only Calibre import helpers. No Blood toolchain is needed to run it.

Requirements: Linux x86-64 with glibc 2.39+ (Ubuntu 24.04 or newer). Python 3 is only
needed for the optional Calibre import helper; backup/verify/restore/gc is the native
redspine-backup binary. Runtime libraries (libsodium, OpenSSL and their non-glibc
dependencies) are bundled in lib/ and loaded by the launchers.

Quick start:
  tar xzf redspine-server-linux-x86_64.tar.gz
  cd redspine-server
  ./scripts/run-server.sh

Then open http://127.0.0.1:8080/view/ in a browser. The first visit asks you to create
the owner account and library name. Data is stored under ./data/ (redspine.db + blobs/).

Environment variables:
  REDSPINE_PORT=8080              port to listen on
  REDSPINE_BIND=127.0.0.1         bind address (use 0.0.0.0 only behind a firewall/reverse proxy)
  REDSPINE_DB=./data/redspine.db  SQLite database path
  REDSPINE_BLOB_DIR=./data/blobs  uploaded books and cover blobs
  REDSPINE_SECURE_COOKIE=1        set when served over HTTPS behind a reverse proxy
  REDSPINE_INGEST_AUTO_APPROVE=1  default auto-approve for complete EPUB uploads
  REDSPINE_METADATA_FIXTURE=1     offline deterministic metadata/cover fixture (testing only)

TLS: Redspine listens on loopback for use behind Caddy/nginx; put your TLS reverse proxy
in front and forward to http://127.0.0.1:8080. Do not expose it directly to the internet.

Android reader: sign in to the WebView, choose Manage → Devices, create a pairing code, and enter
the server URL plus that code in the Redspine Android app (reachable over LAN or HTTPS).

Backup and restore (run from this bundle directory):
  ./scripts/redspine-backup backup  --data-dir ./data --out ./backups/latest
  ./scripts/redspine-backup verify  --backup ./backups/latest
  # stop the server before restoring:
  ./scripts/redspine-backup restore --backup ./backups/latest --data-dir ./data-restored
  ./scripts/redspine-backup gc --data-dir ./data --dry-run

Calibre migration (read-only source; server must be running):
  python3 scripts/calibre_import.py --library "/path/to/Calibre Library" \
    --base-url http://127.0.0.1:8080 --username owner --password 'your-password'

See the project README and docs/ for the WebView features, Android reader and limits.
EOF

cp "$ROOT/scripts/preview.sh" "$SERVER_STAGE/scripts/" 2>/dev/null || true
rm -f "$SERVER_STAGE/scripts/preview.sh"
tar -C "$WORK" -czf "$OUT_DIR/redspine-server-linux-x86_64.tar.gz" redspine-server
( cd "$OUT_DIR" && sha256sum redspine-server-linux-x86_64.tar.gz > redspine-server-linux-x86_64.tar.gz.sha256 )

echo "Building preview bundle…" >&2
PREVIEW_WORK="$WORK/preview"
mkdir -p "$PREVIEW_WORK"
REDSPINE_SERVER_BIN="$SERVER_STAGE/redspine-server" bash "$ROOT/scripts/make-preview-bundle.sh" "$PREVIEW_WORK/redspine-preview" >&2
cp "$PREVIEW_WORK/redspine-preview.tar.gz" "$OUT_DIR/redspine-preview-linux-x86_64.tar.gz"
( cd "$OUT_DIR" && sha256sum redspine-preview-linux-x86_64.tar.gz > redspine-preview-linux-x86_64.tar.gz.sha256 )

ls -lh "$OUT_DIR"
echo "Release artifacts written to $OUT_DIR"