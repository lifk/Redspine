#!/usr/bin/env bash
# Pure Blood checks/tests for Redspine Reader Android (host tests use the clang wrapper).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [ -z "${BLOOD_BIN:-}" ]; then
  if command -v blood >/dev/null 2>&1; then BLOOD_BIN="$(command -v blood)"; else BLOOD_BIN="$HOME/.blood/bin/blood"; fi
fi
export PATH="$(dirname "$BLOOD_BIN"):$PATH"
export BLOOD_CC="$ROOT/tools/clang-gnu"
cd "$ROOT/core"
"$BLOOD_BIN" check
"$BLOOD_BIN" test "$ROOT/core"
cd "$ROOT"
unset BLOOD_CC
"$BLOOD_BIN" check
