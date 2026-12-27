#!/usr/bin/env bash
# Build and start the Docker Compose server with the shared commit-count version.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [ -z "${REDSPINE_VERSION_NAME:-}" ] && [ -z "${REDSPINE_COMMIT_COUNT:-}" ] && [ -z "${REDSPINE_VERSION_CODE:-}" ]; then
  if command -v git >/dev/null 2>&1 && git -C "$ROOT" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    export REDSPINE_COMMIT_COUNT="$(git -C "$ROOT" rev-list --count HEAD 2>/dev/null || true)"
  fi
fi
cd "$ROOT"
exec docker compose up --build -d "$@"
