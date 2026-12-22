# 03 — Server architecture

**Status:** working draft · 2026-12-22  
**Depends on:** [01-product](01-product.md), [02-domain-model](02-domain-model.md), [07-api-contract](07-api-contract.md).  
**Research input:** [05-blood-readiness](../research/05-blood-readiness.md), [03-acquisition-and-metadata](../research/03-acquisition-and-metadata.md).

---

## 1. Shape

One **modular monolith**: a single main process and binary with the admin UI embedded, one SQLite database in WAL mode, one content-addressed blob directory, and an in-process durable job queue. The only optional second process is the **acquisition helper** (IRC + DCC + archive extraction), which is spawned on demand when that module is enabled, owns no database access, and can crash or be restarted without taking the catalog down.

```text
 Android app ──HTTPS──┐
 Web admin   ──HTTPS──┤   reverse proxy (TLS, optional but recommended)
                      ▼
             ┌──────────────────────────────────────────────────┐
             │ Sanguine server (main process)                   │
             │                                                  │
             │  HTTP API / admin pages / auth                   │
             │  ────────────────────────────────────────────    │
             │  Catalog   Reading & Sync   Metadata             │
             │  Ingest    Search           Acquisition (jobs)   │
             │  Jobs (durable)             Assets/Images        │
             │  ────────────────────────────────────────────    │
             │  SQLite (WAL)     Blob store     Inbox/Quarantine│
             └───────┬──────────────────┬───────────────┬───────┘
                     │                  │               │ local RPC (Unix socket / stdio)
          metadata providers (HTTPS)   │               ▼
                                       │      ┌─────────────────────────────────┐
                                       │      │ sanguine-acquire (optional,     │
                                       │      │ off by default): IRC session,   │
                                       │      │ search, DCC receive, extraction │
                                       │      │ in quarantine; no DB access     │
                                       │      └───────────────┬─────────────────┘
                                       │                      │
                                       │                user-configured IRC network
                                       └────────── public-domain / OPDS / manual sources later
```

**Why not microservices:** the personal dataset is small (see D1 in doc 01), and almost every operation is a short SQLite transaction plus a file write. Splitting these across processes would add network failure modes, deployment work and memory overhead without buying throughput. The modules are still real boundaries — separate Go packages with explicit interfaces and no cross-module table peeking — so that a Blood port or extraction can happen one module at a time. The acquisition helper is the one deliberate process split: it parses attacker-controlled network data and archives, so its crash/exploit blast radius is kept away from the server's database and auth state (research doc 03 §6.1).

**Hard constraints**

- No Redis, message broker, search cluster, Node.js runtime or external database in v1.
- No network call inside a database transaction. Jobs are enqueued transactionally; workers call the network outside it.
- No file bytes in SQLite; no user-controlled path components on disk.
- No CGO in the reference build if the pure-Go SQLite driver meets the measured budgets (see §3.5).
- The API contract (doc 07) and SQLite schema are versioned interfaces. Any future Blood implementation must pass the same `contracts/` suite against the same fixtures.

---

## 2. Modules

| Module | Owns | Main dependencies | External effects |
|---|---|---|---|
| `catalog` | Works, editions, copies, assets metadata, contributors, series, identifiers, genres, tags, collections, merge logic | DB | none (pure domain logic) |
| `search` | FTS index maintenance, query parsing, facets, list/sort queries | DB (FTS5) | none |
| `metadata` | Provider clients, normalization, claim storage, ranking/resolution, field locks, cover candidates | catalog, jobs | `Net`, `Clock` |
| `ingest` | Upload sessions, inbox watcher, sniffing, hashing, EPUB/PDF parsing, DRM detection, **canonical coordinate model** (`epub_text_v1` text model / page counts), staged imports, approval | assets, metadata, catalog, jobs | `Fs`, `Clock` |
| `assets` | Blob store read/write/GC, hash verification, image variants, download/range handling | blob dir | `Fs` |
| `auth` | Setup, users, password hashing, pairing codes, device tokens, sessions, rate limits | DB | `Clock`, crypto RNG |
| `reading` | Explicit reading state, per-device positions, evidence/mask application, read-set segments, HLC/op-key validation, annotations with per-field merge + conflict copies, collections, sessions, derived progress | DB | none |
| `sync` | Per-user ops log, idempotent push, cursor pull, snapshots/compaction, log epoch, catalog change log, push/pull builders | DB, reading, catalog | none |
| `acquisition` | Server-side orchestration of the optional helper: config, search/request state, job dispatch, rate limits, receive quarantined output, hand-off to ingest. **The helper process** (`sanguine acquire-worker`) owns the IRC session, DCC receive and archive extraction; it has no DB access. | jobs, ingest helper RPC | server: none; helper: `Net`, `Fs`, `Tasks`, `Clock` |
| `jobs` | Durable queue: enqueue, claim, retry/backoff, leases, progress, cancel | DB | `Clock` |
| `httpapi` | Routing, auth middleware, JSON, ETags, errors, size limits, compression | all services | none |
| `admin` | Server-rendered admin pages, templates, CSRF, static assets | services | none |
| `config` | File/env/flags, validation, secrets file permissions | none | `Fs` |

