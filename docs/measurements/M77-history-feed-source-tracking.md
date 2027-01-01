# M77 — Collapsed History feed & external-source progress tracking

**Date:** 2027-01-01  
**Scope:** Shared Web/Android History redesign, collapsed per-work/per-series History API, source-preview chapter progress/read state, and History entries for external sources not in the Library.

## What changed

- **History feed redesign:** `ui_history_screen` now mirrors the Updates feed: centered 900 px feed, top-bar search/clear/refresh icons, collapsible search panel, "Last read: … ago" meta line, Today/Yesterday/date group headers, cover thumbnails in the reusable cover slots with gradient initial fallback, reading dot + chapter/page line + source/media/time meta, row resume/delete icon actions, and load-older pagination.
- **Collapsed History API:** `GET /api/v1/reading/history` returns only the latest entry per library work and per external `(source_id, series_id)`, combined newest-first with `now_ms`. Search filters the collapsed entries; delete removes all history rows for the displayed work/series; clear clears both library and source history tables.
- **Source preview tracking (migration 26):** new `source_reading_history` table stores per-user/source/series/chapter page index/total, scroll, status, series title, chapter label, cover URL and media kind. New route `PUT /api/v1/sources/{id}/progress` (+ protocol route 137 / 136 total routes) records source-preview progress without requiring a Library work; last-page reading normalizes to finished.
- **Source chapter read state:** `POST /api/v1/sources/{id}/chapters` now attaches saved `status`, `page_index`, `page_total` and `scroll_y` per chapter from source history. SourceBrowse chapter rows dim finished chapters, show an unread dot and `Page: N` while reading, and reopen at the saved page.
- **Reader integration:** source-preview readers now debounce/flush progress to the source progress endpoint (same serialized reader progress lane), mark chapters finished at the end/explicit finish, update local source chapter rows/read state, and keep next-chapter appending scoped to the reader's source series. Library-work progress remains unchanged and golden tests keep library chapters untouched by source-preview reads.
- **History source entries:** History items carry `entry_kind`, `series_id` and `cover_url`; source entries resume directly from History without adding the series to the Library (external covers use the allowlisted source image proxy).

## Verification

- `blood check`: OK; `python3 scripts/check_architecture.py`: OK; `blood lint`: exit 0.
- Client model tests: **180/180** (added source-preview progress tracking and History source parse/resume tests); server **100/100** (collapsed per-work/per-series History, source progress PUT, source search/delete, work/source grouping and delete).
- Full offline + Android gate: **PASS=26 FAIL=0** in **111 s** (`REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 bash scripts/verify-m2.sh`).
- Live visual review on seeded server at 390×844 and 1280×800: collapsed History feed, search panel, source and library entries, covers, date groups, newest-first order and top-bar actions verified.
- Artifacts: `surface.wasm` **4,924,674 bytes**, APK **0.2.234 / versionCode 1234** SHA-256 `a5eba16d46eeb0da8f5934523ffbacfb9e7f6f142e36828a899ee5ddac9bc724`.
