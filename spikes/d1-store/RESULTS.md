# D1 — data layer on bsqlite / sql.sqlite

**Spike:** Sanguine M1 spike D1 in Blood v0.0.19  
**Package:** `spike_store` (`/home/luis/Projects/sanguine/spikes/d1-store`)  
**Runtime data:** `/tmp/opencode/d1-store/`  
**Status:** complete for the D1 data-layer questions; one optional external oracle check was blocked by the installed SQLite version (see §7).

---

## 1. What was built

| File | Contents |
|---|---|
| `package.blood`, `package.lock` | Blood package pinned to Blood `v0.0.19` (`sql.sqlite`, `sql`, `bsqlite` locked at commit `2d107f13…`) |
| `src/schema.blood` | Six forward-only migrations (schema version 6): catalog, classification/search source, FTS5+triggers, jobs, sync skeleton, personal reading state |
| `src/store.blood` | Explicit clock helper, pragma configuration/readback, transaction-safe custom migration runner, `?` query helper |
| `src/search.blood` | FTS5 query sanitizer/MATCH builder and Blood-side weighted BM25 ranking (G-FTS-RANK) |
| `src/backup.blood` | Quiesce + checkpoint + copy + `manifest.json` (G-BACKUP) and logical SHA-256 checksum |
| `src/store_tests.blood`, `src/search_tests.blood` | Schema/migration/constraint/transaction/FTS/JSON/WAL/backup tests and golden ranking tests |
| `src/bench.blood` | File-backed 5,000-work / 10,000-copy dataset benchmark, WAL snapshot test, checkpoint, backup/restore and tamper check |

### Schema tables

- **Catalog/accounts:** `users`, `devices`, `contributors`, `contributions`, `series`, `work_series`, `works`, `editions`, `copies`, `assets`, `identifiers`, `genres` (self-FK parent), `work_genre`, `tags`, `work_tag`.
- **Search:** denormalized `work_search` (integer `search_rowid` key, `work_id` unique FK) and external-content `works_fts` using `fts5(... tokenize='unicode61')` with `content='work_search', content_rowid='search_rowid'`; three triggers (`work_search_ai/ad/au`) keep the index in sync on insert/update/delete.
- **Jobs:** `jobs` with states, attempts, lease, JSON payload/progress checks and partial unique `dedupe_key`.
- **Sync skeleton:** `user_sync_counter`, `sync_op` (PK `(user_id, seq)`, unique `(user_id, op_id)`, JSON payload check), `processed_op` (PK `(user_id, op_id)`), `sync_snapshot` (JSON state/daily stats, `log_epoch`).
- **Personal reading:** `reading_position`, `read_evidence`, `read_mask`, `annotation`, `reading_state`, `asset_progress`. Evidence/masks are append-only-shaped tables with range checks; annotations have per-field HLC JSON and soft-delete/conflict columns; reading state has status/rating checks; progress has coverage/frontier fields.

**SQL subset discipline:** only bsqlite-supported SQL is used. No recursive CTEs, RIGHT/FULL/NATURAL joins, GLOB/REGEXP/MATCH expressions, extra virtual tables, correlated subqueries, or virtual columns. Used features verified in the tests: foreign keys (CASCADE/RESTRICT/SET NULL), CHECK constraints including `json_valid`, JSON1 `json_extract`/`json_valid`, partial unique indexes, upsert-free plain INSERT/UPDATE/DELETE, `NULLIF`, external-content FTS5 with unicode61, and triggers.

### Clock and durability choices

- **Pragmas:** `sql.sqlite.Open(path, readers: 4, busy_ms: 5000)` gives WAL + foreign_keys ON + busy timeout. Because `sql.sqlite.Open` defaults `synchronous=NORMAL`, `configure_store()` explicitly sets `PRAGMA synchronous = FULL` and `PRAGMA foreign_keys = ON` outside a transaction. Readback assertions in tests: `journal_mode=wal`, `synchronous=2`, `foreign_keys=1`, `busy_timeout=5000`, `page_size=4096`.
- **Clock:** bsqlite's SQLite date/time default is the frozen `2026-12-15T16:00:00Z` clock. The store never uses `CURRENT_TIMESTAMP`/`CURRENT_DATE`; all timestamps are explicit INTEGER Unix milliseconds from `std.time.wall_ns()/1e6` with a live Blood clock in tests/benchmark (`std.sys.Clock.Live`). No bsqlite wall-clock override was needed for this schema.
- **Migrations:** custom runner in `store.blood` rather than `sql.migrate`, because `sql.migrate` splits migration text on top-level semicolons and is documented as not `CREATE TRIGGER ... BEGIN ...; END;`-aware. Each pending migration runs through bsqlite's script executor inside one `BEGIN IMMEDIATE … COMMIT` with the `schema_migrations` row; already-applied SHA-256 checksums are verified and mismatches fail `sql.Error.MigrationMismatch`.

