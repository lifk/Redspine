# redspine_sync_store

Durable sync persistence and JSON wire codec for Redspine M2, built on the S6 sync engine
(`spike_sync`) and the `spike_store` SQLite schema (`sync_op`, `processed_op`,
`user_sync_counter`, `sync_snapshot`). Units are milliseconds since the Unix epoch.

Modules:

- `src/codec.blood` — wire DTO shapes, strict push-request decoder, response encoders,
  stored-op encode/decode helpers, ISO-8601 millisecond timestamps.
- `src/persist.blood` — transactional persistence, live-server replay (`load_server`),
  pull-page reader, snapshot metadata / sequence helpers.
- `src/snapshot.blood` — pure `encode_personal_state` JSON serializer for snapshot
  personal state.
- `src/codec_tests.blood`, `src/persist_tests.blood`, `src/snapshot_tests.blood` — 10
  tests (all 11 op types, edge cases, in-memory and file-backed reuse, conflict copies,
  rejections, epoch rotation, empty/populated snapshot state with escaping/ordering).

## Exact JSON DTO shapes

Strings are UTF-8 JSON strings; `u64` is a non-negative JSON integer; `?` marks optional
members (`null` is treated as absent on decode; optional members are omitted on encode where
noted below). Unknown fields are **rejected** (`unknown_field`) at the request top level, op
level, payload level, and nested `fields` objects. The one exception is a locator object,
which tolerates and ignores the doc 04 §4.4 display hints `v`, `href`, `spine_index`,
`local_offset`, `progression`, `excerpt`, `zoom`, `scroll` (the spike locator models only
`kind,page,global_offset,progression_milli`; hints are not round-tripped).

### Op object (stored in `sync_op.payload_json`, emitted by `encode_op` and pull entries)

```json
{
  "op_id": "string",
  "device_id": "string",
  "type": "one of the 11 types below",
  "hlc": "string",
  "base_seq": 0,
  "asset_id": "string (present when relevant)",
  "collection_id": "string (present when relevant)",
  "annotation_id": "string (present when relevant)",
  "session_id": "string (present when relevant)",
  "payload": { }
}
```

`asset_id` / `collection_id` / `annotation_id` / `session_id` at op top level are
convenience/denormalized copies. On decode, identifiers are read from `payload` first and
fall back to the top-level op field. On encode they are written in both places (except
`work_id`, which only lives inside `collection.item.set.payload`).

### Request body: `POST /api/v1/sync/ops` (`decode_ops_body`)

```json
{
  "device_id": "required non-empty string",
  "log_epoch": "required string (opaque)",
  "ops": [
    {
      "op_id": "required string",
      "device_id": "optional string; defaults to request device_id",
      "type": "required string",
      "hlc": "required string",
      "base_seq": 0,
      "asset_id": "optional; fallback for payload.asset_id",
      "collection_id": "optional; fallback for payload.collection_id",
      "annotation_id": "optional; fallback for payload.annotation_id",
      "session_id": "optional; fallback for payload.session_id",
      "payload": { }
    }
  ]
}
```

`base_seq` defaults to 0. If a per-op `device_id` is present it is kept as given (S6
`Server.push` then rejects it per-op as `device_mismatch` when it differs from the batch
device). `ops` must contain at most 500 entries; more returns codec error
`batch_too_large` (map to HTTP 413 in the route layer).

### Payloads (`payload` object, all 11 types)

| type | payload shape |
|---|---|
| `position.update` | `{asset_id, locator:{kind, page, global_offset, progression_milli}, reason, progression, total_progression}` |
| `read.evidence` | `{asset_id, ranges:[[s,e],...], source, session_id?, layout_fingerprint?}` |
| `read.mask` | `{asset_id, ranges?:[[s,e],...], whole?:bool, kind}` (non-whole requires non-empty ranges; whole true may omit ranges) |
| `annotation.create` | `{annotation_id, asset_id, kind, anchor, range?:[s,e], quote, note, style, chapter_title, conflict_of}` |
| `annotation.patch` | `{annotation_id, fields:{note?, style?, anchor?, quote?, range?, chapter_title?}, base_seq}` |
| `annotation.delete` | `{annotation_id, base_seq}` |
| `reading_state.patch` | `{asset_id, fields:{status?, rating?, notes?, started_at?, finished_at?, physical_page?}}` |
| `collection.upsert` | `{collection_id, name?, description?, sort_order?}` |
| `collection.delete` | `{collection_id}` |
| `collection.item.set` | `{collection_id, work_id, present:bool, position?}` |
| `session.record` | `{session_id, asset_id, started_at, ended_at, active_ms, units_seen, layout_fingerprint, start_tz_offset_minutes, end_tz_offset_minutes}` |

