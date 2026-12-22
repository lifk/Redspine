# S6 — Sync ops, snapshot, compaction, log-epoch convergence spike

**Status:** passed (Blood v0.0.19, package `spike_sync`).
**Scope:** pure in-memory Blood implementation of the normative rules in
`docs/design/04-reading-sync.md` §3, §5, §6 and §8. No network, no SQLite, no JSON wire
encoding. Everything is deterministic and runs from `blood test` / `blood run`.

## Package layout

| Path | Contents |
|---|---|
| `package.blood`, `package.lock` | package `spike_sync`, entry `spike_sync.main`, zero dependencies |
| `src/keys.blood` | HLC parse/format (`physical-counter-device8`), HLC clock, total key `(hlc, device_id, op_id)` |
| `src/ranges.blood` | half-open `[start,end)` range validation/normalization/union-size |
| `src/model.blood` | op payload structs and all 12 op body variants, registers, state, snapshot/server/client types |
| `src/materialize.blood` | per-field LWW apply, annotation tombstones + conflict-copy seed, evidence/mask HLC sweep, read state derivation, collections, sessions, flags, daily stats |
| `src/canonical.blood` | deterministic canonical state serialization, op fingerprint, BLAKE3 state hash |
| `src/server.blood` | per-user log/push/pull/snapshot/compaction/epoch restore, validation, dedupe, 409/410/413 |
| `src/client.blood` | outbox, push results/dead letters, pull pages, snapshot install, reconnect sync loop, clock-skew reset |
| `src/sim.blood` | seeded 5-device randomized simulation and reference/replay checks |
| `src/main.blood` | `blood run` report driver (8 seeds) |
| `tests/golden_tests.blood` | 15 golden scenarios |
| `tests/extra_tests.blood` | outbox replay, partial rejection/retry, range/state fuzz, validator fuzz |
| `tests/sim_tests.blood` | seeded convergence fuzz (runs seeds 0..7) + determinism check |

## Commands and output

All commands run from `spikes/s6-sync/` with
`PATH=/tmp/opencode/blood-bin/v0.0.19:$PATH`.

```text
$ blood check
ok: check

$ blood test
query-v2 test scope=workspace
spike_sync.randomized five-device convergence fuzz (depth 0, Direct) native
  pass cases=8
ok listed=0 picked=21 executed=15 passed=21 failed=0 skipped=0 refused=0 cached=6

$ blood test --list
... 21 test names: 15 golden, 4 extra (outbox/partial/range fuzz), 2 simulation ...
ok listed=21 picked=21 executed=0 passed=0 failed=0 skipped=0 refused=0

$ blood pkg lock --offline
pkg: 0 verified dependencies
```

`package.lock` is `Lock { deps: [] }`.

`blood run` executes the 8-seed report (seed 0..7). Summary columns:

| seed | target | generated | invalid injected | pushes | dup responses | rejections | dead letters | pulls | snapshots | compactions | epoch resets | conflict copies seen | final seq | covered units | annotations | conflict copies final | sessions | collections | duplicate replay | all invariants |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 0 | 180 | 180 | 3 | 61 | 3 | 2 | 5 | 26 | 18 | 4 | 1 | 5 | 183 | 398 | 24 | 6 | 2 | 3 | 30 | true |
| 1 | 210 | 210 | 5 | 67 | 5 | 7 | 11 | 24 | 17 | 4 | 1 | 1 | 205 | 200 | 29 | 3 | 2 | 3 | 30 | true |
| 2 | 240 | 240 | 1 | 60 | 5 | 2 | 5 | 37 | 21 | 4 | 1 | 3 | 242 | 355 | 34 | 6 | 2 | 3 | 30 | true |
| 3 | 270 | 270 | 1 | 63 | 9 | 3 | 6 | 47 | 20 | 4 | 1 | 3 | 270 | 301 | 41 | 5 | 4 | 3 | 30 | true |
| 4 | 180 | 180 | 7 | 52 | 4 | 4 | 4 | 24 | 21 | 4 | 1 | 1 | 182 | 255 | 24 | 3 | 3 | 3 | 30 | true |
| 5 | 210 | 210 | 6 | 61 | 2 | 8 | 10 | 54 | 22 | 4 | 1 | 5 | 214 | 264 | 31 | 8 | 1 | 3 | 30 | true |
| 6 | 240 | 240 | 4 | 58 | 9 | 4 | 7 | 45 | 19 | 4 | 1 | 5 | 248 | 268 | 37 | 12 | 3 | 3 | 30 | true |
| 7 | 270 | 270 | 7 | 77 | 8 | 8 | 10 | 39 | 20 | 4 | 1 | 5 | 279 | 312 | 41 | 12 | 2 | 3 | 30 | true |