---

## 2. Tests and checks (exact results)

Run from `/home/luis/Projects/sanguine/spikes/d1-store` with `PATH=/tmp/opencode/blood-bin/v0.0.19:$PATH`:

```text
$ blood test
ok listed=0 picked=11 executed=10 passed=11 failed=0 skipped=0 refused=0 cached=1

$ blood check
ok: check
```

The 11 tests cover:

1. six migrations apply, rerun is a no-op, tampered checksum fails `MigrationMismatch`, trigger/FTS objects exist;
2. FKs (Cascade/Restrict), CHECKs, JSON1 valid/invalid, partial unique indexes (root/child genre slugs, one primary genre per work, job dedupe key), composite identifier uniqueness;
3. transaction commit, rollback on error (atomic), nested `sql.InTx` savepoints (inner success kept, inner failure rolled back), explicit `Db.begin/rollback`;
4. FTS5 external-content trigger sync on insert, text update (old term removed, new term found), delete, and FK cascade delete from `works`;
5. representative reading tables constraints (range checks, status/rating checks, JSON locators/anchors, progress row);
6. sync skeleton constraints (per-user op uniqueness, per-user composite PK, JSON checks, snapshot/processed_op);
7. file-backed WAL pragmas, concurrent WAL readers while a writer holds an uncommitted transaction (readers saw 2 committed works, writer saw 3, after commit 3, reader count exposed the snapshot), explicit `.Truncate` checkpoint and reopen with migrations no-op;
8. backup → manifest → restore into a fresh file → `integrity_check == ok` and equal row counts/logical checksum;
9. golden ranking fixture with exact expected orderings and score monotonicity;
10. query tokenizer/MATCH sanitization (quotes, OR words treated as terms, dedupe, blank query);
11. benchmark test (see §3).

### `blood lint` (run, not clean)

```text
$ blood lint
exit 1
```

It reports advice/warnings from the locked `bsqlite` dependency (large `Copy` structs, `while_push_grow`, etc.) and a few advisory/warning items in spike code (`large_copy_struct` on `RankConfig`/`CorpusStats`, `unmarked_copy` on `SeedSummary`, needless clones in benchmark seeding, `silent_catch` in cleanup/rollback helpers). No lint error affects `blood check` or `blood test`; a production store should resolve or waive these in `blood-lint.json`.

---

## 3. Performance dataset and benchmark (exact output)

Command:

```text
$ blood test --show-output -k "benchmark D1"
```

Output:

```text
spike_store.benchmark D1 store: seed 5000 works, latency percentiles, WAL snapshot, checkpoint, backup/restore (depth 0, Direct) native
  pass cases=1
seed works=5000 copies=10000 commits=25 inserted_rows=51299 elapsed_ms=3746 works_per_s=1334.7570742124933 copies_per_s=2669.5141484249866 rows_per_s=13694.34063000534 db_bytes=4096 wal_bytes=32012432
search queries=69 total_hits=69105 max_hits=2165 stats_compute_ms=44 elapsed_ms=942 end_to_end_p50_us=12041.27 end_to_end_p95_us=22407.50 end_to_end_p99_us=30793.58 fts_match_only_p50_us=1685.85 fts_match_only_p95_us=2270.92
wal_snapshot committed_works=5000 committed_search=5000 readers_see_works=5000 readers_see_search=5000 writer_sees_works=5001 writer_sees_search=5001 after_rollback_works=5000
checkpoint busy=0 log=0 checkpointed=0 db_bytes_before=4096 db_bytes_after=16199680 wal_bytes_before=32012432 wal_bytes_after=0
backup manifest_ok=true restore_equal=true backup_elapsed_ms=234 schema_version=6 db_bytes=16199680 db_sha256=60c56516cbce698cce841f1c55ff9ceb89c05dfbbbbcb689e68eed7e8e4724be logical_checksum=3d42aec85796e10ae114f7b7164793082ac5acbd1a88d5d3c8a7165211d179cb checkpoint_log=0
backup_tamper_detected=true

ok listed=0 picked=1 executed=1 passed=1 failed=0 skipped=0 refused=0
```

