#!/usr/bin/env bash
# M2 product verification: server + ingest + sync + metadata + web admin + egress + Android app build.
# Requires Blood v0.0.19 at /tmp/opencode/blood-bin/v0.0.19/blood (override BLOOD_BIN),
# Firefox for the headless browser smoke, Android SDK/NDK (ANDROID_HOME or /tmp/opencode/android-sdk)
# for the APK build, and network access for public TLS/OpenLibrary checks. The Android on-device
# runtime test is separate: python3 packages/android/scripts/runtime_test.py (needs an emulator/device).
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
BLOOD_BIN="${BLOOD_BIN:-/tmp/opencode/blood-bin/v0.0.19/blood}"
export PATH="$(dirname "$BLOOD_BIN"):$PATH"
LOG_DIR="${M2_LOG_DIR:-/tmp/opencode/sanguine-m2-$(date +%Y%m%d-%H%M%S)}"
mkdir -p "$LOG_DIR"
PASS=0
FAIL=0
STEP_LOG="$LOG_DIR/steps.log"

run_step() {
  local name="$1"; shift
  local out="$LOG_DIR/${name}.log"
  if "$@" > "$out" 2>&1; then
    PASS=$((PASS + 1))
    printf 'PASS %-32s %s\n' "$name" "$(grep -E 'ok: check|ok listed=|SUMMARY:|METADATA_LIVE_TESTS|INGEST_LIVE_TESTS|TLS_LIVE_TESTS|WEB REAL SMOKE OK|^ok: built' "$out" | tail -1)" | tee -a "$STEP_LOG"
  else
    FAIL=$((FAIL + 1))
    printf 'FAIL %-32s (see %s)\n' "$name" "$out" | tee -a "$STEP_LOG"
    tail -25 "$out" | sed 's/^/  | /' | tee -a "$STEP_LOG"
  fi
}

run_step root_check blood check
run_step sync_store_tests blood test packages/sync-store
run_step server_tests blood test packages/server
run_step egress_check bash -c "cd packages/egress && blood check ."
run_step egress_tests bash -c "cd packages/egress && blood test ."
run_step build_server blood build --release sanguine_server.main -o /tmp/opencode/sanguine-server
run_step build_web_wasm bash -c "cd packages/web && blood build sanguine_web.web --target wasm32-unknown-unknown --emit cdylib -o web/surface.wasm"
run_step web_model_tests bash -c "cd packages/web && blood test src/model_tests.blood --engine vm"
run_step build_egress_cli blood build sanguine_egress.main -o /tmp/opencode/sanguine-egress
run_step metadata_check bash -c "cd packages/metadata && blood check ."
run_step metadata_tests bash -c "cd packages/metadata && blood test ."
run_step build_metadata_cli blood build sanguine_metadata.main -o /tmp/opencode/sanguine-metadata
run_step egress_live_tls bash -c "cd packages/egress && python3 scripts/tls_live_test.py"
run_step server_live_contract python3 packages/server/live_test.py --binary /tmp/opencode/sanguine-server --port 18082
run_step server_live_sync python3 packages/server/live_sync_test.py --binary /tmp/opencode/sanguine-server --port 18083
run_step server_live_ingest python3 packages/server/live_ingest_test.py --binary /tmp/opencode/sanguine-server --port 18089
run_step server_live_metadata python3 packages/server/live_metadata_test.py --binary /tmp/opencode/sanguine-server --port 18084
run_step web_real_smoke python3 packages/web/scripts/web_real_smoke.py
run_step android_tests bash -c "cd packages/android && ./run-tests.sh"
run_step android_build_apk bash -c "cd packages/android && ./build-apk.sh"

echo "M2_CHECKS PASS=$PASS FAIL=$FAIL"
echo "logs: $LOG_DIR"
[ "$FAIL" -eq 0 ]