Every row ends with: `conv=1 hashes=1 ref=1 basesuffix=1 seqcontig=1 validok=1 copiesok=1
replayok=1` and a 64-hex BLAKE3 canonical state hash. Final seq exceeds generated count by the
number of server-generated conflict-copy ops and is lower by rejected ops (out-of-bounds injected
ops and patches/deletes that raced ahead of their create before it was accepted).

Example full report line (seed 0):

```text
seed=0 target=180 gen=180 invalid=3 pushes=61 dup_resp=3 rej=2 dead=5 pulls=26 snaps=18 comp=4 epochs=1 cc_seen=5 seq=183 cov=398 ann=24 cc_final=6 sess=2 cols=3 hist=9 stats=1 replay_dup=30 conv=1 hashes=1 ref=1 basesuffix=1 seqcontig=1 validok=1 copiesok=1 replayok=1 hash=e8f72f9357b5eaad4d17aaa16577fb5b53155aeca68050a83ca98569e29a7ca6 clients=c0:seq=183,ep=epoch-2-0,out=0,dead=1,eq=1; c1:seq=183,ep=epoch-2-0,out=0,dead=3,eq=1; c2:seq=183,ep=epoch-2-0,out=0,dead=1,eq=1; c3:seq=183,ep=epoch-2-0,out=0,dead=0,eq=1; c4:seq=183,ep=epoch-2-0,out=0,dead=0,eq=1;  bad=
```

## What the tests cover

Golden scenarios (all pass):

- **Jump to end** — position at page 320 adds zero evidence, coverage/frontier/furthest stay 0,
  `max_visited_end=320`, finished unchanged; explicit finish at 0% sets `finished_at`, never
  auto-applied, and clears it coherently on leaving `finished`.
- **Two-device union** — A reads `[0,20)`, B offline reads `[40,60)` → `[0,20) ∪ [40,60)`,
  covered 40, frontier 20, furthest 60, both per-device positions kept, resume picks the
  HLC-newest (device, op) position; preferring the opened asset works.
- **Mask + reread** — `read.mask [0,10)` hides older evidence without deleting raw evidence;
  newer reread `[1,2)` reappears; whole-book reset hides all older evidence; late-arriving
  older evidence stays hidden because `(hlc, device, op_id)` is ≤ the mask key.
- **Finished suggestion** — 96/100 covered does not qualify; covering the final unit does;
  explicit `finished` suppresses suggestion.
- **Concurrent annotation fields** — note on A and style on B both merge; same-field conflict
  keeps the higher key and records the losing value in annotation history.
- **Delete vs edit** — offline patch with `base_seq < tombstone.seq` leaves the annotation
  deleted and emits a conflict copy (`conflict_of`, merged/incoming fields) through the log;
  push response returns `conflict_copies`; causal patch with `base_seq ≥ tombstone.seq`
  restores the annotation without resurrecting duplicates.
- **Stale position / stale field edit / invalid ranges** — older same-device position and older
  field HLC are accepted but do not overwrite newer state; out-of-bounds, reversed and zero-length
  evidence are rejected (`range_out_of_bounds` / `range_invalid`) with no seq and no state change.
