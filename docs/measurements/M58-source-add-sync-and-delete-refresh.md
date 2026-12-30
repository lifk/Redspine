# M58 — Metadata-only source add with chapter sync; delete forces library refresh

**Date:** 2026-12-30  
**Follow-up to:** M57 source add and delete copy.

## Changes

- **Source add-to-library no longer sends chapters:** client `add_source_result_to_library` posts only metadata (remote id, title, author, summary, cover, URL, artist, status, genres, optional library). On success it opens Work Detail and immediately calls `sync_work_chapters()`, which posts `/api/v1/works/{id}/chapters/sync`, imports chapters, and reloads the chapter list.
- **Server add is always immediate:** `handle_source_add_to_library` creates/reuses the work and returns without fetching chapters synchronously. It still accepts explicit `chapters` for backward compatibility (and keeps the 1 MiB cap from M57), but the current client sends none. A failed/slow chapter fetch no longer blocks adding the work; Work Detail shows sync status and can retry.
- **Delete refreshes cached library on Android:** `on_delete_work` clears `works_loaded` and `overview_loaded`, removes the deleted work from the in-memory `m.works` list immediately, then `enter_catalog()` forces fresh `/api/v1/works` and `/api/v1/reading/overview` requests. Previously `enter_catalog()` skipped refresh on Android when the works cache was considered current, leaving the deleted item visible.

## Regression coverage

- Server API test: metadata-only add returns HTTP 201 with `chapters_added=0`, work exists, chapter list empty; existing 700-chapter compatibility test still passes.
- Client model test: add request contains no `chapters`, opens Work Detail, queues `POST /api/v1/works/{id}/chapters/sync` and refreshes catalog; Android cached delete test verifies immediate removal from `works` and forced Works + Overview GETs.

## Verification

- `blood check`: OK.
- Client model tests: **149/149**.
- Server API tests: **22/22**; full server **72/72** via gate.
- Offline gate: **PASS=20 FAIL=0** (web real smoke OK).
- Phase 4 emulator QA last run on M56/0.2.159: **136/136**; not rerun for this focused server/model flow.
- Final APK: **version 0.2.161 / versionCode 1161**, SHA-256 `f8d07a0edf35d117fc42f504bbc61c8797fc0a926a9d99b0bfa72f4414c7294e` at `packages/android/artifacts/redspine-android-debug.apk` (artifacts not committed).
