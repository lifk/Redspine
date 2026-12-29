#!/usr/bin/env bash
# Redspine M1 all-spikes verification run.
# Runs each spike's evidence in sequence, prints a PASS/FAIL/SKIP table and exits nonzero on any FAIL.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SPIKES="$ROOT/spikes"
if [ -z "${BLOOD:-}" ]; then
  if command -v blood >/dev/null 2>&1; then BLOOD="$(command -v blood)"; elif [ -x "$HOME/.blood/bin/blood" ]; then BLOOD="$HOME/.blood/bin/blood"; else echo "Blood v0.0.19 not found; put blood on PATH or set BLOOD" >&2; exit 2; fi
fi
export PATH="$(dirname "$BLOOD"):$PATH"
export BLOOD_BIN="$BLOOD"
export ROOT SPIKES BLOOD

TMP_ROOT="${TMPDIR:-/tmp}"
PDFIUM_LIB="${SPIKE_PDFIUM_LIB:-$TMP_ROOT/redspine-pdfium-test/linux-x64/lib/libpdfium.so}"
if [ -f "$PDFIUM_LIB" ]; then
  export SPIKE_PDFIUM_LIB="$PDFIUM_LIB"
fi
export PDFIUM_LIB
ANDROID_SDK_ROOT_DIR="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-$HOME/Android/Sdk}}"
ANDROID_BT="${ANDROID_BUILD_TOOLS_DIR:-$ANDROID_SDK_ROOT_DIR/build-tools/35.0.0}"
export ANDROID_BT
LOG_DIR="${RUN_ALL_LOG_DIR:-$TMP_ROOT/redspine-run-all/$(date +%Y%m%d-%H%M%S)-$$}"
mkdir -p "$LOG_DIR"
export LOG_DIR

echo "Redspine M1 run-all: root=$ROOT"
echo "compiler: $("$BLOOD" --version 2>&1 | head -1) ($BLOOD)"
if [ -f "$PDFIUM_LIB" ]; then echo "pdfium: $PDFIUM_LIB"; else echo "pdfium: NOT FOUND at $PDFIUM_LIB (S3 PDFium checks will be skipped)"; fi
echo "logs: $LOG_DIR"
echo

declare -a ROWS=()
PASSES=0; FAILS=0; SKIPS=0

record() {
  local status="$1" name="$2" detail="${3:-}"
  detail="${detail//|//}"
  detail="${detail//$'\r'/}"
  detail="${detail//$'\n'/ }"
  if [ "${#detail}" -gt 200 ]; then detail="${detail:0:197}..."; fi
  ROWS+=("${status}|${name}|${detail}")
  case "$status" in
    PASS) PASSES=$((PASSES + 1)) ;;
    FAIL) FAILS=$((FAILS + 1)) ;;
    SKIP) SKIPS=$((SKIPS + 1)) ;;
  esac
}

run_shell() {
  local name="$1" required="$2" func="$3"
  local slug log rc detail
  slug=$(printf '%s' "$name" | tr -c 'A-Za-z0-9_.-' '_')
  log="$LOG_DIR/$slug.log"
  echo "==> $name"
  if ( cd "$ROOT"; set -eo pipefail; "$func" ) >"$log" 2>&1; then
    detail=$(tail -n 3 "$log" | tr '\n' ' ' | tr -d '\r' | cut -c1-190)
    record PASS "$name" "$detail"
  else
    rc=$?
    if [ "$required" = "1" ]; then
      record FAIL "$name" "exit $rc; log=$log"
      {
        echo "--- FAILED: $name (exit $rc) ---"
        tail -n 20 "$log" | sed 's/^/  /'
      } >&2
    else
      detail=$(tail -n 2 "$log" | tr '\n' ' ' | tr -d '\r' | cut -c1-170)
      record SKIP "$name" "optional check failed (exit $rc): $detail; log=$log"
    fi
  fi
}

# ---------- check functions ----------
check_root_check() {
  "$BLOOD" check
}

check_n1_tests() { "$BLOOD" test spikes/n1-http; }
check_a1_tests() { "$BLOOD" test spikes/a1-acquire; }
check_s6_tests() { "$BLOOD" test spikes/s6-sync; }
check_d1_tests() { "$BLOOD" test spikes/d1-store; }
check_reader_tests() { cd "$SPIKES/s1-s2-reader"; "$BLOOD" test .; }
check_integration_tests() { "$BLOOD" test spikes/integration; }