### Dataset size (verified against the benchmark DB)

`sqlite3 /tmp/opencode/d1-store/run/sanguine.db "SELECT … count(*) …"`:

| Table | Rows |
|---|---:|
| works | 5,000 |
| editions | 5,000 |
| copies | 10,000 |
| assets | 5,000 (one per digital copy; physical copies have none) |
| work_search | 5,000 |
| works_fts_docsize | 5,000 |
| identifiers | 5,000 |
| contributors / contributions | 120 / 6,667 |
| series / work_series | 20 / 1,250 |
| genres / work_genre | 16 / 5,715 |
| tags / work_tag | 16 / 2,667 |
| users / devices | 1 / 1 |
| schema_migrations | 6 |

- **Insertion:** 25 transactions × 200 works; 51,299 rows inserted in **3,746 ms** → **1,335 works/s**, **2,670 copies/s**, **13,694 rows/s** (FULL synchronous commits and trigger-maintained FTS included).
- **DB size:** main file after checkpoint **16,199,680 bytes (15.45 MiB)**; page size 4096. Before checkpoint (autocheckpoint disabled for this run) main file was 4096 bytes with **32,012,432-byte WAL** (FULL sync WAL frames; bsqlite checkpoint compacts to 15.45 MiB and truncates WAL to 0).
- **Search latency:** 69 representative queries (24 single title/description words, 20 two-word AND queries, 10 author queries, 10 series queries, 5 misses), 69,105 total hits, max 2,165 hits for one query. End-to-end (FTS5 candidate MATCH + join + Blood weighted-BM25 rank) **p50 12.04 ms, p95 22.41 ms, p99 30.79 ms**. FTS5 MATCH-only `COUNT(*)` **p50 1.69 ms, p95 2.27 ms**. Corpus stats (`compute_corpus_stats`, one full `work_search` scan + tokenization) took **44 ms** and is intended to be cached, not measured per query.
- **Budget check:** doc 01 §6.2 search/list p95 ≤ 50 ms at 5k works / 10k copies → **measured search p95 22.4 ms, pass**. (This measures the search query path, not a list/browse endpoint or concurrent load.)

### Concurrent WAL snapshot, checkpoint, backup/restore

- **Reader snapshot:** while the writer held an open `BEGIN IMMEDIATE` transaction containing a new work + `work_search` row, two concurrent tasks read through the WAL reader pool and saw **5,000** works / **5,000** search rows (committed snapshot); the writer saw **5,001/5,001**; after rollback readers/writer saw **5,000** again. This exercises the key WAL property on file-backed `sql.sqlite.Open(readers: 4)`.
- **Checkpoint:** with `PRAGMA wal_autocheckpoint = 0` before seeding, `wal_checkpoint_mode(.Truncate)` returned `busy=0 log=0 checkpointed=0` after WAL reached 32,012,432 bytes; file sizes prove effect: main 4,096 → 16,199,680 bytes, WAL 32,012,432 → 0 bytes. Note: bsqlite reports `log/checkpointed = 0/0` here even with a nonempty WAL (see §6); backup code only treats `busy != 0` as failure.
- **Backup/restore:** quiesce (no active tx) → `.Truncate` checkpoint → copy main DB → `manifest.json` with schema version, byte size, file SHA-256, logical row checksum, checkpoint status and 26 table row counts; **234 ms**. Manifest loaded back equal; fresh restore open passed `PRAGMA integrity_check = ok`, matched every table count and logical checksum; appending one byte to a copy of the backup DB changed `db_sha256` and was detected (`backup_tamper_detected=true`).
- Manifest sample: `/tmp/opencode/d1-store/run/backup/manifest.json`; restored DB: `/tmp/opencode/d1-store/run/restored.db`.

---

## 4. Blood-side BM25 ranking (G-FTS-RANK)

Implemented in `src/search.blood`; no SQL `bm25()` is required.

