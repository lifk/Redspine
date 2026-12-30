# M57 — Source add-to-library 64 KiB cap and media-type delete copy

**Date:** 2026-12-30  
**Reported issues:** (1) adding external-source manga “Overgeared” from Asura Scans failed with `request body exceeds 64 KiB`; (2) deleting a manga/library item still said `Delete book` instead of the media type.

## Root causes and fixes

- **Large source series failed add-to-library:** `handle_source_add_to_library` used the shared `source_read_body` helper capped at `SOURCE_DESCRIPTOR_BODY_MAX = 65_536`. The client includes the full fetched chapter list in the add request; long-running series exceed 64 KiB of JSON. Added `source_read_body_limited(req, max, label)`, kept 64 KiB for sibling source routes, and raised add-to-library to **1 MiB** (server-wide body buffer is 4 MiB). Error responses still report the effective cap (`request body exceeds 1 MiB`).
- **Delete copy now follows media type:** added shared model helpers `work_media_noun`, `work_media_title`, and `delete_work_label` (`manga`, `light novel`, `webtoon`, default `book`). Work Detail records `delete_media_kind` in `arm_delete`, and delete actions/confirm sheet title/body/busy text plus deletion notices/errors use the media type (`Delete manga`, `Delete manga?`, `Deleting manga…`, `Manga deleted`, `Could not delete the manga`). Book flows remain `Delete book` / `Book deleted`.

## Regression coverage

- Server API test now re-enables the test source and posts a 700-chapter add-to-library body larger than 64 KiB; verifies HTTP 201, `chapters_added=700`, and all 700 chapters stored.
- Client model test verifies delete labels for manga/light novel/webtoon/book and the manga delete flow/notice (`Manga deleted`).

## Verification

- `blood check`: OK.
- Client model tests: **148/148**.
- Server API tests: **22/22**; full server tests **72/72** via gate.
- Offline gate: **PASS=20 FAIL=0** (web real smoke OK; live contract 78, sync 86, ingest 120, acquire 33, TLS 21, backup 26 checks).
- Phase 4 emulator QA was last run on M56/0.2.159: **136/136**; no emulator QA rerun for this focused server/model fix.
- Final APK: **version 0.2.160 / versionCode 1160**, SHA-256 `3a47149a20f7aee5d5207a320649841b88c35d3f54fa11f355601bda1322f32a` at `packages/android/artifacts/redspine-android-debug.apk` (artifacts not committed).
