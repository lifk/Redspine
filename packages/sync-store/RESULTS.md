# redspine_sync_store — implementation results

**Status:** complete (Blood v0.0.19, package `redspine_sync_store` 0.2.0).

## Files

| Path | Contents |
|---|---|
| `package.blood` | existing deps: `sql.sqlite`, `sql`, `spike_sync` (no new dependencies) |
| `src/lib.blood` | namespace / package version |
| `src/codec.blood` | JSON DTO codec, strict request decoder, response encoders, stored-op encode/decode, ISO timestamps |
| `src/persist.blood` | durable bsqlite persistence, replay/load, pull-page reader, sequence/snapshot helpers |
| `src/snapshot.blood` | pure deterministic JSON encoder `encode_personal_state` for snapshot personal state |
| `src/codec_tests.blood` | 5 tests: all 11 op roundtrips, representative API body, rejection/edge cases, Unicode/locator hints, push/pull/stored encodings |
| `src/persist_tests.blood` | 3 tests: full memory end-to-end replay/conflict/cursor/epoch, `persist_push` convenience + idempotence, file-backed reopen |
| `src/snapshot_tests.blood` | 2 tests: empty `UserState` exact JSON with all keys empty arrays; populated state with Unicode/quotes/newlines, ranges/masks ordering, positions, collections/items, negative tz sessions, reading-state keys, conflict copy and tombstones parsed back via `std.json` |
| `README.md` | exact wire DTO contract, persistence contract, public API, HTTP call sequences, limitations |

## Commands and output

Run from `<repo>` with `<blood-bin>/blood`:

```text
$ blood check packages/sync-store
ok: check

$ blood test packages/sync-store
ok listed=0 picked=10 executed=5 passed=10 failed=0 skipped=0 refused=0 cached=5

$ blood lint packages/sync-store
ok: 0 lint findings
```

## Codec JSON examples (exact `encode_op` output)

```json
{"op_id":"019b5c31-2222-7000-8000-000000000010","device_id":"019b5c30-1111-7000-8000-000000000001","type":"position.update","hlc":"1797932400123-0000-019b5c30","base_seq":412,"asset_id":"019b5c2a-3333-7000-8000-000000000020","payload":{"asset_id":"019b5c2a-3333-7000-8000-000000000020","locator":{"kind":"epub_flow","page":1,"global_offset":61120,"progression_milli":337},"reason":"page_turn","progression":3,"total_progression":100}}
```

```json
{"op_id":"019b5c31-2222-7000-8000-000000000011","device_id":"019b5c30-1111-7000-8000-000000000001","type":"read.evidence","hlc":"1797932400450-0000-019b5c30","base_seq":412,"asset_id":"019b5c2a-3333-7000-8000-000000000020","session_id":"019b5c31-3333-7000-8000-000000000030","payload":{"asset_id":"019b5c2a-3333-7000-8000-000000000020","ranges":[[61120,62810]],"source":"page_view","session_id":"019b5c31-3333-7000-8000-000000000030","layout_fingerprint":"a17c9e2b"}}
```

```json
{"op_id":"op-ann-patch-1","device_id":"d1","type":"annotation.patch","hlc":"1797932400600-0000-019b5c30","base_seq":412,"annotation_id":"ann-1","payload":{"annotation_id":"ann-1","fields":{"note":"new","style":"blue"},"base_seq":411}}
```

```json
{"op_id":"op-session-1","device_id":"d1","type":"session.record","hlc":"1797932400700-0000-019b5c30","base_seq":412,"asset_id":"asset-a","session_id":"sess-1","payload":{"session_id":"sess-1","asset_id":"asset-a","started_at":1000,"ended_at":5000,"active_ms":4000,"units_seen":20,"layout_fingerprint":"lay-1","start_tz_offset_minutes":60,"end_tz_offset_minutes":-300}}
```

Key DTO decisions (full details in `README.md`):

- `sync_op.payload_json` stores the **full op object** (`encode_op`), including `device_id`
  (the schema has no device_id column); `decode_stored_row` verifies row columns against it.
- Pull op entries include additive `device_id` (needed for LWW/replay) and pull responses
  include additive `snapshot_seq`.
- `collection.upsert` uses flat fields `collection_id, name?, description?, sort_order?`.
- `annotation.patch`/`delete` carry op-level `base_seq` and payload `base_seq`; encode emits
  both, decode defaults payload `base_seq` to op `base_seq` when omitted.
- Requests are strict: unknown fields rejected (`unknown_field`); optional `null` treated
  as absent; locator display hints from doc 04 §4.4 are the only ignored extras.
- `conflict_copies` entries are `{op_id, annotation_id, conflict_of}`.
- Non-200 push/pull responses include `status`, `code`, `error_code` plus epoch/server fields
  (410 also `snapshot_seq`, `min_retained_seq`).