- **Cursor pagination** — limit 3 returns ascending ops, concurrent writes during pagination are
  delivered exactly once, `next_cursor` never skips, final pull returns empty with same cursor.
- **Compaction + 410** — compact at S=5 sets `min_retained_seq=6`; pull with `after < 5` returns
  `410 cursor_expired` with `snapshot_seq=5`; `after=5` is valid and returns the suffix; client
  sync resnapshots keeping outbox; replaying an archived op returns duplicate with original seq
  and no state change.
- **Snapshot at every S + suffix** — for every prefix S of a mixed evidence/mask op stream,
  replayed suffix produces the same canonical hash as full replay.
- **Epoch mismatch** — lost server state restored from backup under new epoch; old-epoch push
  returns 409 `epoch_mismatch` with new epoch, outbox is untouched; sync resnapshots, keeps
  outbox, re-pushes unseen op (accepted), converges with other clients.
- **Dedup/idempotence/clock** — duplicate within batch and full batch replay return original
  seqs; same `op_id` different payload → `op_id_conflict`; same session UUID different op_id
  does not double-count; >24 h future HLC → retryable `clock_out_of_range`, not recorded as
  processed, client resets clock/HLCs and retry succeeds.
- **Sessions/stats** — overlap >5 min and `ended_at < started_at` sessions kept with flags but
  excluded from daily active time; timezone offset places a session on the captured local date;
  duplicate session UUID does not add activity.
- **Collections** — metadata LWW, per-item register, delete tombstone blocks stale offline item
  set; deleted collection remains tombstoned.

Extra tests: lost-response outbox retry returns duplicates and drains without double-counting;
partial rejection dead-letters permanent errors while keeping retryable `clock_out_of_range` in
outbox until sync; random evidence/mask sweep equals a pointwise per-unit reference after every
op; validator fuzz never clamps invalid ranges.

Simulation assertions after drain (seeds 0..7, plus determinism check seed 3 twice):

- 5 devices, 180–270 generated valid ops per seed (+1–7 injected invalid ops in random batches),
  covering all op types, reorders within batches, duplicates, network drops, lost responses,
  partial rejection, compactions, cursor expiry resnapshots, and one backup/restore epoch reset.
- Every client `applied_seq == server.seq`, same `log_epoch`, empty outbox.
- Canonical BLAKE3 state hash equal across all 5 clients, server, and a fresh client that
  installs the server snapshot.
- Full replay from the accepted log (seq contiguous 1..N) equals server state; base snapshot at
  S + live suffix equals server state.
- Every valid generated op is in `processed` as accepted (patches/deletes racing ahead of a
  create are allowed permanent `annotation_not_found`); every conflict copy ID returned in a
  delivered push response survives in final state; at least one conflict copy exists from the
  scripted delete-vs-edit prelude.
- Replaying 30 accepted ops from device 0 returns all duplicates with original seqs and leaves
  seq, state hash, coverage, annotation/session/daily-stat/history counts unchanged.
- Same seed reproduces the same state hash, final seq and generated count.

## Invariants verified

1. **Operations are facts, derived state is materialized.** State can be rebuilt from snapshot +
   log suffix or full log replay with identical hash; covering evidence is evaluated by HLC key
   comparison `evidence_key > mask_key`; positions never produce evidence.
2. **Per-field LWW with causal tombstone rule.** Field keys are `(physical, counter, device_id,
   op_id)`; sequence order is only for log cursors and tombstone `seq` comparison for
   `base_seq`; concurrent edits merge; delete-vs-edit preserves words as a conflict copy.
3. **Idempotence.** `(user, op_id)` dedupe is durable across compaction and epoch reset (in
   backup); duplicates never add seqs or change state; session UUIDs are independently idempotent.
4. **Cursor algebra.** Pull returns each op once in ascending seq; `next_cursor` only advances
   over contiguous scanned range; 410 iff the client's next op was compacted (`after < S`), and
   snapshot-at-S + suffix equals full replay at every S.
