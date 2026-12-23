# M19 — Sync compaction/archive and cursor expiry

**Date:** 2026-12-23  
**Scope:** durable personal sync log compaction into materialized snapshot state + archive, cursor expiry (410), archive inspection API, Web Devices sync panel, Android retention indicator, and server/sync-store/live/Web tests.  
**Status:** verified offline: sync-store tests **11/11**, server tests **20/20**, Web VM tests **38/38**, live sync **84/84**, real-browser smoke OK, offline gate **PASS=19 FAIL=0**; full gate **PASS=22/22** (adds public metadata/TLS and Android tests + APK build; Android core **30/30**; base Android emulator runtime re-verified **57/57**).

## Commands and results

```sh
BLOOD_NO_VERDICT_CACHE=1 blood test packages/sync-store
# ok listed=0 picked=11 executed=11 passed=11 failed=0 skipped=0 refused=0
BLOOD_NO_VERDICT_CACHE=1 blood test packages/server
# ok listed=0 picked=20 executed=20 passed=20 failed=0 skipped=0 refused=0
cd packages/web && BLOOD_NO_VERDICT_CACHE=1 blood test src/model_tests.blood --engine vm
# ok listed=0 picked=38 executed=38 passed=38 failed=0 skipped=0 refused=0
cd packages/android && ./run-tests.sh
# ok listed=0 picked=30 executed=30 passed=30 failed=0 skipped=0 refused=0
python3 packages/server/live_sync_test.py --binary <server> --port 18083
# SUMMARY: 84 passed, 0 failed
REDSPINE_SERVER_BIN=<server> REDSPINE_SKIP_PUBLIC=1 python3 packages/web/scripts/web_real_smoke.py
# WEB REAL SMOKE OK
REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 REDSPINE_SKIP_ANDROID=1 bash scripts/verify-m2.sh
# M2_CHECKS PASS=19 FAIL=0
bash scripts/verify-m2.sh
# M2_CHECKS PASS=22 FAIL=0
```

## Verified behavior

- **Migration 13 (`sync_archive`):** per-user archived personal ops keep seq/op_id/type/asset/collection/annotation/session/hlc/base_seq/payload/server_received_at/archived_at with `PRIMARY KEY(user_id, seq)` and a user+seq index. Existing `sync_op` remains the active log; migration assertions in server API tests updated to **13**.
- **Compaction routine (`redspine_sync_store.compact_archive`):** in one write transaction copies active `sync_op` rows with `seq <= through_seq` into `sync_archive`, deletes them from `sync_op`, and upserts `sync_snapshot` with `snapshot_seq=through_seq`, current `catalog_seq`, `min_retained_seq=through_seq+1`, materialized `state_json`, preserved `log_epoch`, and `created_at=now`. Bounds are validated (cannot exceed current seq or precede snapshot_seq). `sync_snapshot.daily_stats_json` stays `{}`; replay uses the op log.
- **Materialized state + replay:** `replay_state_json_through` replays archived + active ops through a sequence into the exact personal-state JSON (same encoder as snapshots). `load_server_catalog` replays archived ops into `Server.archive_ops` and active ops into `Server.live_ops`, records processed-op dedupe for both, computes `base_state` up to `base_seq`, and preserves full state/ETag/dedupe/conflict-copy behavior after compaction. `current_seq` includes max seq from active rows, archived rows and the counter.
- **HTTP API:**
  - `POST /api/v1/sync/compact` (write auth: device Bearer or Web session + CSRF; body optional `{}` or `{"through_seq": N}`) compacts through `N` (default current `personal_seq`) and returns `{status:"ok", snapshot_seq, min_retained_seq, personal_seq, catalog_seq, archived_this_run, active_ops, archived_ops, archived_bytes, state_json_bytes, log_epoch}`. Missing auth 401, missing CSRF 403, malformed JSON 400 `malformed_json`, out-of-range/before-snapshot `through_seq` 422 `validation_failed`.
  - `GET /api/v1/sync/archive?after=&limit=` (Web or device auth) returns archive stats (`personal_seq`, `snapshot_seq`, `min_retained_seq`, `catalog_seq`, `log_epoch`, `active_ops`, `archived_ops`, `archived_bytes`, `archived_min_seq`, `archived_max_seq`, `state_json_bytes`) plus a paged `items` list (`seq`, `op_id`, `type`, `hlc`, `base_seq`, `payload_json`, ISO `server_received_at`/`archived_at`), `has_more` and `next_cursor` (limit default 100, max 200).
  - `GET /api/v1/sync/status` adds `snapshot_seq`, `active_ops` and `archived_ops` alongside existing fields; `min_retained_seq` drives cursor expiry. `GET /api/v1/sync/ops` returns 410 `cursor_expired` with `snapshot_seq`/`min_retained_seq`/`log_epoch` when `after < snapshot_seq` or `after > personal_seq`; a cursor at `snapshot_seq` returns the active suffix (or empty) with 200. `GET /api/v1/sync/snapshot` keeps the same state and ETag across compaction and reports updated snapshot metadata.
