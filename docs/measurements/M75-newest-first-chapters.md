# M75 — Newest-first chapter ordering default

**Date:** 2027-01-01  
**Scope:** Chapter list defaults and reset behavior.

## Changes

- `Model.work_chapters_newest_first` now defaults to `true`, so Work Detail chapter lists show newest chapters first by default.
- `reset_chapter_state` (opening a work) and `reset_chapter_controls` restore newest-first ordering along with filter/sort/search defaults.
- The Chapter options sheet still supports manually switching to "Oldest first"; reader next/previous chapter navigation continues using canonical ascending chapter order.
- Updated model tests for the new default and reset behavior.

## Verification

- `blood check --all-errors`: OK.
- `python3 scripts/check_architecture.py`: OK; `blood lint`: exit 0.
- Client model tests: **179/179**; server **100/100**; full offline + Android gate **PASS=26 FAIL=0** in **118 s**.
- Artifacts: `surface.wasm` **4,868,284 bytes**, APK **0.2.232 / versionCode 1232** SHA-256 `a5fbede45d46ea561a123bed48f781822ca51a1749c4867e093f6f3b38527b94`.
