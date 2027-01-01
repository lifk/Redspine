# M81 — Isolate external-source reader progress between works

**Date:** 2027-01-02  
**Scope:** Fix an external-source reader bug where opening another unread series/chapter could start at the page previously reached in another item.

## Root cause

- Unread source/library chapters resumed from any nonzero `page_index` as long as their status was not `finished`, including malformed/empty/unread rows.
- Source-preview reader progress responses were applied to `source_chapters` by matching only `chapter_id`. When plugins reuse chapter ids across series (or when switching series while a progress request is in flight), the previous series' page could overwrite the newly selected series' unread chapter.
- Pending reader progress did not store its original work/source/series/chapter-label/title context, so a queued save flushed after switching readers could be built using the new series' ids; stale source chapters/pages responses were also accepted without checking source/series/chapter identity.

## What changed

- **Reading-only resume:** `open_chapter_reader`, `open_source_preview_chapter` and source History resume only restore saved page/scroll when the chapter status is `reading`; unread, unknown or finished chapters always start at page 1 with zero scroll.
- **Context-bound pending progress:** pending progress now stores `work_id`, `source_id`, `source_series_id`, `series_title`, `chapter_label`, `cover_url` and `media_kind`, and builds its request path/body from that captured context even if the user has already switched or closed the reader. Local chapter progress is only updated when the captured context matches the current reader.
- **Series-safe progress responses:** `ChapterProgressWire` decodes `source_id`/`series_id`; `on_reader_progress` updates `source_chapters` only when the response matches the currently selected source and series.
- **Stale response guards:** source chapter-list responses check response `source_id`/`remote_id` against the active selection (and retry the newly selected series if needed); source page responses check `source_id` and the expected remote chapter id (mapping library chapter ids to their plugin source chapter ids) before loading or appending pages.
- **Regression coverage:** new client model test simulates reading page 3 of series A while an earlier progress PUT is in flight, switching to unread series B reusing chapter id `chap-1`, and verifies B starts at page 0, pending save stays on series A with page 2, and the late series-A response does not touch B's chapter progress.

## Verification

- `blood check`: OK; `blood lint`: exit 0; `python3 scripts/check_architecture.py`: OK.
- Client model tests: **183/183** (new cross-series regression test); server **100/100**.
- Full offline + Android gate: **PASS=26 FAIL=0** in **109 s**.
- Artifacts: `surface.wasm` **4,968,500 bytes**, APK **0.2.238 / versionCode 1238** SHA-256 `a1950c660b4a62415f6677aaad221649f700d0f13ffdd02f8e3e2d2a20ebbc23`.