check_s3_tests() {
  cd "$SPIKES/s3-pdf"
  "$BLOOD" test .
  echo "pdfium_lib=$PDFIUM_LIB"
}

check_s3_bench() {
  cd "$SPIKES/s3-pdf"
  mkdir -p "$TMP_ROOT/redspine-pdfium-test"
  "$BLOOD" build redspine_cli.pdf.main -o "$TMP_ROOT/redspine-pdfium-test/spike_bench"
  "$TMP_ROOT/redspine-pdfium-test/spike_bench" > "$LOG_DIR/s3_bench.out"
  grep -q 'pdfium_build=chromium/8218' "$LOG_DIR/s3_bench.out"
  grep -q 'pdfium real_dummy pages=1' "$LOG_DIR/s3_bench.out"
  grep -q 'sha256=ea27272796d13a02896b3a9470d61eb24ef40462d8cff471c7c7a94ce154005f' "$LOG_DIR/s3_bench.out"
  grep -q 'pdfium simple_2page pages=2 p0=400x300' "$LOG_DIR/s3_bench.out"
  grep -q 'sha256=8b75cc3ab722623fa78e6b99fc43d30bcbb721f8193d89d6bce9134c5808eee2' "$LOG_DIR/s3_bench.out"
  grep -q 'sha256=c548e20e8f9c2efa7802beae8642985e119dd49b3412b48bf80987ccabe5aafe' "$LOG_DIR/s3_bench.out"
  grep -q 'pdfium encrypted_rc4.pdf open=error error=RasterError.DocumentEncrypted' "$LOG_DIR/s3_bench.out"
  grep -E 'pdfium_build=|pdfium real_dummy pages=|pdfium simple_2page pages=|sha256=31e0|pdfium encrypted_rc4' "$LOG_DIR/s3_bench.out" | head -8
  echo "pdfium_lib=$PDFIUM_LIB"
}

check_s4_tests() {
  cd "$SPIKES/s4-android"
  bash run-tests.sh
}

check_s4_apk() {
  cd "$SPIKES/s4-android"
  test -s artifacts/redspine-spike-debug.apk
  echo "3c73fd97aa64536b0b2e81cffc21e898b727e731c6acd20511d47e4c788441e2  artifacts/redspine-spike-debug.apk" | sha256sum -c -
  ( cd artifacts && sha256sum -c SHA256SUMS )
  stat -c 'size=%s bytes' artifacts/redspine-spike-debug.apk
}

check_s4_apk_verify() {
  cd "$SPIKES/s4-android"
  local out zout badging
  out=$("$ANDROID_BT/apksigner" verify --verbose --print-certs artifacts/redspine-spike-debug.apk)
  printf '%s\n' "$out" | head -6
  printf '%s\n' "$out" | grep -q '^Verifies$'
  printf '%s\n' "$out" | grep -q 'Signer #1 certificate DN: CN=Redspine Spike, O=Redspine, C=US'
  zout=$("$ANDROID_BT/zipalign" -c -P 16 -v 4 artifacts/redspine-spike-debug.apk)
  printf '%s\n' "$zout" | tail -2
  badging=$("$ANDROID_BT/aapt2" dump badging artifacts/redspine-spike-debug.apk)
  printf '%s\n' "$badging" | head -3
  printf '%s\n' "$badging" | grep -q "package: name='dev.luis.redspine.spike'"
  printf '%s\n' "$badging" | grep -q "native-code: 'arm64-v8a'"
  printf '%s\n' "$badging" | grep -q "launchable-activity: name='android.app.NativeActivity'"
  if unzip -l artifacts/redspine-spike-debug.apk | grep -q 'classes.dex'; then
    echo "unexpected classes.dex in APK"
    return 1
  fi
  echo "APK verify OK: signed, 16K aligned, NativeActivity, arm64-v8a, no classes.dex"
}

check_s5_artifacts() {
  cd "$SPIKES/s5-web"
  test -s web/surface.wasm
  test -s web/index.html
  test -s fallback/redspine-admin-fallback
  test -x fallback/redspine-admin-fallback
  echo "a16bbdef6b561c647b33f86521fbf723c90c7a3297ea4811cb55d9208cec9218  web/surface.wasm" | sha256sum -c -
  echo "6e02b94d2d28e017538af557a91992c945215b723c2cebcf43885e0dc2717824  web/index.html" | sha256sum -c -
  echo "9c2013cc500aebc5ca313775540636779c94de1d504cd7ae91299b81cd51709b  fallback/redspine-admin-fallback" | sha256sum -c -
  head -c 4 web/surface.wasm | od -An -tx1 | tr -d ' \n' | grep -q '^0061736d$'
  grep -q 'wasm-unsafe-eval' web/index.html
  local f
  for f in host.js render.js window.js editor.js abi.js trap.js ui.wgsl; do
    test -s "web/$f"
  done
  test "$(ls web/*.js | wc -l)" -eq 6
  echo "S5 artifacts OK: wasm magic 0061736d, 6 JS + ui.wgsl, index CSP, fallback executable"
}