Encoding notes:

- `position.update`: `progression` and `total_progression` are always emitted as integers
  (0 when unset). `locator` emits only `kind,page,global_offset,progression_milli`; all four
  are required on encode, while decode defaults `page=1`, `global_offset=0`,
  `progression_milli=0` and derives `progression_milli = round(progression*1000)` when only
  `progression` is supplied (0..1 clamped check).
- `read.evidence`: `session_id` and `layout_fingerprint` are omitted when empty; ranges must
  be non-empty and each `start < end`. Encode emits both arrays as `[[start,end],...]`.
- `read.mask`: non-whole emits `ranges` + `whole:false`; whole emits `whole:true` and
  `ranges` only if non-empty.
- `annotation.create`: `quote/note/style/chapter_title/conflict_of` are always emitted
  (empty strings when unset); `range` is omitted when `None`.
- `annotation.patch`: `fields` is required on decode and may be empty; only present
  (`Some`) fields are emitted. `payload.base_seq` is the body base_seq; if omitted on
  decode it defaults to the op-level `base_seq`. Both are preserved when they differ.
- `annotation.delete`: same dual `base_seq` rule as patch.
- `reading_state.patch`: empty `fields:{}` is valid; only `Some` fields emitted.
- `collection.upsert`: flat fields (no nested `fields` object); `None` fields omitted.
- `collection.item.set`: `present` is required; `position` omitted when `None`.
- `session.record`: all fields emitted, including `units_seen` and both signed timezone
  offsets (negative values allowed). On decode `units_seen` defaults to 0, layout to `""`,
  offsets to 0. `ended_at < started_at` is allowed structurally (S6 flags the session; it is
  not a wire-shape error).

Range validation happens in the codec: every range must be a 2-element array of unsigned
integers with `start < end`; reversed/zero/empty ranges yield `invalid_range`, negative/fractional
bounds yield `invalid_number`. Unknown enum strings (e.g. `source`, `reason`, `status`,
`kind`) are structurally strings and are left to S6 `Server` validation (`invalid_payload`).

### CodecError (stable `code` strings)

`malformed_json`, `invalid_type`, `missing_field`, `unknown_field`, `unknown_op_type`,
`invalid_value`, `invalid_number`, `invalid_range`, `invalid_shape`, `batch_too_large`,
`row_mismatch`. `path` is a JSONPath-like location (e.g. `$.ops[2].payload.ranges`).

### Response shapes

`encode_push_response(PushResponse)`:

- `status == 200`:
```json
{
  "accepted": [{"op_id": "string", "seq": 1}],
  "duplicates": [{"op_id": "string", "seq": 1}],
  "rejected": [{"op_id": "string", "code": "string", "retryable": false, "detail": "optional if non-empty"}],
  "conflict_copies": [{"op_id": "source op id", "annotation_id": "conflict copy id", "conflict_of": "original id"}],
  "server_seq": 1,
  "server_hlc": "string",
  "server_time": "2026-12-22T10:20:00.500Z",
  "log_epoch": "string"
}
```
- `status != 200` (e.g. 409 `epoch_mismatch`, 413 `batch_too_large`, 403 device):
  `{"status":409,"code":"epoch_mismatch","error_code":"epoch_mismatch","server_seq":...,"server_hlc":"...","server_time":"ISO-8601-ms","log_epoch":"...","max_ops":500}`.

`encode_pull_response(PullResponse)`:

- `status == 200`:
```json
{
  "ops": [{
    "seq": 1, "op_id": "string", "device_id": "string", "type": "string",
    "asset_id": "optional", "collection_id": "optional", "annotation_id": "optional", "session_id": "optional",
    "hlc": "string", "base_seq": 0, "payload": { }, "server_received_at": "ISO-8601-ms"
  }],
  "next_cursor": 1, "has_more": false, "min_retained_seq": 1,
  "log_epoch": "string", "server_hlc": "string", "server_time": "ISO-8601-ms",
  "snapshot_seq": 0
}
```
`device_id` is an additive field needed by clients for LWW tie-breaking/replay (an op id
alone is not enough). `snapshot_seq` is additive on 200 pull responses.
- `status != 200` (410 `cursor_expired`): `{"status":410,"code":"cursor_expired","error_code":"cursor_expired","snapshot_seq":S,"min_retained_seq":S+1,"log_epoch":"...","server_hlc":"...","server_time":"ISO-8601-ms"}`.

`encode_stored_op(stored)` / `encode_op_record(stored)` emit the same object as an element
of pull `ops`. `decode_stored_row(SyncOpRow)` reconstructs `StoredOp` from
`payload_json` (full `encode_op` object, verified against row op_id/type/hlc; a legacy
payload-only object is accepted when `SyncOpRow.device_id` is supplied). `iso_time_ms`
formats fixed 3-digit millisecond UTC timestamps ending in `Z`.

## Snapshot personal-state JSON (`encode_personal_state`)

`pub fn encode_personal_state(state: spike_sync.UserState) -> str` is pure and returns one
valid JSON object string with no trailing newline. Map-derived arrays are sorted by map key
(ascending UTF-8 byte order via `str.sort`); every string is `std.json.encode`-escaped and
all numbers are plain JSON integers (signed for timezone offsets). Unset registers emit
empty string / `0` / `null` as specified below. Exact shape:

```json
{
  "reading_states": [{
    "asset_id": "string",
    "status": "string (empty when unset)",
    "rating": 0,
    "notes": "string (empty when unset)",
    "started_at": 0,
    "finished_at": 0,
    "physical_page": 0,
    "hlc": {
      "status": {"physical": 0, "counter": 0, "device_id": "", "op_id": ""},
      "rating": {"physical": 0, "counter": 0, "device_id": "", "op_id": ""},
      "notes": {"physical": 0, "counter": 0, "device_id": "", "op_id": ""},
      "started_at": {"physical": 0, "counter": 0, "device_id": "", "op_id": ""},
      "finished_at": {"physical": 0, "counter": 0, "device_id": "", "op_id": ""},
      "physical_page": {"physical": 0, "counter": 0, "device_id": "", "op_id": ""}
    }
  }],
  "positions": [{
    "asset_id": "string",
    "device_id": "string",
    "locator": {"kind": "string", "page": 0, "global_offset": 0, "progression_milli": 0},
    "reason": "string",
    "seq": 0
  }],
  "read_state": [{
    "asset_id": "string",
    "coord_total": 0,
    "coord_version": "string",
    "covered_units": 0,
    "ranges": [[0, 0]],
    "masks": [{"ranges": [[0, 0]], "whole": false, "kind": "string"}],
    "contiguous_frontier_end": 0,
    "furthest_read_end": 0,
    "max_visited_end": 0,
    "suggested_finish": false
  }],
  "annotations": [{
    "annotation_id": "string",
    "asset_id": "string",
    "kind": "string",
    "anchor": "string",
    "range": [0, 0],
    "quote": "string",
    "note": "string",
    "style": "string",
    "chapter_title": "string",
    "deleted": false,
    "conflict_of": "string",
    "created_seq": 0,
    "created_at": 0
  }],
  "annotation_conflicts": [/* same object shape as annotations */],
  "collections": [{
    "id": "string",
    "name": "string",
    "description": "string",
    "sort_order": 0,
    "deleted": false,
    "deleted_at": 0,
    "items": [{"work_id": "string", "position": 0}]
  }],
  "sessions": [{
    "session_id": "string",
    "asset_id": "string",
    "device_id": "string",
    "started_at": 0,
    "ended_at": 0,
    "active_ms": 0,
    "units_seen": 0,
    "layout_fingerprint": "string",
    "start_tz_offset_minutes": 0,
    "end_tz_offset_minutes": 0,
    "flags": ["string"],
    "seq": 0
  }],
  "daily_stats": [{
    "local_date": "string",
    "timezone_offset_minutes": 0,
    "active_ms": 0,
    "sessions": 0,
    "units_added": 0,
    "computed_through_seq": 0
  }]
}
```