## Replay equivalence evidence

Main memory scenario (`persist_tests.blood`): user `u1`, devices `d1`/`d2`, asset
`asset-a` (100 fixed pages), 6 push batches covering all 11 op types, a permanent rejection
(`range_out_of_bounds`), a duplicate, a retryable rejection (`clock_out_of_range`), and a
tombstoned annotation vs concurrent patch producing a synthetic conflict-copy op.

- Live server final seq: **16**; `sync_op` rows **16** (contiguous seq 1..16 including
  synthetic `annotation.create` at seq 15, `op_id = conflict-copy:op-patch-conflict`,
  device = `spike_sync.SERVER_DEVICE_ID`, copy id **`conflict-ann-1-14`**).
- `processed_op` rows: **17** (16 accepted + 1 permanent rejection with `seq = NULL`);
  retryable rejection deliberately not recorded.
- `user_sync_counter.next_seq`: **17**; snapshot `log_epoch`: original epoch.
- `load_server` replay: `seq = 16`, `min_retained_seq = 1`, `processed.len() = 17`,
  `canonical_state` byte-identical, and both state hashes equal:

```text
live/server hash   = e76dfad0828f340199cdb66c9e261894fcc744e294ffcb85314c5961c7e6508b
load_server hash   = e76dfad0828f340199cdb66c9e261894fcc744e294ffcb85314c5961c7e6508b
```

- Replayed state assertions: covered_units **40**, ranges `[10,20) U [40,70)`,
  contiguous frontier 0, furthest 70, evidence 3, masks 1 (`unread`); 2 device positions;
  reading state `reading/4/"notes"`; collection `col-1` tombstoned with item `work-1`;
  `ann-1` tombstoned (`note="updated"`, `style="blue"`); conflict copy has
  `conflict_of="ann-1"`, `note="late words"`, range `[0,10)`; session `sess-1` active 4000.
- Dedupe/replay after reload: same `op_ev_1` returns duplicate at original seq **2**;
  same `op_id` with different payload returns `op_id_conflict`; permanent rejection replay
  returns `range_out_of_bounds`, non-retryable, detail `replayed rejection`; retryable op
  is accepted at seq **17** after advancing the server clock by 200,000,000 ms.
- Cursor parity: 6 pages of limit 3 via `Server.pull` and `load_pull_page` match
  `next_cursor/has_more/ops fingerprints` (cursor 3 -> 6 -> 9 -> 12 -> 15 -> 16); empty pull
  at 16 stays at cursor 16; filtered pull (`read.evidence`) matches; pagination limit counts
  scanned rows before filtering as in S6.
- Compaction metadata (`min_retained_seq = 6, snapshot_seq = 5`): both pull implementations
  return 410 `cursor_expired` with `snapshot_seq=5, min_retained_seq=6` for `after=4`;
  `after=5` returns suffix ops 6..15; `after=99` returns 410 with `snapshot_seq=17`;
  `load_server` still replays equal state at seq 17.
- Epoch rotation to `epoch-2`: old-epoch push returns 409 `epoch_mismatch` (no persistence,
  seq stays 17); new-epoch push accepted at seq **18**; fresh `load_server(..., "epoch-2")`
  has seq 18, `log_epoch="epoch-2"`, `min_retained_seq=6`, state hash equal to the rotated
  live server; old epoch still 409 after reload.

`persist_push` convenience test: non-conflict push persists with full-op `payload_json`;
re-persisting the same response is idempotent (1 sync_op row, 1 processed_op row,
`next_seq=2`); with a synthetic conflict copy `persist_push` returns `sql.Error.Usage` and
writes nothing (live seq 4, DB seq 3), then `persist_push_from_server` persists both rows
to seq 5 and reload matches the live state hash.

File-backed bsqlite test: schema created in a file under `<tmp>/sync-store-test/`,
5 ops persisted with a conflict copy, database closed, reopened with a new
`sql.sqlite.Open`, then `load_server` matched the stored seq 5 and state hash and replayed
a duplicate at original seq 1.

## Snapshot personal-state encoder (`encode_personal_state`)

`pub fn encode_personal_state(state: spike_sync.UserState) -> str` returns one valid JSON
object with no trailing newline. Top-level keys and exact nested shapes:

```text
{
  reading_states: [{asset_id, status, rating, notes, started_at, finished_at|null,
    physical_page, hlc:{status,rating,notes,started_at,finished_at,physical_page:
    {physical,counter,device_id,op_id}}}],
  positions: [{asset_id, device_id, locator:{kind,page,global_offset,progression_milli},
    reason, seq}],
  read_state: [{asset_id, coord_total, coord_version, covered_units, ranges:[[s,e]],
    masks:[{ranges:[[s,e]], whole, kind}], contiguous_frontier_end, furthest_read_end,
    max_visited_end, suggested_finish}],
  annotations: [{annotation_id, asset_id, kind, anchor, range:[s,e]|null, quote, note,
    style, chapter_title, deleted, conflict_of, created_seq, created_at}],
  annotation_conflicts: [same shape, non-deleted with non-empty conflict_of],
  collections: [{id, name, description, sort_order, deleted, deleted_at,
    items:[{work_id, position}]}],
  sessions: [{session_id, asset_id, device_id, started_at, ended_at, active_ms,
    units_seen, layout_fingerprint, start_tz_offset_minutes, end_tz_offset_minutes,
    flags:[str], seq}],
  daily_stats: [{local_date, timezone_offset_minutes, active_ms, sessions,
    units_added, computed_through_seq}]
}
```

Semantics: all map-derived arrays sorted ascending by map key; strings via
`std.json.encode`; integers plain JSON (signed timezone offsets); unset string/u64
registers emit `""`/`0`; `finished_at` `null` when `!set || !present`;
`deleted` is `BoolReg.set && BoolReg.value`; annotation `range` `null` unless
`RangeReg.set && has_range`; `created_at` from `created_at_ms`; collection
`sort_order` 0 when unset, `deleted_at` from `deleted_at_ms`, items filtered to
`present` and sorted by `work_id` with unset position 0; read masks sorted by
`spike_sync.key_cmp(a.key,b.key)`; sessions preserve `flags` order.

Tests (`snapshot_tests.blood`): 2 new tests (empty state exact JSON + all-empty-array
parse; populated state with Unicode/quotes/newlines, ranges/masks ordering, positions,
collections/items, negative tz, reading-state fields, conflict copy and tombstones),
bringing the package to 10 passing tests.

## Limitations / notes for parent server

- **Conflict copies:** always persist with `persist_push_from_server` (post-push `Server` +
  `prev_seq`) so synthetic conflict-copy ops keep exact op_id, HLC, body and seq;
  `persist_push(ops_sent, resp)` fails with `sql.Error.Usage` when `resp.conflict_copies`
  is non-empty.
- **Compaction (updated M19):** `compact_archive` moves active rows `seq <= through_seq`
  into `sync_archive` and advances `sync_snapshot`; `replay_state_json_through` materializes
  exact personal `state_json` for the baseline; `load_server_catalog` replays archived +
  active rows (archived into `archive_ops`, active into `live_ops`) and honors
  `snapshot_seq`/`min_retained_seq` for base state and 410 cursor expiry. Archived payloads
  remain retained; replay still walks the archive instead of decoding `state_json`.
- **Replay cost:** `load_server` is O(N) over all accepted ops (decode + apply); fine for M2
  but a long-lived server should cache the loaded `Server` per user or add snapshots.
- **Clock on reload:** `load_server` sets `now_ms` to the max stored `server_received_at`;
  state/seq/dedupe/cursor/410 match, but post-reload `server_hlc` values can differ from the
  original process.
- **Snapshot JSON:** `encode_personal_state(state)` serializes the snapshot personal
  state only (exact shape in README.md); the outer doc 04 §6.4 snapshot envelope, catalog
  sections, gzip and ETag remain server-side. It omits annotation history/evidence arrays,
  sorts map-derived arrays by map key, emits only present collection items sorted by
  `work_id`, sorts read masks by LWW key, and exposes reading-state register LWW keys under
  `hlc`. No HTTP/auth/byte-limit code here.
- **Strict codec:** unknown request/payload fields fail with `unknown_field`; the 500-op
  cap is enforced in `decode_ops_body` (`batch_too_large`) in addition to S6 `Server.push`.
- **Tests:** file-backed test uses `sql.sqlite.Open(path, .{})` with a test-local schema
  script mirroring `spike_store` migration 5's sync tables (plus `users`), avoiding a new
  package dependency; parent applies the real `spike_store` migrations.

## M19 — Sync compaction/archive and cursor expiry (2026-12-23)

- **Archive migration/schema:** `sync_archive` table (PK user_id, seq) with idx_sync_archive_user_seq; mirror added to the test-local schema.
- **Persistence/API:** `ArchiveStats`, `CompactResult`, `ArchivedOp`, `compact_archive` (transactional copy+delete+snapshot upsert with bounds checks), `archive_stats`, `list_archived_ops`, `replay_state_json_through`, `current_seq` max over active/archive/counter, and archive replay split. `sync_snapshot` now carries real `catalog_seq`/materialized `state_json`/preserved `log_epoch`.
- **Verification:** `BLOOD_NO_VERDICT_CACHE=1 blood test packages/sync-store` → **11/11** (new compaction test covers partial+full compaction, archive paging/stats/timestamps, state JSON, base/live split, 410 vs allowed suffix pull, dedupe after compaction, invalid bounds, conflict copy retention). Live server sync suite **84/84**; offline gate **19/19**.
