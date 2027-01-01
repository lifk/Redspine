# M74 — Auto mark-read at chapter end and page progress resume

**Date:** 2027-01-01  
**Scope:** Mihon-style chapter completion and page-progress tracking for the shared manga/webtoon reader and Work Detail chapter list.

## Changes

- **Shared model (`model_reader.blood`):**
  - Local chapter progress now updates immediately when the active page/status changes (no waiting for the progress response), and reaching the last page marks the chapter `finished` locally right away, updates `work_next_chapter_id`, and triggers tracker auto-sync.
  - Auto-finish covers the final page, the final two-page spread, vertical-scroll bottom, and crossing forward into an appended next chapter (the previous chapter is flushed as finished at its last page).
  - Finished chapters keep their read status while re-reading and reopen from the first page; unfinished reading chapters resume the saved `page_index` and scroll position.
  - Added `chapter_reading_page` / `chapter_page_label` helpers for the 1-based `Page: N` label.
- **Server (`chapters_api.blood`):** progress PUTs that report `reading` at the last page (`page_index >= page_total - 1`) are normalized to `finished` and run tracker auto-progress, so older clients and direct API calls cannot leave a last-page chapter stuck reading.
- **Android host (`abi_reader.blood`):** vertical scroll tracking treats reaching the bottom of the loaded reader content as the final page so short last pages cannot skip the completion state.
- **Chapter rows (`ui_work_catalog.blood` / `ui_reader.blood`):** unread/reading chapters show an accent dot, read rows dim, reading rows display `Page: N` (e.g. `Page: 2`) in the metadata line, and the reader chapter sheet also shows the active page. Reader end buttons now read "Next chapter"/"Back to book" since completion is automatic.
- **Web host (`web.blood`):** dirty reader progress (including paged navigation) flushes after each host step so page/read state persists without waiting for reader close.
- **Tests:** client model **179/179** (new auto-finish/page-label/resume/spread/forward-span coverage), server **100/100** (new last-page `reading` → `finished` coercion check).

## Verification

- `blood check --all-errors`: OK.
- `python3 scripts/check_architecture.py`: OK (pure=5 batches=9 size_budget=4000).
- `blood lint --format=compact`: exit 0 (existing baseline advice only).
- Visual seeded-server check: Work Detail chapter list shows red unread/reading dots, dimmed read rows, reading row subline `Page: 2`.
- Full offline + Android gate: **PASS=26 FAIL=0** in **102 s** (server **100/100**, client **179/179**, live contract **78**, sync **86**, ingest **120**, acquire **33**, TLS **21**, backup **33**, Calibre **3**, Web real smoke OK, Android build OK, agent docs OK).
- Artifacts: web `surface.wasm` rebuilt (**4,868,257 bytes**), Android APK rebuilt **0.2.231 / versionCode 1231** SHA-256 `d9ba8f511a1616971ea96f3ec7bf4f15b890f59594dbe6c477c0279924bd4dac`.