Field semantics:

- `reading_states`: `finished_at` is `null` when the `OptU64Reg` is unset or cleared
  (`!set || !present`); otherwise its integer value. `hlc` holds the full LWW `Key`
  `{physical, counter, device_id, op_id}` for each of the six registers (zero key when
  unset); `seq` is not present on reading states.
- `positions`: keyed/map-sorted by position map key; `seq` is `PositionRecord.seq`.
- `read_state`: `ranges` preserves `ReadAssetState.ranges`; `masks` are sorted by
  `spike_sync.key_cmp` on the mask `Key` (`key_cmp(a.key, b.key)`) and omit mask keys;
  `evidence` is not serialized.
- `annotations`: all entries including tombstones and conflict copies; `deleted` is
  `BoolReg.set && BoolReg.value`; `range` is `[start,end]` when `RangeReg.set &&
  RangeReg.has_range`, else `null`; `created_at` is `created_at_ms`.
- `annotation_conflicts`: same entry shape, filtered to non-deleted annotations whose
  `conflict_of` is non-empty (kept in the same sorted order).
- `collections`: all entries including tombstones; `sort_order` is `0` when unset;
  `deleted_at` is `deleted_at_ms`; `items` contains only `ItemReg.present == true`
  entries, sorted by `work_id`, with `position` `0` when `has_position` is false.
- `sessions`: `flags` preserves the stored flag order.
- `daily_stats`: map-sorted by daily-stat map key; timezone offset and sessions fields are
  emitted as signed/unsigned integers respectively.

## Persistence contract

Tables are the `spike_store` migration-5 tables (parent applies migrations):

- `sync_op.payload_json` stores the **full op object** from `encode_op` (not only the inner
  payload) because the schema has no `device_id` column and replay needs it. Columns
  `type, asset_id, collection_id, annotation_id, session_id, hlc, base_seq` are denormalized
  copies; empty optional IDs are stored as SQL `NULL`.
- `processed_op.result_json` is `{"accepted":true|false,"code":"...","fingerprint":"..."}`.
  The fingerprint (`spike_sync.op_fingerprint`) is required to reproduce
  `op_id_conflict` vs `duplicate` decisions after reload. Rejected rows have `seq = NULL`.
  No row is written for retryable `clock_out_of_range` or for `op_id_conflict` (matching
  S6: they are not in `Server.processed`).
- `user_sync_counter.next_seq` is the monotonic next sequence (`max(seq)+1`).
- `sync_snapshot` is a metadata row: persist inserts it with `snapshot_seq=0`,
  `min_retained_seq=1`, placeholder `state_json='{}'` if absent and updates only
  `log_epoch`/`created_at` on later pushes. Compaction metadata (`snapshot_seq`,
  `min_retained_seq`) is preserved. `load_server` reads `min_retained_seq` and
  `snapshot_seq` from it.

