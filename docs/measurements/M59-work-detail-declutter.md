# M59 — Work Detail declutter for external works

**Date:** 2026-12-30  
**Follow-up to:** M55 Work Detail cleanup and M58 metadata-only source add.

## Goal

Compare the Redspine Work Detail on an external manga series with Mihon/Tachiyomi, LNReader, Kavita and Readest detail patterns, then reduce permanently-visible controls without losing Redspine's Obsidian & Crimson identity.

## Changes

- **Compact cover header for external works:** phone/compact layouts now use a 96×144-ish cover beside title, author, source pill and chips instead of a tall centered cover panel. Desktop/fold keep the side-by-side cover header with the crimson spine.
- **Single page for external works:** removed the redundant About/Reading tabs for source-linked works (both previously showed the chapters panel). Local books keep About/Reading/Copies/Metadata unchanged.
- **Collapsible synopsis:** long descriptions collapse to ~3 lines on phone with a `Read more` / `Show less` toggle; the full description remains one tap away.
- **Compact shelves row:** libraries/shelves is now one compact hairline row with its icon and Manage/Add action instead of a full card.
- **Lean chapter panel:** header keeps Chapters + count, Sync, and one sliders icon for `Chapter options`. The always-visible grid of order/filter/sort/select/download/search/refresh-override controls is gone. Chapter rows use icon-only download/remove and read/unread controls with status/date in a compact metadata line; active filters show a small `N of M · filter · sort` summary.
- **Chapter options sheet:** sort order (oldest/newest, chapters ↑/↓, published ↑/↓, title A–Z), filters (all/unread/read/reading/downloaded/bookmarked), chapter search, select chapters, download unread, reset controls and the rarely used per-work refresh override live in a scrollable bottom sheet/modal with Done/Close.
- **Sticky next-chapter CTA:** phone uses the existing bottom action bar for `Continue Ch. N` / `Start Ch. N` on external works; fold/desktop show it in the top bar/rail. Removed the duplicate large CTA from the external chapter panel.
- **Interaction check:** verified `Read more`/`Show less`, opening `Chapter options`, selecting `Unread` (shows `114 of 115 · Unread`) and resetting to All through the real Web shared client at 390×844, 712×900 and 1440×900.

## Files

- `packages/client/src/ui.blood` — compact external hero, external single-page layout, collapsible synopsis, compact shelves row, lean chapter rows, chapter options sheet, chapter CTA in action/top bars.
- `packages/client/src/model.blood` — `work_description_expanded`, `work_chapters_sheet_open`, chapter order/filter/sort choice setters and resets, description/sheet methods and Back handling.
- `packages/client/src/model_tests.blood` — added model regression for description collapse and chapter options state.
- `packages/web/web/surface.wasm` — rebuilt shared Web renderer.

## Verification

- `blood check`: OK.
- Client model tests: **150/150**.
- Server tests: **72/72** (API **22/22**).
- Android core tests: **56/56**.
- Offline gate `REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 REDSPINE_SKIP_ANDROID=1 bash scripts/verify-m2.sh`: **PASS=20 FAIL=0** (web real smoke OK).
- Visual captures: phone/fold/desktop external Work Detail plus expanded synopsis, chapter options, and unread filter under `/tmp/opencode/work-detail-review/`.
- Phase 4 emulator runtime QA on **0.2.163**: **136/136** checks (`phase4_runtime_test.py`, 0 failures, crash log empty); refreshed evidence under `packages/android/evidence/phase4/`.
- APK: **0.2.163 / versionCode 1163**, SHA-256 `bbd4dea6e982d7f30d50022db877fc4b27bf5d20750890ca344d31bfac85fbae`.
