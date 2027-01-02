#!/usr/bin/env bash
# Product verification: server + ingest + sync + metadata + WebView + egress + Android app build.
# Requires Blood v0.0.30 on PATH (or BLOOD_BIN), Firefox for the headless browser smoke, and an
# Android SDK/NDK (ANDROID_HOME / ANDROID_SDK_ROOT, ~/Android/Sdk, or ~/.cache/android-sdk) for the APK build.
# Public-network checks (public TLS endpoints, OpenLibrary lookup, web metadata lookup) run by
# default; set REDSPINE_SKIP_PUBLIC=1 + TLS_LOCAL_ONLY=1 for an offline-only CI gate.
# --fast runs static checks + all Blood unit tests + Android core tests (no builds/live/web/APK).
# Per-step timeout defaults to 300s (override with M2_STEP_TIMEOUT; 0 disables).
# Android on-device runtime tests are separate (need an emulator/device):
#   python3 packages/android/scripts/phase4_runtime_test.py   # primary Phase 4 QA suite
#   python3 packages/android/scripts/phase4_soak_test.py      # 30-minute soak harness
#   python3 packages/android/scripts/ux_runtime_test.py
#   python3 packages/android/scripts/runtime_test.py
#   python3 packages/android/scripts/reader_runtime_test.py
#   python3 packages/android/scripts/pdf_runtime_test.py
#   python3 packages/android/scripts/tls_runtime_test.py
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

FAST=0
for arg in "$@"; do
  case "$arg" in
    --fast) FAST=1 ;;
    -h|--help)
      sed -n '2,15p' "$0" | sed 's/^# \{0,1\}//'
      exit 0
      ;;
    *)
      echo "usage: scripts/verify-m2.sh [--fast]" >&2
      exit 2
      ;;
  esac
done

if [ -z "${BLOOD_BIN:-}" ]; then
  if command -v blood >/dev/null 2>&1; then
    BLOOD_BIN="$(command -v blood)"
  elif [ -x "$HOME/.blood/bin/blood" ]; then
    BLOOD_BIN="$HOME/.blood/bin/blood"
  else
    echo "Blood v0.0.30 not found: put blood on PATH or set BLOOD_BIN" >&2
    exit 2
  fi
fi
if [ "${BLOOD_BIN#*/}" != "$BLOOD_BIN" ]; then
  export PATH="$(cd "$(dirname "$BLOOD_BIN")" && pwd):$PATH"
fi
export BLOOD_BIN
export BLOOD_TOOLCHAIN_AUTO="${BLOOD_TOOLCHAIN_AUTO:-0}"
export BLOOD_TEST_TIMEOUT_MS="${BLOOD_TEST_TIMEOUT_MS:-120000}"
if [ -z "${REDSPINE_VERSION_NAME:-}" ]; then
  REDSPINE_VERSION_NAME="$(bash "$ROOT/scripts/version.sh" --name)"
  export REDSPINE_VERSION_NAME
fi
export REDSPINE_COMMIT_COUNT="${REDSPINE_COMMIT_COUNT:-}"

BIN_DIR="${REDSPINE_BIN_DIR:-${TMPDIR:-/tmp}}"
mkdir -p "$BIN_DIR"
SERVER_BIN="$BIN_DIR/redspine-server"
EGRESS_BIN="$BIN_DIR/redspine-egress"
METADATA_BIN="$BIN_DIR/redspine-metadata"
BACKUP_BIN="$BIN_DIR/redspine-backup"
export EGRESS_BIN REDSPINE_SERVER_BIN="$SERVER_BIN" REDSPINE_SERVER="$SERVER_BIN" BACKUP_BIN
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
export ANDROID_HOME
export ANDROID_SDK_ROOT="$ANDROID_HOME"
if [ -z "${ANDROID_NDK_HOME:-}" ]; then
  NDK_DIR="$(ls -d "$ANDROID_HOME"/ndk/* 2>/dev/null | sort -V | tail -1 || true)"
  if [ -n "$NDK_DIR" ]; then export ANDROID_NDK_HOME="$NDK_DIR"; fi
fi

LOG_DIR="${M2_LOG_DIR:-${TMPDIR:-/tmp}/redspine-m2-$(date +%Y%m%d-%H%M%S)}"
mkdir -p "$LOG_DIR"
PASS=0
FAIL=0
STEP_LOG="$LOG_DIR/steps.log"
STEP_TIMEOUT="${M2_STEP_TIMEOUT:-300}"
TOTAL_START=$(date +%s)