check_s5_fallback_smoke() {
  cd "$SPIKES/s5-web"
  local out
  out=$(python3 scripts/fallback_smoke.py)
  printf '%s\n' "$out"
  printf '%s\n' "$out" | grep -q 'FALLBACK SMOKE OK'
}

check_s5_web_smoke() {
  cd "$SPIKES/s5-web"
  local out
  out=$(timeout 90 python3 scripts/web_smoke.py)
  printf '%s\n' "$out"
  printf '%s\n' "$out" | grep -q 'WEB SMOKE OK'
  echo "firefox=$(firefox --version 2>/dev/null | head -1)"
}

check_a1_e2e() {
  cd "$SPIKES/a1-acquire"
  local out
  out=$(bash scripts/run_e2e.sh)
  printf '%s\n' "$out"
  printf '%s\n' "$out" | grep -q '^E2E_OK$'
  printf '%s\n' "$out" | grep -q 'MOCK MOCK_OK'
  printf '%s\n' "$out" | grep -q 'DENY_OK default policy rejected loopback DCC offer'
}

_free_port() {
  python3 - <<'PY'
import socket
s = socket.socket()
s.bind(("127.0.0.1", 0))
print(s.getsockname()[1])
s.close()
PY
}

_start_n1() {
  local port="$1" log="$2"
  "$TMP_ROOT/redspine-n1/spike_http_server" --port "$port" >"$log" 2>&1 &
  local pid=$!
  local ready=0
  for _ in $(seq 1 100); do
    if curl -fsS "http://127.0.0.1:$port/healthz" >/dev/null 2>&1; then
      ready=1
      break
    fi
    sleep 0.05
  done
  if [ "$ready" != "1" ]; then
    echo "N1 server failed to become ready on port $port"
    cat "$log"
    kill "$pid" 2>/dev/null || true
    wait "$pid" 2>/dev/null || true
    return 1
  fi
  N1_PID=$pid
}

_stop_n1() {
  if [ -n "${N1_PID:-}" ]; then
    kill "$N1_PID" 2>/dev/null || true
    wait "$N1_PID" 2>/dev/null || true
    N1_PID=""
  fi
}

check_n1_build() {
  cd "$SPIKES/n1-http"
  mkdir -p "$TMP_ROOT/redspine-n1"
  "$BLOOD" build --release spike_http.main -o "$TMP_ROOT/redspine-n1/spike_http_server"
  stat -c 'size=%s bytes' "$TMP_ROOT/redspine-n1/spike_http_server"
}

check_n1_live() {
  local port log out
  port=$(_free_port)
  log="$LOG_DIR/n1_live_server.log"
  N1_PID=""
  trap _stop_n1 EXIT
  _start_n1 "$port" "$log"
  out=$(python3 "$SPIKES/n1-http/live_test.py" "$port")
  printf '%s\n' "$out"
  printf '%s\n' "$out" | grep -q 'SUMMARY: 28 passed, 0 failed'
  _stop_n1
  trap - EXIT
  echo "server_log=$log"
}

check_n1_load() {
  local port log out
  port=$(_free_port)
  log="$LOG_DIR/n1_load_server.log"
  N1_PID=""
  trap _stop_n1 EXIT
  _start_n1 "$port" "$log"
  out=$(python3 "$SPIKES/n1-http/load_test.py" "$port" 300 300 16)
  printf '%s\n' "$out"
  printf '%s\n' "$out" | grep -q 'sequential keep-alive: n=300 errors=0'
  printf '%s\n' "$out" | grep -q 'concurrent x16: n=300 errors=0'
  _stop_n1
  trap - EXIT
}

