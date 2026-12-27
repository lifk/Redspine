#!/usr/bin/env bash
# Build the Redspine server with the shared 0.2.<commit_count> version embedded (same
# formula as packages/android/build-apk.sh). Restores the checked-in fallback afterwards
# so a local build does not leave the tracked generated file dirty.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VERSION_FILE="$ROOT/packages/server/src/version_gen.blood"
BACKUP="$(mktemp)"
cp "$VERSION_FILE" "$BACKUP"
restore() {
  cp "$BACKUP" "$VERSION_FILE"
  rm -f "$BACKUP"
}
trap restore EXIT
bash "$ROOT/scripts/version.sh" --write
if [ -n "${BLOOD_BIN:-}" ]; then BLOOD="$BLOOD_BIN"
elif command -v blood >/dev/null 2>&1; then BLOOD="$(command -v blood)"
elif [ -x "$HOME/.blood/bin/blood" ]; then BLOOD="$HOME/.blood/bin/blood"
else echo "Blood toolchain not found (set BLOOD_BIN)" >&2; exit 1
fi
( cd "$ROOT" && "$BLOOD" build "$@" )
