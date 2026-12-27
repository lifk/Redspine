#!/usr/bin/env bash
# Build the current server + Web bundle and run the reusable synthetic benchmark.
# Usage: scripts/benchmark.sh [benchmark.py options, e.g. --works 300 --iterations 60]
# Env: BLOOD (blood binary path), BENCH_SKIP_BUILD=1 to reuse build/bench/redspine-server.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
BLOOD="${BLOOD:-blood}"
OUT_DIR="${BENCH_OUT_DIR:-docs/benchmarks}"
mkdir -p "$OUT_DIR" build/bench
if [ "${BENCH_SKIP_BUILD:-0}" != "1" ]; then
  BLOOD_BIN="$BLOOD" bash scripts/build-server.sh --release redspine_server.main -o build/bench/redspine-server
  (cd packages/web && "$BLOOD" build redspine_web.web --target wasm32-unknown-unknown --emit cdylib -o web/surface.wasm)
fi
"$BLOOD" --version >/dev/null 2>&1 || true
exec python3 scripts/benchmark.py \
  --server-bin build/bench/redspine-server \
  --web-dir packages/web/web \
  --json-out "$OUT_DIR/synthetic-latest.json" \
  --markdown-out "$OUT_DIR/synthetic-latest.md" \
  "$@"