5. **Epoch safety.** Push requires exact `log_epoch`; mismatch is 409 and no op is processed.
   Client refuses to advance cursors across epoch or after 410; it installs a snapshot, keeps its
   outbox, then pushes before pulling; unseen ops are accepted, already-merged ops return duplicate.
6. **Outbox safety.** Accepted, duplicate and permanent-rejected ops leave the outbox (rejected
   permanent goes to dead letters); retryable rejections stay; lost response replay removes the
   same outbox entries as duplicate without state change. Compaction retains processed IDs so
   replays after compaction still return duplicates.
7. **Truthful completion.** Coverage only comes from evidence; suggested finish requires final
   unit covered and ≥95% coverage and not already finished; finished is explicit user state.

## Bugs / limitations discovered

**Spec ambiguities resolved for this spike (confirm before wiring):**

- **Snapshot endpoint semantics under compaction.** The doc defines snapshot at S and pull
  suffix > S, but not whether `GET /snapshot` returns latest seq or the compacted base S. This
  spike exposes `Server.snapshot()` at current seq for fresh clients and
  `Server.base_snapshot()` at compaction base S to test snapshot-at-S + suffix replay. HTTP
  wiring can choose either as long as `snapshot_seq` matches the cursor the client installs.
- **Conflict-copy delivery.** Doc says conflict copies are returned as `conflict_copy_id` and
  delivered by pull. We append a synthetic server op `annotation.create` with
  `op_id = "conflict-copy:<source op_id>"` and server device ID. This makes pull/snapshot replay
  a single code path, but a conflicting patch consumes two seqs (source + synthetic copy), so
  `accepted[].seq` of the source op is its own seq and `server_seq` is two higher. HTTP/bsqlite
  must persist these synthetic ops (or an equivalent result record) consistently.
- **Daily stats derivation.** `units_added` is not defined precisely per day (server receive
  day, HLC day, timezone?); spike sets it to 0 and recomputes `active_ms`/`sessions` from
  non-flagged sessions grouped by `(local_date, start_tz_offset)` on each session op.
  `computed_through_seq` is the seq of the last applied session op, not every op. Wire to
  evidence-derived unit counts if the product needs them.
- **Session overlap scope.** Doc says "overlaps >5 min with an existing session"; spike compares
  against all user sessions regardless of asset, and only flags the newly inserted session.

**Implementation limits (spike-only, not protocol gaps):**

- **Storage model.** Server keeps full evidence/mask records in materialized `ReadAssetState`
  and in the snapshot, rather than a compacted HLC-segment table plus raw `op_archive`. Derivation
  is an endpoint sweep per evidence/mask op (fine for hundreds of ops; bsqlite should store
  boundary segments indexed by asset/key). History is kept in full in state/snapshot (no 30-day
  trim); `op_archive` is unbounded in memory.
- **Server object is one user.** `Server` carries `user_id` and one personal log. Per-user
  partition keys/isolation must be enforced at the bsqlite/API layer; no cross-user test here.
- **Wire limits.** Batch limit 500 ops enforced (413 `batch_too_large`); 1 MiB byte limit and
  `Idempotency-Key` batch header are not modeled. No JSON serialization/deserialization, auth,
  cookies/CSRF, TLS, or compression. Anchor/quote payload size/sanitization limits are not enforced.
- **Pull type filter.** `types` filtering is implemented for diagnostics only: `limit` counts
  scanned log rows and `next_cursor` advances over filtered rows, so a filtered client cannot use
  the cursor as a complete mirror. Client sync always pulls all types, as doc v1 requires.
- **Client local mirror.** `Client.state` reflects the confirmed log/snapshot; pending outbox ops
  are not optimistically materialized into displayed state (though they remain durable in the
  outbox). Outbox persistence across crashes is simulated only by the lost-response scenario in
  memory; SQLite transaction boundary crash matrix remains for wiring.