`persist_push_from_server` takes the post-push `spike_sync.Server` and `prev_seq`
(the server's `seq` before the push) and reads all new `live_ops` with `seq > prev_seq`:
this includes both client-accepted ops and server-generated synthetic conflict-copy ops
(`annotation.create` with `op_id = "conflict-copy:<source op_id>"`, server device id and
server HLC), preserving exact sequences/HLCs/state. All writes happen in one
`sql.tx_write` transaction; duplicate persistence is a no-op via `INSERT OR IGNORE`.

`load_server` creates `Server.new(user_id, epoch)`, adds devices/assets, replays
`sync_op` ordered by `seq` by calling `UserState.apply` directly (so synthetic conflict
rows are applied as stored, never regenerated), restores `processed` from `processed_op`
(accepted fingerprints from decoded ops, rejections from `result_json`), sets
`min_retained_seq`/`base_seq` from `sync_snapshot`, and sets the server clock/time from
the latest stored `server_received_at`. `base_state` is replayed for `seq <= snapshot_seq`
when compaction metadata is present.

## Public API

Codec (`codec.blood`):

```text
pub struct CodecError { code, message, path }
pub struct SyncPushRequest { device_id, log_epoch, ops: Vec<spike_sync.Op> }
pub struct SyncOpRow { seq, op_id, op_type, device_id, hlc, base_seq, payload_json, server_received_at_ms }
pub fn encode_op(op: spike_sync.Op) -> str
pub fn encode_op_payload(op: spike_sync.Op) -> str
pub fn encode_stored_op(stored: spike_sync.StoredOp) -> str
pub fn encode_op_record(stored: spike_sync.StoredOp) -> str
pub fn decode_op(json: str) -> Result<spike_sync.Op, CodecError>
pub fn decode_op_object(v: std.json.Value) -> Result<spike_sync.Op, CodecError>
pub fn decode_ops_body(body_json: str) -> Result<SyncPushRequest, CodecError>
pub fn decode_stored_row(row: SyncOpRow) -> Result<spike_sync.StoredOp, CodecError>
pub fn encode_push_response(resp: spike_sync.PushResponse) -> str
pub fn encode_pull_response(resp: spike_sync.PullResponse) -> str
pub fn iso_time_ms(ms: u64) -> str
pub fn op_asset_id(op) / op_collection_id(op) / op_annotation_id(op) / op_session_id(op) -> str
```

Persistence (`persist.blood`):

```text
pub fn persist_push_from_server(user_id: str, srv: spike_sync.Server, prev_seq: u64,
    ops_sent: Vec<spike_sync.Op>, resp: spike_sync.PushResponse, now_ms: u64) -> () needs { sql.Db } fails { sql.Error }
pub fn persist_push(user_id: str, ops_sent: Vec<spike_sync.Op>,
    resp: spike_sync.PushResponse, now_ms: u64) -> () needs { sql.Db } fails { sql.Error }
pub fn load_server(user_id: str, epoch: str, devices: [str],
    assets: [(str, u64, str)]) -> spike_sync.Server needs { sql.Db } fails { sql.Error }
pub fn load_server_catalog(user_id: str, epoch: str, devices: [str],
    assets: [spike_sync.AssetInfo]) -> spike_sync.Server needs { sql.Db } fails { sql.Error }
pub fn load_pull_page(user_id: str, epoch: str, after: u64, limit: u64,
    types: [str], now_ms: u64) -> spike_sync.PullResponse needs { sql.Db } fails { sql.Error }
pub fn latest_snapshot_meta(user_id: str) -> Option<SnapshotMeta> needs { sql.Db } fails { sql.Error }
pub fn current_seq(user_id: str) -> u64 needs { sql.Db } fails { sql.Error }
```

Snapshot (`snapshot.blood`):

```text
pub fn encode_personal_state(state: spike_sync.UserState) -> str
```

`persist_push` is a convenience for pushes without synthetic conflict copies; if
`resp.conflict_copies` is non-empty it fails `sql.Error.Usage` because the synthetic op's
exact body/HLC only exists on the post-push `Server`. Route handlers should always use
`persist_push_from_server`.

## Intended HTTP call sequence (parent server)

### `POST /api/v1/sync/ops`

1. Authenticate device; read body. `match decode_ops_body(body)`: on `Err(e)` return HTTP
   400 JSON `{"code": e.code, "detail": e.message, "path": e.path}` (or 413 if
   `e.code == "batch_too_large"`, with `max_ops: 500`). Also reject op-level/body
   `device_id` mismatch with authenticated device per auth policy.
2. Read current epoch (e.g. `latest_snapshot_meta(user_id)` or server config), device list
   and asset catalog from SQL, then `srv = load_server(user_id, epoch, devices, assets)`
   (use `load_server_catalog` if deleted assets must be represented).
3. `prev = srv.seq`; `resp = srv.push(req.device_id, req.log_epoch, req.ops)`.
4. If `resp.status == 200`, call
   `persist_push_from_server(user_id, srv, prev, req.ops, resp, now_ms)` before replying.
   The transaction is idempotent per `op_id`, so a client retry after a lost response is
   safe (the new `srv.push` returns duplicates/replayed rejections; persistence writes
   nothing new).
5. Return HTTP `resp.status`: for 200, `encode_push_response(resp)`; for non-200
   (`409 epoch_mismatch`, `413 batch_too_large`, `403 unknown_device/device_revoked`) use
   `encode_push_response(resp)` (contains `status`, `code`, `error_code`, epoch/server
   fields) as problem+json.

### `GET /api/v1/sync/ops?after=&limit=&types=`

1. Parse `after`, `limit` (0 -> 100), optional comma-separated `types`. Read epoch.
2. `resp = load_pull_page(user_id, epoch, after, limit, types, now_ms)` (does not replay
   state; matches S6 cursor semantics: limit counts scanned rows before type filtering,
   contiguous `next_cursor`, 410 when `after < min_retained_seq - 1` or `after > seq`).
3. Return `encode_pull_response(resp)` with HTTP 200 or 410. (Optionally override
   `resp.server_hlc`/`server_time_ms` with a cached live `Server` clock before encoding.)
   For a different epoch, return 409 `epoch_mismatch` (client resnapshots, keeps outbox).

### `GET /api/v1/sync/snapshot`

1. `srv = load_server(user_id, epoch, devices, assets)`;
   `snap = srv.snapshot()` (or `base_snapshot()` for compaction base).
2. Serialize the doc 04 §6.4 snapshot payload using `snap` (`snapshot_seq`,
   `catalog_seq`, `min_retained_seq`, `log_epoch`, `server_hlc`,
   `iso_time_ms(snap.server_time_ms)`, `state`, `assets`) together with the catalog
   sections owned by the server. Encode the personal state with
   `encode_personal_state(srv.state)` (exact shape above); gzip/ETag handling and outer
   snapshot envelope remain server-side, and `spike_sync.state_hash(srv.state)` is
   available for ETag / consistency checks.
3. `min_retained_seq` comes from `srv.min_retained_seq` (from `sync_snapshot`).

### `GET /api/v1/sync/status`

1. `seq = current_seq(user_id)`, `meta = latest_snapshot_meta(user_id)` (default
   `min_retained_seq = 1`, epoch from server config if no row).
2. Return `{"personal_seq": seq, "catalog_seq": 0, "min_retained_seq": meta.min_retained_seq,
   "min_retained_catalog_seq": 0, "log_epoch": epoch, "server_time": iso_time_ms(now_ms),
   "server_hlc": spike_sync.format_hlc(now_ms, 0, spike_sync.SERVER_DEVICE_ID)}`.

## Limitations

- **Synthetic conflict copies** must be persisted via `persist_push_from_server` (using
  `srv.live_ops`); `persist_push(ops_sent, resp)` alone cannot recover their exact body/HLC.
- **Compaction:** this package stores the complete accepted log in `sync_op`; it does not
  delete/archive compacted ops or write a real materialized snapshot into
  `sync_snapshot.state_json`. `min_retained_seq`/`snapshot_seq` metadata is honored by
  pull and by `load_server` replay, and `base_state` is reconstructed by replaying
  `seq <= snapshot_seq`, so logs after metadata compaction replay correctly as long as all
  accepted rows remain in `sync_op`. If a future job deletes rows <= S or truncates the log,
  `load_server` would need a real snapshot deserializer (not implemented).
- **Startup/replay cost:** `load_server` reads and applies every accepted op in seq order
  (O(N) decode + HLC sweep); acceptable for M2, later use snapshots or a cached server object.
- **Server clock on reload:** `load_server` sets `now_ms` to the latest stored
  `server_received_at`; responses after reload may have a different `server_hlc` than the
  original process (state, seq, dedupe results, cursors and 410 behavior match).
- **Strict decoder:** unknown request/payload fields are rejected; locator display hints are
  the only allowlisted-and-dropped extras. Client/future additive fields in sync payloads
  must be added to the allowlists here.
- **No HTTP, auth, gzip/ETag, snapshot outer envelope, or batch byte limit** in this
  package (only the 500-op count check in the decoder and `encode_personal_state` for the
  personal-state object); those remain in `packages/server`. The snapshot serializer does
  not include annotation history/evidence records, and collection tombstones retain only
  their present items.