1. **Query parsing:** `tokenize` lowercases ASCII and keeps runs of ASCII alphanumerics/non-ASCII bytes; `query_terms` dedupes, caps at 12 terms / 64 bytes; `match_expression` emits only quoted terms joined by spaces (AND). This prevents FTS syntax injection and respects bsqlite FTS5's lack of OR/NOT/NEAR support.
2. **Candidate fetch:** one SQL query joins `works_fts` candidates to `work_search` and selects all indexed fields.
3. **Corpus statistics:** `compute_corpus_stats` scans `work_search` (5,000 rows in 44 ms in the benchmark) and computes document count and average token length per field. Caller caches it; production should recompute/maintain on catalog change.
4. **IDF:** for each unique query term, one `SELECT count(*) FROM works_fts WHERE works_fts MATCH ?` query obtains document frequency; `idf = ln(1 + (N - df + 0.5)/(df + 0.5))`.
5. **Scoring:** field-weighted BM25 (k1=1.2, b=0.75) with weights title 5.0, authors 3.5, series 2.5, subtitle 2.0, contributors 1.25, tags 1.2, genres 0.8, description 0.5; plus title all-terms bonus 2.0·Σidf and exact-title bonus 4.0·Σidf. Ties break by ascending `search_rowid` (deterministic).
6. **Golden fixture:** 8 works, 8 tests of expected ordering:
   - `darkness` → `[w6, w5, w4, w7, w1]` (shorter titles win BM25 title score; `w5` beats `w4` via description; description-only last)
   - `hainish` → `[w3, w1]` (series + description beats series only)
   - `le guin` → `[w1, w2, w3, w8]` (equal author scores, rowid tie-break)
   - `darkness hand` → `[w5, w1]` (title boost beats description-only)
   - `fantasy` → `[w2, w5, w7, w8]` (genre boost first, description-only last)
   - `earthsea`, `wizard earthsea` → `[w2]`; `zzzz` → `[]`.
   Tokenizer/MATCH sanitization is tested against `OR` injection, embedded quotes, duplicate words and blank queries.

### Ranking limitations / tuning notes

- Ranking tokenization is ASCII-lowercased; FTS5 `unicode61` also folds diacritics, so a diacritic-only MATCH can have zero Blood token overlap and fall back to rowid order. Unicode-aware folding is a follow-up.
- No OR/NOT/NEAR (bsqlite FTS5 rejects them) and no prefix-query-ranking path yet (FTS5 supports `"term"*` but ranker currently counts exact tokens).
- One df SQL round-trip per unique term (2–3 queries for typical multi-word queries), in addition to the candidate query; prepared-statement caching covers the fixed SQL shape.
- Broad single-term queries dominate p99 (max 2,165 candidates); per-candidate field token `Vec<str>` allocations can be reduced later (reusable buffers / pre-tokenized search shadow / SQL docstats) if load tests show pressure.

---

## 5. Backup / restore findings (G-BACKUP)

- **Works for DB:** quiesce + `PRAGMA wal_checkpoint(TRUNCATE)` + main-file copy + manifest (schema version, row counts, logical checksum, file SHA-256, checkpoint status) + restore verification (`integrity_check`, row counts, logical checksum) + tamper detection. Tested in unit test and benchmark.
- **Caveats:** single-writer contract means `backup_database` must be called with no active write transaction; no online backup API is used. Only the main DB file is copied (after checkpoint truncates WAL); `-wal`/`-shm` are not copied. The manifest covers only DB tables; Sanguine blobs/covers still need blob hashes/sizes and a blob restore check in production (the schema has asset metadata only in this spike).
- Logical checksum hashes ordered text projections of all 26 tables; it is intentionally logical (layout-independent) but not a replacement for file hash + SQLite integrity check.

---

## 6. SQL-subset / bsqlite issues and notes