- **Clock skew diagnostics.** Future >24 h rejection/retry is tested; `hlc_skew_ms` diagnostics
  under 24 h and `temporarily_unavailable` retry code are not surfaced. Server clock is
  deterministic ticks, not wall time.
- **Session/daily flagged values and active units.** `units_seen` is informational only;
  flagged sessions remain in state/snapshot. No weekly aggregates, books-finished stats, or
  re-read counts.
- **Annotation history.** Losing values are recorded only on field LWW overwrite (old value/key);
  conflict copies retain merged fields and `conflict_of`; a restore older value is just a normal
  patch (no dedicated restore API). Annotation `kind` is immutable after create; patch cannot
  clear a range to `None`.
- **Position validation.** Reason/kind are validated; locator page/offset is not bounded against
  `coord_total` (position may point near end); `max_visited_end` clamps to `coord_total`.
  Resume preference for the opened asset is a helper, not a stored field.

**Blood/toolchain notes (not bugs found):** test titles must not equal an existing package
function name; `let` locals are mutable by default; `mut` string-helper parameters require
`mut` at call sites; `get_view` yields `Option<view T>` (use `.to_owned()` for a view of a
struct, `.clone()` for `str` fields) and assigning `??` of `Option<view T>` directly into a
owned struct slot triggered a BIR `UseUninit` diagnostic, so helpers unwrap views with
`is .Some(v)` branches. Draining clients needs repeated client passes because a late client's
push moves `server.seq` ahead of clients already synced in the same pass.

## Remaining for wiring to bsqlite / HTTP

1. **Schema + transactions.** Tables for `users/works/assets` catalog snapshot, per-user
   `ops(user_id, seq, op_id, ...)` live log, `op_archive`, `processed_op(user_id, op_id PK,
   fingerprint, seq, accepted, code)`, base snapshot tables (`read_state` boundary segments,
   masks, positions, reading_states with per-field keys, annotations + field keys + tombstones +
   conflict copies + history, collections/items, sessions, daily_stats), and per-user
   `log_epoch`, `min_retained_seq`, `snapshot_seq`. Push must run validation + op append + state
   materialization + synthetic conflict-copy append + processed write in one SQLite transaction;
   compaction in a transaction that writes base snapshot, moves ops to archive, deletes live ops
   ≤ S and updates `min_retained_seq = S+1`.
2. **API mapping.** Map `PushResponse` / `PullResponse` / `Snapshot` structs to the JSON shapes
   in doc 04 §6.3–6.4 (including 200/403/409/410/413 statuses, `ETag`/`304`, optional
   `types`, `limit`; validation against account assets and owned work snapshots). Add
   `device_id` validation from session auth and revocation, batch byte limit, `Idempotency-Key`.
3. **Snapshot/compaction job.** Nightly/threshold compaction scheduler per user; archive
   retention policy (1 year default) and processed ID retention; tombstone retention window;
   snapshot compression (gzip/br) and 304/If-None-Match support.
4. **Epoch restore path.** Admin operation to restore backup/rebuild log with fresh random
   `log_epoch` UUID; ensure all responses include it; client Android/HTTP stack stores epoch and
   triggers resnapshot + outbox replay on 409 / pull epoch change / 410; catalog log/epoch mirror
   if catalog endpoints are wired.
5. **Client persistence.** Port outbox/state/snapshot install into one local SQLite transaction
   (cursor, min_retained_seq, log_epoch, catalog cursor, outbox preserved), plus crash matrix
   (kill before commit/between commit and outbox insert/after response/during snapshot install),
   and optimistic local overlay for UI.
6. **Concurrency/fuzz scale.** Extend simulation to real HTTP payloads with 500-op batches, 5+
   devices and an always-online client that advances/compacts independently; add clock-skew
   schedules (future >24 h reset with HLC regeneration for all unsent ops, timezone/DST), and
   golden vectors under `contracts/reading/` shared with server/reader tests.
