#!/usr/bin/env bash
# Local-only mock E2E for the A1 acquisition spike. Binds 127.0.0.1 only.
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/.." && pwd)
if [ -z "${BLOOD:-}" ]; then BLOOD="$(command -v blood || echo "$HOME/.blood/bin/blood")"; fi
WORK=$(mktemp -d "${TMPDIR:-/tmp}/redspine-a1-e2e.XXXXXX")
MOCK_PIDS=()
cleanup() {
  for pid in "${MOCK_PIDS[@]:-}"; do kill "$pid" 2>/dev/null || true; done
}
trap cleanup EXIT

cd "$ROOT"

wait_port() {
  local file=$1
  for _ in $(seq 1 100); do
    [ -f "$file" ] && return 0
    sleep 0.05
  done
  return 1
}

echo "== positive E2E: explicit --test-loopback policy with loopback mock =="
mkdir -p "$WORK/out"
python3 mock/mock_server.py \
  --port-file "$WORK/port" \
  --results fixtures/result_list.txt \
  --book-zip fixtures/book.zip \
  --log-file "$WORK/mock.log" \
  --query dune > "$WORK/mock.stdout" 2>&1 &
MOCK_PID=$!
MOCK_PIDS+=("$MOCK_PID")
wait_port "$WORK/port"
PORT=$(cat "$WORK/port")
echo "mock_port=$PORT"
if ! "$BLOOD" run spike_acquire.main -- \
  127.0.0.1 "$PORT" '#ebooks' Redspine search dune "$WORK/out" --test-loopback \
  > "$WORK/client.log" 2>&1; then
  echo "CLIENT_FAILED"
  cat "$WORK/client.log"
  cat "$WORK/mock.log"
  exit 1
fi
if ! wait "$MOCK_PID"; then
  echo "MOCK_FAILED"
  cat "$WORK/mock.log"
  exit 1
fi
cat "$WORK/client.log"
echo "--- mock log ---"
cat "$WORK/mock.log"
echo "--- quarantine files ---"
find "$WORK/out" -type f -exec ls -l {} \; -exec sha256sum {} \;
grep -q '^E2E_OK$' "$WORK/client.log"
grep -q 'MOCK MOCK_OK' "$WORK/mock.log"

echo
echo "== negative E2E: default DCC policy must reject loopback offer =="
mkdir -p "$WORK/out-default"
python3 mock/mock_server.py \
  --port-file "$WORK/port2" \
  --results fixtures/result_list.txt \
  --book-zip fixtures/book.zip \
  --log-file "$WORK/mock-default.log" \
  --query dune > "$WORK/mock-default.stdout" 2>&1 &
MOCK2_PID=$!
MOCK_PIDS+=("$MOCK2_PID")
wait_port "$WORK/port2"
PORT2=$(cat "$WORK/port2")
if "$BLOOD" run spike_acquire.main -- \
  127.0.0.1 "$PORT2" '#ebooks' Redspine search dune "$WORK/out-default" \
  > "$WORK/client-default.log" 2>&1; then
  echo "DEFAULT_POLICY_UNEXPECTEDLY_ACCEPTED"
  exit 1
fi
cat "$WORK/client-default.log"
grep -q 'DCC policy rejected offer' "$WORK/client-default.log"
wait "$MOCK2_PID" || true
grep -q 'DccReject.IpNotPublic' "$WORK/mock-default.log" || true
# The mock reports no echo/book because the client refused the offer before connecting.
echo "DENY_OK default policy rejected loopback DCC offer"
echo
echo "work_dir=$WORK"