1. **`sql.migrate` cannot run trigger migrations.** Its semicolon splitter is not trigger-body aware; we verified this in the package README and worked around it with the small transactional script runner in `store.blood`. Recommendation: keep the runner in `store` or upstream trigger-aware splitting to `sql.migrate`.
2. **Default durability is NORMAL.** `sql.sqlite.Open` sets `synchronous=NORMAL`; our `configure_store()` must run `PRAGMA synchronous=FULL` explicitly (verified `synchronous == 2`). `foreign_keys == 1` and `busy_timeout == 5000` verified on the writer; do not rely on defaults.
3. **Autocheckpoint behavior.** Without intervention, a 5k-work seed left `-wal` at 0 bytes (main file already full size), suggesting bsqlite auto-checkpointed/truncated during the 25 commits. To exercise an explicit checkpoint the benchmark sets `PRAGMA wal_autocheckpoint = 0`; production should choose an explicit checkpoint/backup policy and not rely on defaults.
4. **Checkpoint status quirk.** `wal_checkpoint_mode(.Truncate)` returned `busy=0, log=0, checkpointed=0` even though the WAL held 32 MB; file sizes showed checkpoint completion. Treat `busy == 0` as success and verify files/sizes; consider reporting upstream or investigating whether bsqlite reports post-truncate counters.
5. **FTS5 restrictions confirmed:** only quoted terms/phrases/prefix terms (no OR/NOT/NEAR), no `bm25()` auxiliary function surfaced, external-content FTS5 with `unicode61` works, triggers (`INSERT INTO works_fts(works_fts, rowid, ...) VALUES('delete', ...)`) work including FK cascade deletes. Ranking must stay in Blood.
6. **Supported SQL relied on:** JSON1 (`json_valid`, `json_extract`), partial unique indexes (`WHERE`), CHECK constraints, `NULLIF`, composite PK/UNIQUE/FKs with CASCADE/RESTRICT/SET NULL, `ALTER` not used. No unsupported SQL constructs are present. MySQL/other backends are out of scope.
7. **Test isolation:** benchmark writes under `/tmp/opencode/d1-store/`; tests use MemFs except file-backed tests under `/tmp/opencode/d1-store/test-*`. Do not run two benchmark instances concurrently against the same `/tmp/opencode/d1-store/run` directory.

---

## 7. Oracle harness result

Built the bsqlite CLI into `/tmp/opencode/d1-store/bsqlite` (`blood --db /tmp/opencode/d1-store/oracle-build build --dev bsqlitecli.main`, ~7 s) and invoked:

```sh
BLOOD=/tmp/opencode/blood-bin/v0.0.19/blood OUT=/tmp/opencode/d1-store/bsqlite-acid \
  sh /tmp/opencode/blood-src/pkg/bsqlite/oracle/acid.sh \
  /tmp/opencode/d1-store/bsqlite /usr/bin/sqlite3
```

Result: `rc=1`; acid.sh refused the environment after building the oracle binary:

```text
ok: built bsqlite.acid.main -> /tmp/opencode/d1-store/bsqlite-acid
acid: unexpected linux sqlite3 version: 3.54.1 2026-10-16 14:45:20 ... (64-bit)
```

The harness requires its pinned Linux SQLite 3.54.0; the host has 3.54.1. The ACID oracle was therefore **not completed** in this environment (no stock-SQLite cross-engine result is claimed). Our schema/DML/FTS/backup tests ran against bsqlite only.

---

## 8. Recommendation and remaining gaps

**Recommendation:** proceed with `sql.sqlite` + `bsqlite` for Sanguine's store, with these production choices proven here:

- Keep the schema inside this subset; use partial indexes and JSON1 checks; keep `work_search` service-maintained and let the three triggers own FTS5 sync.
- Use a transactional migration runner that supports triggers (or wait for `sql.migrate` trigger support); verify checksums and fail migrations atomically.
- Set `synchronous=FULL` and `foreign_keys=ON` explicitly at open; use explicit Blood-millisecond timestamps and a live clock where SQLite date/time is ever used.
- Use `sql.sqlite.Open(readers: 4, busy_ms: 5000)` for the single writer + WAL readers; concurrent readers correctly see the last committed snapshot while a writer transaction is in flight.
- Keep ranking in Blood (G-FTS-RANK): golden ordering and p95 22.4 ms at 5k/10k are acceptable for D1, with corpus stats cached and further allocation optimization optional.
- Ship DB backup as quiesce + checkpoint + file copy + manifest/checksum/restore verification, then add blob manifest/restoration and online-write coordination (G-BACKUP remains open for blobs and fault injection).

**Still open / follow-ups:**

- Blob store and blob checksum/restore checks are not in this spike (DB metadata only).
- Larger D1/D2 load tests (100k sync ops, 2M read intervals, concurrent HTTP search/list) not run; only search query path measured.
- Prefix/phrase query ranking, Unicode/diacritic matching parity, and allocation-free ranker tuning remain.
- ACID oracle against pinned SQLite 3.54.0 and `blood lint` clean-up remain.
