# M52 — P2.1 background offline page transfer while the app process is killed

**Date:** 2026-12-30  
**Scope:** close the P2.1 true background page transfer gap and source-chapter proxy path.

## Changes

- **Android offline JobScheduler service:** added `RedspineActivity.OfflineDownloadJobService` (persisted one-off JobScheduler job id 4206, network constraint, backoff) scheduled from `onPause` when `offline_downloads.json` contains queued/downloading entries. While the app process is dead it loads the manifest with `org.json`, decrypts the Keystore device token, fetches the CBZ asset manifest + page bytes or source page list + proxied images, writes app-private `downloads/<chapter-slug>/page_<n>.img` atomically, updates `local_dir`/`done`/`bytes`/page `file://` URLs/state after each page, and leaves the manifest ready for relaunch. It respects `notify_downloads`/quiet hours for a completion notification, skips work while the activity is foreground, and reschedules if pages remain.
- **Source offline downloads:** added persisted `remote_series_id` to `OfflineDownload` (manifest JSON + parse) captured from Work Detail when queueing source chapters; foreground `offline_pump` now routes remote source page URLs through `/api/v1/sources/{id}/image?url=...` (with crop params) instead of passing absolute URLs to the server host; background service does the same proxy encoding and tall-strip slicing.
- **QA/evidence:** Phase 4 emulator QA seeds a real uploaded CBZ chapter, writes a queued offline manifest, backgrounds the app, kills the app process with `kill -9` (pid verified empty), runs JobScheduler job 4206, verifies both downloaded page files match the server PNG byte sizes, manifest state `complete`/`done=2`/bytes/local `file://` URLs, and relaunch status loads `shared_offline_count=1`/`shared_offline_complete=1`. Emulator QA **67/67**; client model **145/145**; server **72/72**; Android core **56/56**; offline gate **PASS=20 FAIL=0**.
- **Known optional follow-ups:** auto-download-ahead numeric preference and user-facing remove-after-read toggle remain optional follow-ups; live source-chapter background transfer shares the implemented code path but was only model-tested for proxy URL construction and CBZ asset transfer was verified end-to-end on emulator.

## Remaining

- P1.8/P4.6 manual accessibility/hardware sign-offs, P4.3 live AniList credentials, P4.5 external DocumentsProvider/share grants and device-credential fallback QA, and remaining secondary-copy translation stay tracked in design 17.
