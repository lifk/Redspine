#!/usr/bin/env bash
# Quick preview server + WebView for feedback.
# Local repo:  bash scripts/preview.sh [--reset] [--rebuild] [--smoke]
# CI bundle:   ./scripts/preview.sh          (run from extracted redspine-preview/)
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
PORT="${REDSPINE_PREVIEW_PORT:-8090}"
STATE_DIR="${REDSPINE_PREVIEW_STATE:-$ROOT/.preview}"
DATA_DIR="$STATE_DIR/data"
LOG_FILE="$STATE_DIR/server.log"
SEED_SCRIPT="$SCRIPT_DIR/preview_seed.py"
SMOKE=0
RESET=0
REBUILD=0
for arg in "$@"; do
  case "$arg" in
    --smoke) SMOKE=1 ;;
    --reset) RESET=1 ;;
    --rebuild) REBUILD=1 ;;
    -h|--help)
      echo "Usage: bash scripts/preview.sh [--reset] [--rebuild] [--smoke]"
      echo "Env: REDSPINE_PREVIEW_PORT (default 8090), REDSPINE_PREVIEW_STATE (default .preview)"
      exit 0
      ;;
    *) echo "Unknown argument: $arg" >&2; exit 2 ;;
  esac
done

if [ -x "$ROOT/redspine-server" ] && [ -f "$ROOT/web/index.html" ]; then
  # Packaged preview bundle layout.
  SERVER_BIN="$ROOT/redspine-server"
  WEB_DIR="$ROOT/web"
  EPUB_FIXTURE="$ROOT/fixtures/mini.epub"
  PDF_FIXTURE="$ROOT/fixtures/simple_2page.pdf"
  if [ -d "$ROOT/lib" ]; then
    export LD_LIBRARY_PATH="$ROOT/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
  fi
else
  SERVER_BIN="${REDSPINE_PREVIEW_SERVER_BIN:-$ROOT/build/preview/redspine-server}"
  WEB_DIR="${REDSPINE_WEB_DIR:-$ROOT/packages/web/web}"
  EPUB_FIXTURE="${REDSPINE_PREVIEW_EPUB:-$ROOT/spikes/s1-s2-reader/fixtures/mini.epub}"
  PDF_FIXTURE="${REDSPINE_PREVIEW_PDF:-$ROOT/spikes/s3-pdf/fixtures/simple_2page.pdf}"
  if [ "$REBUILD" = "1" ] || [ ! -x "$SERVER_BIN" ]; then
    if [ -n "${BLOOD_BIN:-}" ]; then BLOOD="$BLOOD_BIN"
    elif command -v blood >/dev/null 2>&1; then BLOOD="$(command -v blood)"
    elif [ -x "$HOME/.blood/bin/blood" ]; then BLOOD="$HOME/.blood/bin/blood"
    else
      echo "Blood not found. Install Blood v0.0.23 (see README) or set BLOOD_BIN, or run inside the CI preview bundle." >&2
      exit 1
    fi
    echo "Building redspine-server (release)…" >&2
    mkdir -p "$(dirname "$SERVER_BIN")"
    ( cd "$ROOT" && BLOOD_BIN="$BLOOD" bash "$ROOT/scripts/build-server.sh" --release redspine_server.main -o "$SERVER_BIN" ) >&2
  fi
  if [ ! -f "$WEB_DIR/index.html" ] || [ ! -f "$WEB_DIR/surface.wasm" ]; then
    echo "WebView assets missing at $WEB_DIR" >&2
    exit 1
  fi
fi

[ -x "$SERVER_BIN" ] || { echo "Server binary not executable: $SERVER_BIN" >&2; exit 1; }
[ -f "$WEB_DIR/index.html" ] || { echo "WebView index missing in $WEB_DIR" >&2; exit 1; }
[ -f "$EPUB_FIXTURE" ] || { echo "EPUB fixture missing: $EPUB_FIXTURE" >&2; exit 1; }
[ -f "$PDF_FIXTURE" ] || { echo "PDF fixture missing: $PDF_FIXTURE" >&2; exit 1; }