- **Web admin Devices panel:** `Model.refresh_sync_archive` / `compact_sync` + `Await.SyncArchive`/`SyncCompact`, parsers for archive/compact responses, loading/error/notice/reset handling, and automatic archive refresh after compaction. The Devices screen shows a **Reading sync log** panel with personal/snapshot/retained sequence, active/archived counts, byte sizes, archived range, and a **Compact sync log** button; success shows `Sync log compacted through seq N — M ops archived`.
- **Android reader:** `AppState.min_retained_seq` captures `SyncStatus.min_retained_seq` (default 1, reset on forget); `sync_line` appends `· log compacted through N` when retention has advanced, and `status_summary` emits `min_retained_seq=N`. Server status extra fields are ignored by the existing JSON decoder; the outbox push path is unaffected.
- **Tests:**
  - Sync-store **11/11**: new compaction test covers partial then full compaction, archive rows/range/stats/timestamps, state JSON materialization, replay state hash equality with the live server, base/live op split, 410 cursor vs allowed suffix pull, duplicate dedupe after compaction, invalid bounds, archived op paging and conflict-copy retention.
  - Live sync **84/84**: 21 new checks covering archive stats before compaction, auth/CSRF failures, Web compaction, status fields, 410 old cursor, allowed cursor, archive paging, unchanged snapshot state/ETag, dedupe of archived ops, 422 bounds, malformed JSON, post-compaction pushes, partial compaction via device Bearer, suffix pull, status after partial compaction, and archive metadata survival across process restart.
  - Web VM **38/38**: existing devices test updated for the archive refresh; new test covers archive parsing/state, compact POST/CSRF/body, notice + automatic refresh, 422 error, malformed response and 401 cleanup.
  - Android core **30/30**: new test covers compacted retention status line/summary and reset on forget. Base emulator runtime suite (`python3 packages/android/scripts/runtime_test.py`) re-verified **57/57** on the M19 APK (pairing/catalog/status/relaunch/forget/recovery; EPUB/PDF/TLS suites were not rerun for this status-only change).
  - Real-browser smoke drives the Devices sync panel: waits for `Reading sync log` + `Personal seq`, clicks **Compact sync log**, waits for the compaction notice and refreshed `Active 0` panel, checks SQLite `sync_archive`/`sync_op`/`sync_snapshot` (snapshot_seq, min_retained_seq, state_json bytes), and saves `evidence/real-sync-compacted.png`.

## Evidence

- Sync-store: `packages/sync-store/src/persist.blood`, `src/persist_tests.blood`; server: `src/db.blood`, `src/sync_api.blood`, `src/api.blood`, `src/api_tests.blood`, `live_sync_test.py`, `evidence/sync-live.log`.
- Web: `packages/web/src/model.blood`, `src/model_tests.blood`, `src/web.blood`, `scripts/web_real_smoke.py`, `evidence/real-devices.png`, `evidence/real-sync-compacted.png`, `evidence/web-real-smoke.txt`; wasm **1,481,224 B** SHA-256 `e5a94fc0884b3c55578ae3a988b65f2b0f327ea0eaa17e074628afc57c4d265d`.
- Android: `packages/android/core/app.blood`, `core/app_tests.blood`, `evidence/runtime-test.txt`; APK **5,595,636 B** SHA-256 `2a12ae7518b0467b95406a20a9ed1b3f984b6592b0be21da6598142c37a4de1b`.
- Docs: `README.md`, `docs/DEVELOPMENT.md`, `docs/gap-register.md`, `docs/measurements/README.md`, `packages/server/RESULTS.md`, `packages/sync-store/RESULTS.md`, `packages/web/RESULTS.md`, `packages/android/RESULTS.md`.

## Limits

- Archived payloads are retained for audit/backups; there is no TTL, pruning, payload redaction or deletion endpoint yet.
- `load_server_catalog` still replays archived + active ops (O(N)) rather than decoding `state_json` as the replay base; state JSON is materialized and stored but not yet used to skip archived replay.
- Compaction is manual (Web button or API call); no scheduled/automatic compaction threshold, no background job, and `catalog_seq` is recorded in snapshot metadata without archiving `catalog_log`.
- Archived payload list returns full `payload_json`; no per-op detail endpoint, filtering by type, or archive export format.