**Dependency rule:** `catalog`, `reading` core interval logic, search query building, metadata ranking and locator validation are pure functions over inputs (no DB, clock, network). Everything else composes them. This keeps the part most worth porting to Blood small and testable, and it mirrors Blood's typed-effect idea: a pure ranking function cannot accidentally perform I/O.

### 2.1 Effect labels for a future Blood port

For planning only (Blood's stdlib is not public yet), the module inventory maps cleanly onto capability labels:

| Work | Needs |
|---|---|
| Interval union, coverage math, HLC comparison, metadata ranking, genre-cycle checks, merge planning | pure (no effects) except `Arena` allocation |
| SQLite repositories, blob read/write, cover cache, backup | `Fs` (through a storage interface; see §3.4) |
| Provider HTTP, IRC/DCC, cover download, remote update check (none in v1) | `Net` |
| Scheduler, parallel provider lookup, IRC download + extraction, backup | `Tasks` |
| Timestamps, retry jitter, HLC generation | `Clock` |

This table becomes the port's checklist: any module whose signature would need `Net` but is in the pure list is a design smell.

---

## 3. Language strategy: Go reference now, Blood where and when it is ready

The full evidence is in [05-blood-readiness](../research/05-blood-readiness.md). The architecture does not depend on the answer to "when does the compiler ship?", because the contract, schema and conformance suite are language-neutral.

### 3.1 Recommendation

1. **Build v1 as a Go reference implementation.** Go gives a single static binary, stdlib HTTP/TLS, goroutines for IRC/DCC and parallel provider fetches, mature ZIP/XML/image/PDF tooling, easy cross-compilation, and a pure-Go SQLite driver (no CGO). It is boring in exactly the way a book server should be. OpenBooks itself is Go, so its IRC/DCC lessons transfer.
2. **Do not write product code in Blood before the gates in §3.4 pass.** Designing against an unreleased compiler is speculation; keeping the design language-neutral is not.
3. **Port in vertical slices once Blood is real, starting with offline helpers.** Candidate order:
   - **B1 — offline helpers and pure core** (ISBN-10/13 validation and normalization, coverage/interval algebra, HLC, metadata normalization/ranking, catalogue export/import) as native CLI commands or a WASM helper, exercised by the same fixture suite. No network, no database, no FFI; this is the timeboxed Stage 1 spike from research doc 05.
   - **B2 — sandboxed sidecars** (metadata fetch/merge worker, EPUB/ZIP metadata extraction, thumbnails) running as separate processes behind a narrow JSON/stdin or loopback protocol. They can crash without taking the API down; restart is cheap.
   - **B3 — non-DCC acquisition parsing and search indexing**, still behind the module interface and away from TLS/auth.
   - **B4 — the edge and storage last:** HTTP/TLS, authentication/password hashing, the IRC + DCC listener and SQLite ownership. These are both the riskiest to rewrite and the parts where Blood's public evidence is thinnest.
4. **One writer at a time; no dual writes.** During a port, a module is either Go or Blood, never both writing the same tables. SQLite remains the compatibility boundary; Blood components use the same schema (directly if the SQLite binding story is production-grade, otherwise through a storage sidecar interface).

### 3.2 What is actually true about Blood today (2026-12-22)

- **No public compiler or standard library.** `anomalyco/blood` holds README, LICENSE and SECURITY only (created 2026-12-12, last push 2026-12-13, no releases or tags). The website has said "compiler and docs next week" since launch; that week has passed with no new date. Five CLI tools (bgrep, bfd, bdu, bjq, bawk) are downloadable; they are useful as developer tools, not as a platform.
- **Blood is real inside anomalyco, but through private packages.** Crypt 0.2.0+ is rebuilt in Blood (pinned compiler 0.0.4) and Psychoscript targets 0.0.18 from `anomalyco/blood-private`. Crypt's HTTP/WebSocket server, SQLite/FTS5 store and TLS mail stack use unpublished SDK packages (`pkg/http`, `pkg/sqlite`, `pkg/tls`) and C libraries (libsqlite3, OpenSSL). `std.crypto` is labelled pre-alpha and unaudited in Psychoscript's source; no password KDF was found.
- **Consequences for Sanguine:** Blood can plausibly do this server's job one day — typed effects (`Fs`, `Net`, `Tasks`, `Clock`), channels/tasks and C FFI are visible in public code — but a public server cannot be built on private packages, an unreleased compiler and unaudited crypto today. Exact evidence and links are in [research doc 05](../research/05-blood-readiness.md).

### 3.3 Why not Rust, or immediate Blood-only?

- Rust would also produce a fast single binary, but it adds borrow-checker friction and longer compile times for a project whose final systems language is already chosen; Go gets to a correct v1 faster and the code is intentionally disposable at the module boundary.
- Waiting for Blood-only would trade a working library for an unknown release date. The user's intent — "use Blood when it gets released" — is preserved by the gated migration path, not by blocking the product.
- This decision is **provisional until the user chooses** (product doc Q4). It appears in `docs/decisions.md` as ADR-005.

### 3.4 Adoption gates (all must pass before crossing each stage)

These mirror the gates in [research doc 05 §4](../research/05-blood-readiness.md); the research doc carries the full evidence and dates.

| Gate | Passing condition |
|---|---|
| G1 Public compiler | Official source release and tags on `anomalyco/blood` (not a private repo), MIT license, native Linux x86_64/arm64 toolchain from an official channel, reproducible build. |
| G2 Docs + versioning | Public language reference (refinements, effects, ownership, FFI/concurrency) and stdlib API docs; explicit breaking-change policy; ≥ 2 documented official releases. |
| G3 Data | Public `sqlite` package or documented FFI recipe with FTS5, WAL, transactions, migrations and tests; linking `libsqlite3` accepted. |
| G4 Network + security | Public HTTP server/client and TLS 1.2+ with system trust and a named TLS implementation; security policy with advisory history; auth-grade crypto no longer "pre-alpha and unaudited" (including a password KDF or a documented FFI route for Argon2id). |
| G5 Packages | Public registry or pinned, checksummed package sources; dependencies resolve without private repos; licence metadata. |
| G6 Operations | Linux CI builds, debugger/profiler diagnostics, container/systemd packaging, structured logging story. |
| G7 Ecosystem + proof | Public libraries or accepted plan for password KDF, EPUB/ZIP/XML, HTML sanitising, PDF metadata and images; at least one external production service and accurate docs. |

**Stage exit conditions**

- **Stage 1 (B1 spike, ≤ 2 engineer-weeks):** G1 + G2 pass. If the spike exceeds the timebox or core stdlib gaps appear, abandon porting.
- **Stage 2 (B2 sidecars):** G3 + G4 + G5 + G6 pass, at least for offline/non-DCC workers. The host still terminates TLS, authenticates users and owns SQLite.
- **Stage 3 (B3/B4):** G7 passes and Blood has had ≥ 6 months of stable public releases; the Blood candidate passes the same contract fixtures and meets the budgets in doc 01 §6.2 without regression. The host binary stays as instant rollback.

**Kill criteria** (from research doc 05 §4):

- No official public compiler, source and Linux toolchain by **2027-06-30** → drop Blood from the server roadmap; re-evaluate yearly only.
- G1/G2 met, but by **2027-12-22** SQLite/TLS/HTTP are still undocumented or auth crypto is still unaudited → keep Blood to offline CLI tools at most.
- Any port needs hand-written TLS, HTTP, SQLite, EPUB or password hashing → freeze Blood as experimental; keep the host.
- A compiler/runtime security advisory without a timely public fix → keep Blood away from untrusted input and the network.

If the gates never pass, the Go implementation remains the product — not a failure, just the fallback. If Blood disappears or changes direction, only ported slices are at risk.

### 3.5 SQLite and driver note

- Driver choice for the reference build: start with the pure-Go SQLite implementation (no CGO, easy cross-compile). If measured p95/busy-handling/RSS fails budgets, switch to a CGO driver — the repository layer is the only code that knows. Decision gate: M1 benchmark on D1, recorded in `docs/measurements/`.
- Required pragmas: `journal_mode=WAL`, `synchronous=NORMAL`, `foreign_keys=ON`, `busy_timeout=5000`, `wal_autocheckpoint=1000`, `mmap_size` left default initially (measure), `temp_store=MEMORY`.
- One writer: a single connection/goroutine (or `database/sql` with a serialized write mutex plus `BEGIN IMMEDIATE`). Readers use a small pool (2–4 connections). Write transactions are kept short (no network, no large parsing inside).
- FTS5 must be compiled into the driver; verify `sqlite_compileoption_used('ENABLE_FTS5')` at startup and fail with a clear message if missing.
- Migrations are numbered SQL files embedded in the binary, applied inside a transaction at startup with a `schema_migrations` table. Downgrade is not supported; backup before upgrade. Any schema change that a Blood component depends on bumps a documented schema version.

---

## 4. Storage design

### 4.1 Directory layout

```text
$SANGUINE_HOME/                     (default: /var/lib/sanguine or ./data)
├── config.toml                     (optional; env/flags override)
├── sanguine.db                     SQLite database (WAL + SHM beside it)
├── blobs/
│   └── sha256/ab/cd/abcdef...      original ebook files, cover masters, thumbnails
├── inbox/                          watched: drop an ebook here → staged import
├── quarantine/                     failed/unsafe downloads awaiting deletion (not served)
├── tmp/                            atomic-write scratch, cleaned at startup
├── backups/                        timestamped backup sets
└── logs/                           optional; prefer stdout/journald
```

Paths inside `blobs/` are derived only from hex SHA-256 values. Original filenames are metadata. `inbox/` is scanned by a debounced watcher plus a periodic sweep (watchers miss events on some filesystems); a file is processed only after its size and mtime are stable for one poll interval.

### 4.2 Schema groups

The full column list is doc 02; the physical schema adds:

- `user`, `device`, `pairing_code`, `session` (web admin cookies; device tokens hashed in `device`).
- `catalog_log(catalog_seq INTEGER PRIMARY KEY AUTOINCREMENT, entity_type TEXT NOT NULL DEFAULT 'work', entity_id TEXT NOT NULL, op TEXT NOT NULL, revision INTEGER, changed_at INTEGER)`; indexes on `(catalog_seq)` and `(entity_id, catalog_seq)`. Every shared catalog mutation appends an upsert (or delete) for its work aggregate in the same transaction. A single `genres_revision` counter covers genre tree changes.
- `sync_op(user_id, seq INTEGER, op_id TEXT, device_id, type, asset_id?, collection_id?, annotation_id?, session_id?, hlc, base_seq, payload_json, server_received_at, PRIMARY KEY(user_id, seq), UNIQUE(user_id, op_id))` — the append-only per-user ops log; `user_sync_counter(user_id PRIMARY KEY, next_seq)` allocated atomically; `sync_snapshot(user_id PRIMARY KEY, snapshot_seq, state_json, daily_stats_json, created_at)` — compacted base state.
- `processed_op(user_id, op_id, type, result, seq, accepted_at, PRIMARY KEY(user_id, op_id))` — durable idempotency retained past log compaction; `op_archive(user_id, seq, op_id, type, payload_json, archived_at)` for audit/export.
- `reading_position(user_id, asset_id, device_id, locator_json, reason, hlc, seq, updated_at)`, `read_evidence(user_id, asset_id, start, end, source, hlc, device_id, op_id, session_id, created_at)`, `read_mask(...)`, `annotation_history`, `annotation_conflict`, `collection_item`. Materialized `read_interval`, `read_segment`, `asset_progress` and `daily_stats` are derived in the same transaction as the op that changes them.
- `job` with partial unique index on `dedupe_key` where `state IN ('queued','running','waiting_retry')`.
- `upload`, `staged_import`, `acquisition_search`, `acquisition_request`, `provider_cache`, `metadata_claim`, `field_lock`, `image`, `reading_session`, `annotation`, `reading_state`, `collection`, `server_meta(log_epoch, genres_revision, ...)`.
- `settings(key, value_json, updated_at)` for server settings; secrets stay in a separate `secrets.toml`/environment or are stored as write-only values in settings with file permissions 0600 (documented choice: secrets file, not DB, so a DB backup does not leak provider keys/IRC credentials).

### 4.3 FTS5 search

- `works_fts` is an external-content FTS5 table over a denormalized `work_search` row: `work_id UNINDEXED, title, subtitle, authors, series, tags, genres, description` with weights (title 10, authors 6, series 3, tags 3, genres 2, description 1) in `bm25()`.
- `authors` is the ordered display string of work-level contributors plus edition-level contributors (so "Le Guin, Ursula K." is findable by "Ursula Le Guin"); `series` includes series names and position labels.
- Normalization: `unicode61 remove_diacritics 2` tokenizer, prefix indexes only if measurements justify their write cost. Query terms are quoted/escaped; prefix `*` only on the last token of a word ≥ 3 chars. ISBN/identifier queries bypass FTS and hit the `identifier` index directly. Empty query is a normal filtered list, not FTS.
- The index is updated from the same service methods that mutate works, within the same transaction (not SQL triggers, which are harder to keep in sync across ports). A consistency check (`INSERT INTO works_fts(works_fts) VALUES('rebuild')`) is available from admin and run in tests; a mismatch is a bug.
- Search filters (genre/tag/collection/status/format/ownership) join against indexed tables after FTS or, for empty queries, use covering indexes; query plans are checked with `EXPLAIN QUERY PLAN` in tests for the core list queries.

### 4.4 Blobs, dedupe and GC

- Write path: stream to `tmp/`, compute SHA-256 while writing, fsync, then atomically rename to `blobs/sha256/xx/yy/<hash>` (create directories first). If the target already exists, verify size/hash and discard the temp file.
- Reading path: check asset state and that the blob exists; stream with `sendfile`/`io.Copy`; range requests seek. If missing, mark asset `missing`, return `404` with a clear code, and surface a server health warning — never silently re-download.
- Reference counting is by query, not a counter: GC collects blobs with no `asset`, no `staged_import` in an active state, no `image`, no active `upload`/incoming reference and older than the grace period (24 h [target]). GC runs as a low-priority job, never concurrently with a backup snapshot without coordination.
- Cover images and thumbnails are in the same blob namespace by SHA-256; `image` rows hold dimensions and source. Provider covers are fetched with explicit size limits (e.g. 10 MiB) and decoded/validated; a bad image is a failed job, never a crash.

### 4.5 Backup and restore

- `sanguine backup` (CLI) or admin action: `VACUUM INTO`/online backup API to a new timestamped `backups/<utc>/sanguine.db`, then copy the blob manifest and hard-link or copy blob files (hard links are fine on one filesystem; copy if `--full`). Write `manifest.json` with schema version, row counts, blob hashes/sizes and manifest SHA-256 of its own contents.
- Restore procedure is a documented CLI command: verify manifest, restore DB, verify every referenced blob exists and hashes match; missing blobs are reported, not hidden. Restore tests run in CI on every schema change.
- Secrets file is not included in the default backup (contains provider/IRC credentials); an encrypted-secrets option can be added later.

---

## 5. Request path and transactions

1. Reverse proxy (if used) terminates TLS and forwards to `127.0.0.1:8080`.
2. Middleware: request ID, panic recovery (no stack in response), body limit, auth (bearer token hash lookup joined to active device + user), rate limit on sensitive routes, `Accept-Encoding` handling.
3. Handler decodes into a typed struct with unknown-field rejection, calls one service method.
4. Service validates domain rules, then executes one transaction: write entity + claims + FTS update + `catalog_log` append (shared) or op-log append + materialized-state update (personal, via sync service) + enqueue any follow-up jobs. On success, response is built from the updated state.
5. Job runner wakes via an in-process channel when jobs are enqueued (no polling latency), with a periodic tick as a safety net.

**Idempotency keys** are stored with the method+path+actor hash, request hash and response body for 24 h [target]; a replay with the same key and same body returns the stored response, a different body returns `409 idempotency_key_reused`.

**Context and timeouts:** request contexts get a server write timeout (e.g. 15 s for JSON, longer for uploads/downloads handled via hijack/streaming); provider calls have per-provider budgets inside jobs, never inside HTTP handlers except the synchronous "lookup now" path, which has an overall 4 s cap [target] and returns partial results rather than failing everything.

---

## 6. Durable jobs

- **States:** `queued → running → succeeded | failed | canceled`, with `running → waiting_retry → queued` on retryable errors. Every transition is persisted.
- **Claiming:** a single dispatcher goroutine selects due jobs ordered by priority then `run_at`, claims a batch under a short write transaction, and hands them to per-kind worker pools (concurrency limits: metadata 4, covers 2, ingest analysis 1–2, acquisition 1, backup/GC 1). This avoids SQLite write contention from many pollers.
- **Leases:** each running job holds a lease (`lease_expires_at`, refreshed by a heartbeat). At startup and every minute, expired running jobs are returned to `queued` (attempt incremented only when the handler started, not for crash loops; include a `lease_lost` guard in handlers via the transaction that finalizes to ensure a stale worker cannot mark success after losing the lease).
- **Retries:** exponential backoff with full jitter (base 30 s, cap 6 h), `max_attempts` per kind; permanent errors (`unsupported_format`, `drm_protected`, `invalid_isbn`, provider 4xx except 429) go straight to `failed`. `Retry-After` is honored.
- **Dedupe keys:** e.g. `enrich:work:<id>` prevents queueing ten enrichments for the same work; a running job is joined, not duplicated.
- **Cancellation:** `cancel_requested` flag checked at safe points and via context cancellation in network/IO loops; partial artifacts cleaned by the handler.
- **Progress:** `progress_json` throttled to one write per second or 1% change.
- **Idempotent handlers:** every job kind is safe to run at least once (upsert claims by unique key, staged imports by upload ID, downloads by request state check). A job that performed its side effect but died before marking success reruns without duplicating a copy or asset.

**Job kinds (v1):** `ingest.analyze`, `metadata.enrich`, `cover.fetch`, `acquisition.search`, `acquisition.download`, `backup.create`, `blob.gc`, `calibre.import`, `reading.compact` (if doc 04 requires it). Long interactive network work is never done inline in a write transaction.

---

## 7. Metadata and ingest pipelines (summary)

Detailed behaviour is in [06-cataloging-acquisition](06-cataloging-and-acquisition.md).

**Metadata lookup (scan or manual):**
`normalize identifiers → check catalog (exact ISBN) → parallel provider queries with per-provider timeout → normalize + dedupe candidates → rank/merge fields with provenance → cache response (TTL) → return candidates with existing matches`.

**Enrichment (background):**
`load work/edition + locks → fetch missing/allowed providers → store claims → resolve unlocked empty fields + flag material conflicts → choose cover candidate if none selected → update FTS → append catalog_log`.

**Ingest:**
`receive bytes (upload complete or inbox stable) → sniff real type + limits → SHA-256 dedupe → store blob → create staged_import → extract embedded metadata + DRM check + build canonical coordinate model (epub_text_v1 text model and manifest, or page count) → provider lookup → propose match → needs_review or auto-approve if eligible → approve creates digital copy + ready asset with coord_space/coord_total/coord_version/manifest → FTS/catalog_log → job ends`. An EPUB whose text model cannot be built fails analysis with `text_model_failed` and never becomes a readable asset (doc 04 §2.3).

EPUB parsing must be hardened against zip bombs, path traversal, XML entity expansion (disable external entities; Go's encoding/xml has no DTD expansion by default), absurd spine sizes and malformed OPF. PDF parsing reads metadata/page count without rendering; JavaScript/embedded files are never executed. DRM (Adobe ADEPT, Kindle, Readium LCP) is detected and rejected with `drm_protected`; Sanguine does not remove DRM.

---

## 8. Security model

**Assumptions:** the server is single-owner or small household, usually reached through a reverse proxy on a private network or VPN. It may be exposed to the internet; design as if it is.

| Area | Controls |
|---|---|
| Passwords | Argon2id, per-password salt, tuned memory/time; constant-time compare; no password in logs. |
| Device tokens | 256-bit CSPRNG, prefix + hash stored (Argon2id or SHA-256 + server-side pepper; tokens are high-entropy so SHA-256 is acceptable, Argon2id is defense in depth), revocable; last-used timestamp updated lazily. |
| Pairing | Single-use code, ≤ 10 min TTL, hashed, rate-limited by IP and user, invalidated on use or new code. |
| Admin web | HttpOnly, Secure, SameSite=Lax/Strict session cookie; CSRF token on state-changing forms; CSP `default-src 'self'`; no inline scripts unless nonce'd; login reuses rate limits. |
| Uploads | Size limits, streaming hash, type sniffing (magic + structure), never execute, stored outside web root, served only through authorized handler with `Content-Disposition: attachment` for originals; EPUB/PDF active content not rendered by server. |
| Archives | Zip path traversal rejected, entry count/size/compression ratio limits, extraction only of allowlisted ebook formats into a fresh temp dir, no symlinks/hardlinks. |
| IRC/DCC | Disabled by default; explicit user config for network, channel, search bot, nick and rate limits (no hardcoded upstream); honest client version, never impersonating an allow-listed client; no searches without a user request; ≥ 10 s between searches by default. The helper runs as a separate process with no DB/API-token access, only a per-spawn RPC token and its `quarantine/` work directory. DCC offers: only from channel nicks marked as servers/allow-listed, only public routable addresses (reject loopback/private/link-local/multicast/reserved), only on allowed non-privileged ports, size cap, connect/read deadlines, cancel support; never trust the DCC filename for paths. Partial files stay in quarantine. |
| SSRF | Provider base URLs and cover image hosts are fixed per provider adapter, never taken from a book record or user-supplied URL. Redirects limited and re-validated. |
| Files/paths | No user-controlled path components; filenames sanitized for display; SQLite is the only metadata store. |
| Secrets | Separate secrets file with 0600, excluded from default backups and logs; env override supported. |
| Transport | TLS via reverse proxy; optional built-in self-signed mode for LAN with clear warning; pairing QR carries cert fingerprint. |
| Rate limiting | Token bucket per device/IP for general API, stricter for auth, scans, uploads and acquisition. |
| Logging | Structured, request IDs, secrets/tokens/passwords redacted; no request bodies by default. |
| Dependencies | Minimal, pinned; `go vet`, staticcheck, govulncheck in CI; release builds from a clean tagged tree. |

---

## 9. Operations and observability

- **Process model:** `sanguine serve` (server + scheduler + workers), `sanguine backup`, `sanguine restore`, `sanguine check` (DB integrity, blob audit, FTS consistency), `sanguine admin create` or web-first-run. One process for normal operation.
- **Health:** `/api/v1/healthz` liveness; `/api/v1/admin/status` readiness with DB, disk, queue lag, missing blobs, last backup, IRC connection, provider status. Warnings (disk < 10%, missing blob, repeated job failures) are visible in the admin home.
- **Logs:** `log/slog` JSON to stdout, level configurable; job failures include job id/kind/attempt, never credentials. Access log optional, with redaction and rotation left to systemd/journald/Docker.
- **Metrics:** not in v1; an optional Prometheus text endpoint can be added later from the same counters. Status page and logs are enough for a personal server.
- **Deployment:** one binary (multi-call: `sanguine serve`, `sanguine acquire-worker` internal, `sanguine backup|restore|check`) with systemd unit (hardened flags) or Dockerfile; optional helper is spawned by the server only when acquisition is enabled. Documented Caddy/nginx reverse-proxy example for TLS; data volume at `/var/lib/sanguine`; healthcheck hits `/api/v1/healthz`. No auto-update in v1.
- **Upgrade:** stop or rolling single-process restart; migrations at startup inside a transaction; backup before migrating recommended and enforced for major schema versions; `/admin/status` shows schema version and server version.

---

## 10. Testing strategy

| Layer | What is tested | How |
|---|---|---|
| Pure domain | Interval union, coverage metrics, HLC ordering, ISBN checks, genre acyclicity, ranking, merge planning | Table-driven unit tests + property tests (random interval sequences, random jump patterns, invariants I1–I12) |
| Repositories | Schema constraints, transactions atomic with catalog_log/op-log/jobs, read-set materialization, FTS consistency, migrations | Integration tests on temp SQLite files, no mocks |
| Sync | Idempotent push, cursor pagination, concurrent devices, offline divergence, rejection paths, compaction | Randomized two/three-device simulation against the real service layer; invariant checks every step |
| API contract | Docs 04/07 wire shapes, status codes, errors, auth, ETags/ranges | `contracts/` JSON fixtures replayed against the server; also usable against a Blood port |
| Providers | Normalizers, merge decisions, rate-limit/backoff, malformed payloads | Recorded fixtures + optional live smoke tests behind a build tag |
| Ingest/security | Malicious zips, path traversal, oversized metadata, DRM stubs, MIME confusion, fuzz EPUB/PDF headers | Corpus tests + Go fuzzing for parsers |
| Jobs | Crash/lease expiry, retry/backoff, dedupe, cancellation, at-least-once side effects | Fault-injecting clock and worker kill tests |
| Performance | Budgets in doc 01 §6.2 on D1/D2 | `docs/measurements/` with Go benchmarks + end-to-end harness; no unlabelled numbers in docs |
| Backup/restore | Snapshot consistency, missing/corrupt blob detection, full restore equivalence | CI test: populate → backup → wipe → restore → compare |
| Android integration | Pairing, scan batch, upload resume, sync pull/push, asset range download | Instrumented tests against a test server or fixture server |

---

## 11. Key risks and mitigations

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Blood compiler slips or changes direction | High (unreleased as of 2026-12-22) | Low if gated | Go reference; language-neutral contracts; adoption gates G1–G7; kill date 2027-06-30; no early port. |
| IRC Highway/network changes or blocks the bot | Medium | Acquisition unusable | Module isolated behind API; manual upload always works; clear errors; configurable network/channel/bot; respect rate limits. |
| DCC impossible behind NAT/CGNAT | Medium | Downloads fail | Document port-forwarding/NAT limits; surface actionable connection errors; keep server deployment LAN-first; consider server-side DCC port range config. |
| JS bridge visible-range extraction / server-JS text-model parity | Medium | Core tracking at risk | S1 spike (M2) on 10-book corpus with golden vectors; fallbacks: fix bridge, switch EPUB view to Foliate-js (MIT) with the same server model/protocol, or ship a labelled degraded mode only with explicit user acceptance. |
| EPUB text-model parser differences (hidden text, malformed XHTML, ruby/footnotes) | Medium | Coverage gaps or percentage caps | Server tolerance tests + JS parity corpus; weight mismatch disables evidence with a clear diagnostic; explicit finished remains authoritative; hidden-text limitation documented in UI. |
| IRC Highway refuses a non-OpenBooks client or changes format | Medium | Acquisition unavailable | Establish acceptance with upstream before shipping; honest client id; module optional; manual/OPDS/public-domain sources remain; no impersonation. |
| SQLite driver (pure Go) slower than budget | Low–Medium | Perf budget miss | Benchmark in M1; driver boundary allows CGO SQLite swap without domain changes. |
| EPUB parser differential server vs client | Medium | Coverage offsets drift | Server-pinned normalization (`coord_version`), per-spine manifest, reject mismatches, migrate rather than guess (doc 04). |
| Scope creep into a Calibre replacement | Medium | v1 slips | Non-goals in doc 01; roadmap gates; no conversion/OCR/audiobooks in v1. |
| Metadata provider terms/limits change | High over time | Enrichment degraded | Pluggable adapters, caching with TTL, no hard dependency for core flows, user-configured keys. |

---

## 12. Related decisions

ADRs live in [`docs/decisions.md`](../decisions.md): modular monolith + SQLite + blobs (ADR-004), Go reference with gated Blood migration (ADR-005), one-writer SQLite and durable in-process jobs (ADR-004), language-neutral contract tests. Reading/sync and ingest decisions are in their own docs.