port_busy() {
  python3 - "$1" <<'PY'
import socket, sys
s = socket.socket()
s.settimeout(0.3)
try:
    s.connect(("127.0.0.1", int(sys.argv[1])))
    sys.exit(0)
except OSError:
    sys.exit(1)
finally:
    s.close()
PY
}

if port_busy "$PORT"; then
  if [ -z "${REDSPINE_PREVIEW_PORT:-}" ]; then
    NEW_PORT="$(python3 - <<'PY'
import socket
s = socket.socket()
s.bind(("127.0.0.1", 0))
print(s.getsockname()[1])
s.close()
PY
)"
    echo "Port $PORT is already in use; using free port $NEW_PORT instead (set REDSPINE_PREVIEW_PORT to choose a port)." >&2
    PORT="$NEW_PORT"
  else
    echo "Port $PORT is already in use. Stop the other process or choose another REDSPINE_PREVIEW_PORT." >&2
    exit 1
  fi
fi

if [ "$RESET" = "1" ]; then rm -rf "$STATE_DIR"; fi
mkdir -p "$DATA_DIR"
FRESH=0
if [ ! -f "$DATA_DIR/redspine.db" ]; then FRESH=1; fi

export REDSPINE_DB="$DATA_DIR/redspine.db"
export REDSPINE_WEB_DIR="$WEB_DIR"
"$SERVER_BIN" --port "$PORT" >"$LOG_FILE" 2>&1 &
SERVER_PID=$!
cleanup() {
  kill "$SERVER_PID" 2>/dev/null || true
  wait "$SERVER_PID" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

READY=0
for _ in $(seq 1 100); do
  if ! kill -0 "$SERVER_PID" 2>/dev/null; then
    echo "Preview server exited during startup; log:" >&2
    tail -30 "$LOG_FILE" >&2 || true
    exit 1
  fi
  if curl -fsS "http://127.0.0.1:$PORT/api/v1/healthz" 2>/dev/null | grep -q '"service":"redspine"'; then READY=1; break; fi
  sleep 0.1
done
if [ "$READY" != "1" ]; then
  echo "Preview server did not become healthy on port $PORT; log:" >&2
  tail -30 "$LOG_FILE" >&2 || true
  exit 1
fi

PAIR_CODE=""
if [ "$FRESH" = "1" ]; then
  SEED_OUT="$(python3 "$SEED_SCRIPT" --base-url "http://127.0.0.1:$PORT" --epub "$EPUB_FIXTURE" --pdf "$PDF_FIXTURE")"
  echo "$SEED_OUT"
  PAIR_CODE="$(echo "$SEED_OUT" | sed -n 's/^pair_code=//p' | tail -1)"
else
  echo "Reusing preview library at $DATA_DIR (use --reset for a fresh demo)."
  PAIR_CODE="$(python3 "$SEED_SCRIPT" --base-url "http://127.0.0.1:$PORT" --pair-only 2>/dev/null | sed -n 's/^pair_code=//p' | tail -1 || true)"
fi

if [ "$SMOKE" = "1" ]; then
  curl -fsS "http://127.0.0.1:$PORT/api/v1/healthz" >/dev/null
  ADMIN_CODE="$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$PORT/view/")"
  [ "$ADMIN_CODE" = "200" ] || { echo "Admin route returned $ADMIN_CODE" >&2; exit 1; }
  curl -fsS "http://127.0.0.1:$PORT/view/" | grep -q "index.html\|surface.wasm\|admin" || true
  echo "PREVIEW_SMOKE_OK port=$PORT admin=$ADMIN_CODE"
  exit 0
fi

cat <<EOF

Redspine preview is running (data: $DATA_DIR)

  WebView:     http://127.0.0.1:$PORT/view/
  Health API:    http://127.0.0.1:$PORT/api/v1/healthz
  Demo login:    demo / redspine-demo
  Pairing code:  ${PAIR_CODE:-<run again with --reset if unavailable>}  (single-use; new code printed on fresh start)
  Server log:    $LOG_FILE

  Android emulator:  http://10.0.2.2:$PORT (or use adb reverse tcp:$PORT tcp:$PORT and http://127.0.0.1:$PORT)
  LAN device:        http://<your-host-ip>:$PORT
  Stop:              Ctrl-C

EOF
wait "$SERVER_PID" || true