report_step() {
  local name="$1" start="$2" end="$3" rc="$4"
  local out="$LOG_DIR/${name}.log"
  local elapsed=$((end - start))
  if [ "$rc" -eq 0 ]; then
    PASS=$((PASS + 1))
    printf 'PASS %-32s %4ss %s\n' "$name" "$elapsed" "$(grep -E 'ok: workspace checks|ok: check|ok listed=|ok: agent docs check|ok: architecture check|ok: script syntax|ok: test inventory|SUMMARY:|METADATA_LIVE_TESTS|INGEST_LIVE_TESTS|ACQUIRE_LIVE_TESTS|BACKUP_TEST_OK|CALIBRE_TEST_OK|TLS_LIVE_TESTS|WEB REAL SMOKE OK|^ok: built' "$out" | tail -1)" | tee -a "$STEP_LOG"
  else
    FAIL=$((FAIL + 1))
    if [ "$rc" -eq 124 ] || [ "$rc" -eq 137 ]; then
      printf 'FAIL %-32s %4ss timeout after %ss (see %s)\n' "$name" "$elapsed" "$STEP_TIMEOUT" "$out" | tee -a "$STEP_LOG"
    else
      printf 'FAIL %-32s %4ss (see %s)\n' "$name" "$elapsed" "$out" | tee -a "$STEP_LOG"
    fi
    tail -25 "$out" | sed 's/^/  | /' | tee -a "$STEP_LOG"
  fi
}

run_step() {
  local name="$1"; shift
  local out="$LOG_DIR/${name}.log"
  local start end rc=0
  start=$(date +%s)
  if [ "$STEP_TIMEOUT" -gt 0 ] 2>/dev/null && command -v timeout >/dev/null 2>&1; then
    timeout --signal=TERM --kill-after=10s "${STEP_TIMEOUT}s" "$@" > "$out" 2>&1
    rc=$?
  else
    "$@" > "$out" 2>&1
    rc=$?
  fi
  end=$(date +%s)
  report_step "$name" "$start" "$end" "$rc"
}

BG_PIDS=()
BG_NAMES=()
start_bg_step() {
  local name="$1"; shift
  local out="$LOG_DIR/${name}.log"
  local status="$LOG_DIR/${name}.status"
  (
    local start end rc=0
    start=$(date +%s)
    if [ "$STEP_TIMEOUT" -gt 0 ] 2>/dev/null && command -v timeout >/dev/null 2>&1; then
      timeout --signal=TERM --kill-after=10s "${STEP_TIMEOUT}s" "$@" > "$out" 2>&1
      rc=$?
    else
      "$@" > "$out" 2>&1
      rc=$?
    fi
    end=$(date +%s)
    echo "$start $end $rc" > "$status"
  ) &
  BG_PIDS+=("$!")
  BG_NAMES+=("$name")
}

wait_bg_steps() {
  local i name pid start end rc
  for i in "${!BG_PIDS[@]}"; do
    pid="${BG_PIDS[$i]}"
    name="${BG_NAMES[$i]}"
    wait "$pid" || true
    if [ -f "$LOG_DIR/${name}.status" ]; then
      read -r start end rc < "$LOG_DIR/${name}.status"
      report_step "$name" "$start" "$end" "$rc"
    else
      FAIL=$((FAIL + 1))
      printf 'FAIL %-32s crashed before status (see %s)\n' "$name" "$LOG_DIR/${name}.log" | tee -a "$STEP_LOG"
    fi
  done
  BG_PIDS=()
  BG_NAMES=()
}