check_integration_binary() {
  cd "$SPIKES/integration"
  "$BLOOD" build spike_integration.main -o "$TMP_ROOT/redspine-integration-bin"
  local out_root out_pkg
  out_root=$( cd "$ROOT" && "$TMP_ROOT/redspine-integration-bin" )
  printf '%s\n' "$out_root"
  printf '%s\n' "$out_root" | grep -q '^INTEGRATION_OK '
  out_pkg=$( cd "$SPIKES/integration" && "$TMP_ROOT/redspine-integration-bin" )
  if [ "$out_root" != "$out_pkg" ]; then
    echo "integration output differs between repo root and package cwd"
    return 1
  fi
  echo "integration binary deterministic from repo root and package cwd"
}

# ---------- run checks in sequence ----------
run_shell "root blood check" 1 check_root_check

run_shell "N1 native blood test (9)" 1 check_n1_tests
run_shell "A1 native blood test (23)" 1 check_a1_tests
run_shell "S6 native blood test (21)" 1 check_s6_tests
run_shell "D1 native blood test (11, incl. bench)" 1 check_d1_tests
run_shell "S1+S2 reader native blood test (31)" 1 check_reader_tests
run_shell "integration package blood test (2)" 1 check_integration_tests

if [ -f "$PDFIUM_LIB" ]; then
  run_shell "S3 native blood test (9, package cwd)" 1 check_s3_tests
  run_shell "S3 benchmark/evidence (PDFium render)" 1 check_s3_bench
else
  record SKIP "S3 native blood test (9, package cwd)" "libpdfium missing at $PDFIUM_LIB (SPIKE_PDFIUM_LIB)"
  record SKIP "S3 benchmark/evidence (PDFium render)" "libpdfium missing at $PDFIUM_LIB (SPIKE_PDFIUM_LIB)"
fi

run_shell "S4 run-tests.sh (core tests + root check)" 1 check_s4_tests
run_shell "S4 APK existence + SHA-256" 1 check_s4_apk
if [ -x "$ANDROID_BT/apksigner" ] && [ -x "$ANDROID_BT/zipalign" ] && [ -x "$ANDROID_BT/aapt2" ]; then
  run_shell "S4 APK apksigner/zipalign/aapt2 verify" 1 check_s4_apk_verify
else
  record SKIP "S4 APK apksigner/zipalign/aapt2 verify" "SDK build-tools tools not found at $ANDROID_BT"
fi
if [ -x "$ANDROID_SDK_ROOT_DIR/platform-tools/adb" ]; then
  ADB_DEVICES=$("$ANDROID_SDK_ROOT_DIR/platform-tools/adb" devices 2>/dev/null | awk 'NR>1 && $2=="device" {print $1}' || true)
else
  ADB_DEVICES=""
fi
if [ -n "$ADB_DEVICES" ]; then
  record SKIP "S4 Android runtime on device/emulator" "device(s) attached ($ADB_DEVICES) but M1 has no automated on-device test"
else
  record SKIP "S4 Android runtime on device/emulator" "no device/emulator attached (adb devices empty; APK runtime unverified)"
fi

run_shell "S5 wasm bundle + fallback artifact check" 1 check_s5_artifacts
run_shell "S5 fallback HTTP smoke" 1 check_s5_fallback_smoke
if command -v firefox >/dev/null 2>&1; then
  run_shell "S5 web smoke (headless Firefox wasm)" 1 check_s5_web_smoke
else
  record SKIP "S5 web smoke (headless Firefox wasm)" "firefox not found in PATH"
fi

run_shell "N1 build release server" 1 check_n1_build
run_shell "N1 live server + live_test.py (28)" 1 check_n1_live
run_shell "N1 load_test.py optional" 0 check_n1_load

run_shell "A1 mock E2E run_e2e.sh" 1 check_a1_e2e
run_shell "integration binary end-to-end run" 1 check_integration_binary

# ---------- summary table ----------
echo
echo "================ REDSPINE M1 RUN-ALL SUMMARY ================"
printf '%-6s | %-46s | %s\n' "STATUS" "CHECK" "DETAIL"
printf '%-6s-+-%-46s-+-%s\n' "------" "----------------------------------------------" "------------------------------------------------------------"
for row in "${ROWS[@]}"; do
  IFS='|' read -r status name detail <<< "$row"
  printf '%-6s | %-46s | %s\n' "$status" "$name" "$detail"
done
echo "--------------------------------------------------------------"
echo "PASS=$PASSES FAIL=$FAILS SKIP=$SKIPS  logs=$LOG_DIR"
if [ "$FAILS" -ne 0 ]; then
  echo "RUN-ALL: FAIL"
  exit 1
fi
echo "RUN-ALL: PASS"
