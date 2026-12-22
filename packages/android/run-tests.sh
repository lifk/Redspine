#!/usr/bin/env bash
# Pure Blood checks/tests for Sanguine Reader Android (host tests use the clang wrapper).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BLOOD_BIN="${BLOOD_BIN:-/tmp/opencode/blood-bin/v0.0.19/blood}"
export PATH="$(dirname "$BLOOD_BIN"):$PATH"
export BLOOD_CC="$ROOT/tools/clang-gnu"
cd "$ROOT/core"
"$BLOOD_BIN" check
"$BLOOD_BIN" test
cd "$ROOT"
unset BLOOD_CC
"$BLOOD_BIN" check