# Static + fast unit gates first so regressions fail before expensive builds.
run_step script_syntax python3 scripts/check_scripts.py
run_step test_inventory python3 scripts/check_test_inventory.py
run_step root_check bash -c "blood check --all-errors --frozen && python3 scripts/check_architecture.py && python3 scripts/gen_module_index.py --check && blood test packages/protocol && blood test packages/epub && blood test packages/cli && blood lint --format=compact && echo 'ok: workspace checks'"
run_step sync_store_tests blood test packages/sync-store
run_step server_tests blood test packages/server
run_step egress_check bash -c "cd packages/egress && blood check . && cd ../egress_tls && blood check ."
run_step egress_tests blood test packages/egress packages/egress_tls
# Native is ~15-20x faster than the VM lane for the client model suite; force VM with M2_CLIENT_ENGINE=vm.
CLIENT_ENGINE="${M2_CLIENT_ENGINE:-native}"
run_step web_model_tests blood test packages/client/src/model_tests.blood packages/client/src/model_reading_web_tests.blood packages/client/src/model_parse_work_tests.blood packages/client/src/model_source_tests.blood packages/client/src/model_source_stats_tests.blood packages/client/src/model_admin_tests.blood packages/client/src/model_tracking_tests.blood packages/client/src/model_jobs_tests.blood --engine "$CLIENT_ENGINE"
run_step metadata_check bash -c "cd packages/metadata && blood check ."
run_step metadata_tests blood test packages/metadata

if [ "$FAST" != "1" ]; then
  run_step build_server bash scripts/build-server.sh --release redspine_server.main -o "$SERVER_BIN"
  run_step build_web_wasm bash -c "cd packages/web && blood build redspine_web.web --target wasm32-unknown-unknown --emit cdylib -o web/surface.wasm"
  run_step build_egress_cli blood build redspine_cli.egress.main -o "$EGRESS_BIN"
  run_step build_metadata_cli blood build redspine_cli.metadata.main -o "$METADATA_BIN"
  run_step build_backup_cli blood build --release redspine_cli.backup.main -o "$BACKUP_BIN"

  mapfile -t TEST_PORTS < <(python3 scripts/free_ports.py 7)
  if [ "${#TEST_PORTS[@]}" -ne 7 ]; then
    echo "failed to allocate 7 loopback test ports" >&2
    exit 2
  fi
  CONTRACT_PORT="${TEST_PORTS[0]}"
  SYNC_PORT="${TEST_PORTS[1]}"
  INGEST_PORT="${TEST_PORTS[2]}"
  ACQUIRE_PORT="${TEST_PORTS[3]}"
  BACKUP_PORT="${TEST_PORTS[4]}"
  CALIBRE_PORT="${TEST_PORTS[5]}"
  METADATA_PORT="${TEST_PORTS[6]}"

  # Live suites use independent temp DBs, ports and evidence files; run concurrently.
  start_bg_step egress_live_tls bash -c "cd packages/egress && python3 scripts/tls_live_test.py"
  start_bg_step server_live_contract python3 packages/server/live_test.py --binary "$SERVER_BIN" --port "$CONTRACT_PORT"
  start_bg_step server_live_sync python3 packages/server/live_sync_test.py --binary "$SERVER_BIN" --port "$SYNC_PORT"
  start_bg_step server_live_ingest python3 packages/server/live_ingest_test.py --binary "$SERVER_BIN" --port "$INGEST_PORT"
  start_bg_step server_live_acquire python3 packages/server/live_acquire_test.py --binary "$SERVER_BIN" --port "$ACQUIRE_PORT"
  start_bg_step backup_restore python3 scripts/backup_test.py --binary "$SERVER_BIN" --port "$BACKUP_PORT" --backup-bin "$BACKUP_BIN"
  start_bg_step calibre_import python3 scripts/calibre_test.py --binary "$SERVER_BIN" --port "$CALIBRE_PORT"
  if [ "${REDSPINE_SKIP_PUBLIC:-0}" != "1" ]; then
    start_bg_step server_live_metadata python3 packages/server/live_metadata_test.py --binary "$SERVER_BIN" --port "$METADATA_PORT"
  fi
  start_bg_step web_real_smoke python3 packages/web/scripts/web_real_smoke.py
  wait_bg_steps
fi

if [ "${REDSPINE_SKIP_ANDROID:-0}" != "1" ]; then
  run_step android_tests bash -c "cd packages/android && ./run-tests.sh"
  if [ "$FAST" != "1" ]; then
    run_step android_build_apk bash -c "cd packages/android && ./build-apk.sh"
  fi
fi
run_step agent_docs python3 scripts/check_agent_docs.py

TOTAL_END=$(date +%s)
echo "M2_CHECKS PASS=$PASS FAIL=$FAIL"
echo "elapsed: $((TOTAL_END - TOTAL_START))s (fast=$FAST)"
echo "logs: $LOG_DIR"
[ "$FAIL" -eq 0 ]