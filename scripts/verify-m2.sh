#!/usr/bin/env bash
# Product verification: server + ingest + sync + metadata + WebView + egress + Android app build.
# Requires Blood v0.0.29 on PATH (or BLOOD_BIN), Firefox for the headless browser smoke, and an
# Android SDK/NDK (ANDROID_HOME / ANDROID_SDK_ROOT, ~/Android/Sdk, or ~/.cache/android-sdk) for the APK build.
# Public-network checks (public TLS endpoints, OpenLibrary lookup, web metadata lookup) run by
# default; set REDSPINE_SKIP_PUBLIC=1 + TLS_LOCAL_ONLY=1 for an offline-only CI gate.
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

if [ -z "${BLOOD_BIN:-}" ]; then
  if command -v blood >/dev/null 2>&1; then
    BLOOD_BIN="$(command -v blood)"
  elif [ -x "$HOME/.blood/bin/blood" ]; then
    BLOOD_BIN="$HOME/.blood/bin/blood"
  else
    echo "Blood v0.0.29 not found: put blood on PATH or set BLOOD_BIN" >&2
    exit 2
  fi
fi
if [ "${BLOOD_BIN#*/}" != "$BLOOD_BIN" ]; then
  export PATH="$(cd "$(dirname "$BLOOD_BIN")" && pwd):$PATH"
fi
export BLOOD_BIN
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

run_step() {
  local name="$1"; shift
  local out="$LOG_DIR/${name}.log"
  if "$@" > "$out" 2>&1; then
    PASS=$((PASS + 1))
    printf 'PASS %-32s %s\n' "$name" "$(grep -E 'ok: check|ok listed=|ok: agent docs check|SUMMARY:|METADATA_LIVE_TESTS|INGEST_LIVE_TESTS|ACQUIRE_LIVE_TESTS|BACKUP_TEST_OK|CALIBRE_TEST_OK|TLS_LIVE_TESTS|WEB REAL SMOKE OK|^ok: built' "$out" | tail -1)" | tee -a "$STEP_LOG"
  else
    FAIL=$((FAIL + 1))
    printf 'FAIL %-32s (see %s)\n' "$name" "$out" | tee -a "$STEP_LOG"
    tail -25 "$out" | sed 's/^/  | /' | tee -a "$STEP_LOG"
  fi
}

run_step root_check bash -c "blood check && python3 scripts/check_architecture.py && blood test packages/protocol && blood test packages/epub && blood test packages/cli && blood lint --format=compact >/dev/null"
run_step sync_store_tests blood test packages/sync-store
run_step server_tests blood test packages/server
run_step egress_check bash -c "cd packages/egress && blood check . && cd ../egress_tls && blood check ."
run_step egress_tests bash -c "cd packages/egress && blood test . && cd ../egress_tls && blood test ."
run_step build_server bash scripts/build-server.sh --release redspine_server.main -o "$SERVER_BIN"
run_step build_web_wasm bash -c "cd packages/web && blood build redspine_web.web --target wasm32-unknown-unknown --emit cdylib -o web/surface.wasm"
run_step web_model_tests bash -c "cd packages/client && blood test src/model_tests.blood --engine vm"
run_step build_egress_cli blood build redspine_cli.egress.main -o "$EGRESS_BIN"
run_step metadata_check bash -c "cd packages/metadata && blood check ."
run_step metadata_tests bash -c "cd packages/metadata && blood test ."
run_step build_metadata_cli blood build redspine_cli.metadata.main -o "$METADATA_BIN"
run_step build_backup_cli blood build --release redspine_cli.backup.main -o "$BACKUP_BIN"
run_step egress_live_tls bash -c "cd packages/egress && python3 scripts/tls_live_test.py"
run_step server_live_contract python3 packages/server/live_test.py --binary "$SERVER_BIN" --port 18082
run_step server_live_sync python3 packages/server/live_sync_test.py --binary "$SERVER_BIN" --port 18083
run_step server_live_ingest python3 packages/server/live_ingest_test.py --binary "$SERVER_BIN" --port 18089
run_step server_live_acquire python3 packages/server/live_acquire_test.py --binary "$SERVER_BIN" --port 18098
run_step backup_restore python3 scripts/backup_test.py --binary "$SERVER_BIN" --port 18095 --backup-bin "$BACKUP_BIN"
run_step calibre_import python3 scripts/calibre_test.py --binary "$SERVER_BIN" --port 18096
if [ "${REDSPINE_SKIP_PUBLIC:-0}" != "1" ]; then
  run_step server_live_metadata python3 packages/server/live_metadata_test.py --binary "$SERVER_BIN" --port 18084
fi
run_step web_real_smoke python3 packages/web/scripts/web_real_smoke.py
if [ "${REDSPINE_SKIP_ANDROID:-0}" != "1" ]; then
  run_step android_tests bash -c "cd packages/android && ./run-tests.sh"
  run_step android_build_apk bash -c "cd packages/android && ./build-apk.sh"
fi
run_step agent_docs python3 scripts/check_agent_docs.py

echo "M2_CHECKS PASS=$PASS FAIL=$FAIL"
echo "logs: $LOG_DIR"
[ "$FAIL" -eq 0 ]