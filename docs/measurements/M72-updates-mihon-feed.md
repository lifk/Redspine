# M72 — Mihon-style Updates feed

**Date:** 2027-01-01  
**Scope:** Redesign the shared Updates screen to follow Mihon's grouped chapter feed while keeping Redspine's Obsidian & Crimson theme and existing update actions.

## Changes

- **Server update metadata:** `UpdateItemView` now carries `cover_url` (thumb variant), `chapter_title`, `asset_id`, `chapter_source_id`, `source_chapter_id` and linked `series_id`. `UpdatesResponse` adds `last_updated_at` (latest source refresh / work link check / update record) and server `now_ms` for relative headers and date grouping. `refresh_all_source_links_with_smart` persists `sources_last_refresh_ms`.
- **Client model/parser:** `UpdateEntry`/`UpdatesPage` parse the new fields; model tracks `updates_last_updated_at`, `updates_now_ms`, `updates_filters_open` and `updates_upcoming_open`, with toggle/clear helpers, `updates_day_label` (Today/Yesterday/DD/MM/YYYY), `updates_date_slash` and `updates_relative_time` ("22 hours ago").
- **Mihon-style shared Updates UI:** new `ui_updates.blood` renders a flat, date-grouped feed centred to 900 px on desktop: toolbar icons in the shared top bar for filter, upcoming calendar and refresh sources; "Library last updated: … ago"; collapsible filter panel (unread/kind/source/downloaded, clear, mark all read); collapsible upcoming estimates panel; rows with 46–54 px cover thumbnails (existing external cover slot pipeline), bold truncated work title, chapter line ("Chapter 97 - …") with crimson unread dot, dimmed read rows, subtle mark read/unread check action and circular download state button (download/queued-progress/paused/error/complete), plus load more.
- **Row downloads from Updates:** added `Msg.OfflineDownloadUpdate`/`Model.offline_queue_update_entry` so rows queue without an open Work Detail; `offline_pump` now honors persisted `remote_series_id` and download persistence keeps it.
- **Icons/covers:** added a stroke `calendar` icon; Updates rows reuse reusable catalog cover slots via `updates_cover_slot` and are included in `covers_payload`.
- **Tests:** client model **177/177** (new parsing/date/panel/filter/offline-queue test), server **100/100** (new response metadata assertions). Verified visually on a seeded real server at 390×844 and 1280×800 (feed, filters, upcoming, desktop centering).

## Verification

- `blood check --all-errors`: OK.
- `python3 scripts/check_architecture.py`: OK (pure=5 batches=9 size_budget=4000).
- `blood lint --format=compact`: exit 0 (existing baseline advice only).
- Server tests: **100/100**; client tests: **177/177**; protocol/existing unit suites unchanged.
- Web real smoke + full offline/Android gate: **PASS=26 FAIL=0** in **107 s** (server **100/100**, client **177/177**, live contract **78**, sync **86**, ingest **120**, acquire **33**, TLS **21**, backup **33**, Calibre **3**, Web real smoke OK, Android build OK, agent docs OK).
- Artifacts: web `surface.wasm` rebuilt (**4,854,103 bytes**), Android APK rebuilt **0.2.229 / versionCode 1229** SHA-256 `bed27a7f12669147c9b3eed2f23d9587ee8f6f9477cf1040fcc05a3539a20a48`.
