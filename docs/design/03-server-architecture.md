# 03 — Server architecture (Rust workspace)

**Status:** working draft · 2026-12-22  
**Depends on:** [01-product](01-product.md), [02-domain-model](02-domain-model.md), [07-api-contract](07-api-contract.md).  
**Research input:** [05-blood-readiness](../research/05-blood-readiness.md), [07-blood-v0.0.19-release](../research/07-blood-v0.0.19-release.md), [03-acquisition-and-metadata](../research/03-acquisition-and-metadata.md), [06-rune-platform](../research/06-rune-platform.md).

---

## 1. Shape

A **Rust workspace** produces the server, the shared core, the Rune web admin and the Rune Android app from one repository. The server is a modular monolith: one main process (the `sanguine` multi-call binary), SQLite + a content-addressed blob store, a static Rune Web admin bundle served at `/admin`, and an in-process durable job queue. The only optional second process is the **acquisition helper** (`sanguine acquire-worker`), which owns IRC/DCC and archive extraction when that module is enabled.

```text
 Rune Android app (Rust cdylib + thin Kotlin host) ──HTTPS──┐
 Rune Web admin (wasm32 bundle, same-origin at /admin) ─────┤  reverse proxy (TLS, optional but recommended)
                                                            ▼
                                      ┌────────────────────────────────────────────┐
                                      │ sanguine server (Rust, tokio + axum)       │
                                      │  /api/v1 · /admin (embedded Rune Web)      │
                                      │  Catalog · Metadata · Ingest · Search      │
                                      │  Reading & Sync · Jobs · Assets · Auth     │
                                      │  SQLite (WAL + FTS5)   blob store          │
                                      └───────┬───────────────────────┬────────────┘
                                              │ HTTPS                 │ local RPC, off by default
                                   metadata providers          ┌────▼──────────────────────────┐
                                   (Open Library, Google       │ sanguine acquire-worker       │
                                    Books, Hardcover, …)       │ IRC + DCC + safe extraction   │
                                                               │ no DB/API-token access        │
                                                               └───────────────────────────────┘
```

**Why the workspace is shaped this way**

- One language and type system for server, domain logic, API DTOs, sync, text model, reader layout, shared UI components and both UIs. Pure crates (`sanguine-core`, `sanguine-text`, interval algebra, HLC, reader layout math) compile for both native Android and server targets, and are the easiest pieces to port to Blood later.
- The owner directed **Rust + Rune** for the reference implementation (2026-12-22): Rust's ownership/value semantics, explicit error handling and native binaries are closer to Blood than Go, and Rune is Anomaly's own Rust UI framework covering Android and the web (research 06).
- Rune is pre-release; it is pinned to a `dev` revision and isolated behind `sanguine-ui`/entry crates so a Rune bump never touches server or domain crates.

**Hard constraints**

- No Redis, message broker, search cluster, Node.js runtime, external database or webview UI in v1.
- No network call inside a database transaction. Jobs are enqueued transactionally; workers call the network outside it.
- No file bytes in SQLite; no user-controlled path components on disk.
- No file I/O, SQLite, or network on the Rune frame thread; work goes through `Latest`/Rust tasks and lands state in `poll`/callbacks.
- The server and pure crates keep `#![forbid(unsafe_code)]` wherever practical (the bundled SQLite C library builds behind `rusqlite`'s audited boundary). 
- The API contract (doc 07) and SQLite schema are versioned interfaces. Any future Blood implementation must pass the same `contracts/` suite against the same fixtures.

---

## 2. Workspace layout

```text
sanguine/
├── Cargo.toml                     workspace; pinned toolchain; one Rune git rev for all Rune lines
├── rust-toolchain.toml
├── crates/
│   ├── sanguine-core/             pure: IDs, validation, HLC/op keys, interval/mask algebra, coverage math, locators
│   ├── sanguine-text/             epub_text_v1 normalization, spine manifest, hashing (shared server + reader)
│   ├── sanguine-api/              wire DTOs, error codes, sync op types, OpenAPI generation, client traits
│   ├── sanguine-store/            SQLite migrations/repositories, blob store, durable jobs
│   ├── sanguine-metadata/         provider adapters, normalization, claims/ranking, cover selection
│   ├── sanguine-ingest/           upload/inbox analysis, EPUB/PDF parsing, archive safety, DRM detection, staging
│   ├── sanguine-acquire/          optional IRC/DCC helper protocol + worker implementation
│   ├── sanguine-reader/           Rune-native EPUB flow tree/layout/pagination, selection/highlight geometry, PDF rasterizer trait, page cache
│   ├── sanguine-ui/               shared Rune theme, components, formatting, app/admin views
│   ├── sanguine-server/           axum HTTP API, services, jobs, auth, admin static hosting, CLI (`serve`, `backup`, `restore`, `check`, `acquire-worker`)
│   ├── sanguine-web/              wasm32 Rune Web admin entry (login, imports, duplicates, metadata, genres, devices, jobs, acquisition config)
│   └── sanguine-android/          cdylib Rune Android app entry (`rune::android_main!`) + JNI platform bridge declarations
├── android/                       thin Kotlin host: Rune's RuneActivity/RuneView + Sanguine ScannerActivity / IntentBridge / optional PdfRendererBridge
├── web/                           custom index/fallback/_headers for the Rune Web build; generated wasm output is not committed unless needed
├── contracts/                     API fixtures, reading golden vectors, provider/ingest fixtures
└── docs/
```

Dependency rule: `sanguine-core` and `sanguine-text` depend on no I/O/runtime crates. `sanguine-api` depends only on serde-like data types. Server services depend on core/store; UI crates depend on core/api/reader but never on server internals. `sanguine-android` and `sanguine-web` are the only crates with target-specific entry points; `sanguine-ui` holds views shared by both (server stats/jobs/import review reuse), with role/feature gates for admin-only actions.

### 2.1 Reference stack (pin exact versions in M1)

| Layer | Starter choice | Why / notes |
|---|---|---|
| Async runtime + HTTP | `tokio`, `axum`, `tower`/`tower-http` | Mature, small, explicit extractors/middleware; compression, limits, tracing layers. No framework runtime magic. |
| SQLite | `rusqlite` with bundled SQLite + FTS5 | One writer thread + small read pool; explicit control of WAL/pragmas/transactions; FFI boundary isolated in `sanguine-store`; verify FTS5 compile option at startup. Evaluate `sqlx` only if it clearly wins the M1 benchmark. |
| Serialization / validation | `serde`, `serde_json`; typed constructors/validators in core | One DTO source in `sanguine-api` shared by server, Android and web API client. |
| HTTP client | `reqwest` with `rustls` (native targets); `web_sys` fetch on wasm | No OpenSSL system dependency on the server/Android; browser fetch for web admin. |
| TLS server | Reverse proxy (Caddy/nginx) recommended; optional built-in `rustls` mode | Never hand-rolled TLS; pairing QR carries cert fingerprint. |
| Auth/crypto | `argon2`, `rand`/`getrandom`, `sha2`, `hmac`/`subtle` constant-time compares | RustCrypto pure-Rust crates; password hashing Argon2id; tokens via CSPRNG. |
| IDs/time | `uuid` v7, `time` or `jiff` | UUIDv7; explicit UTC/local-time handling. |
| Parsing | `zip`, `quick-xml`/`roxmltree`, `html5ever`/`scraper`, `lightningcss`/`cssparser`, `image` (or Rune's image stack where appropriate), PDF parser chosen in M1 | Hardened, size-limited; no HTML/JS execution. |
| CLI/config/logging | `clap`, `toml` + env, `tracing`/`tracing-subscriber` | `sanguine` commands: `serve`, `acquire-worker`, `backup`, `restore`, `check`; structured logs. |
| Errors | `thiserror` in libraries, `anyhow` only at binary edges | Stable error codes in `sanguine-api`; internal context in logs. |
| Testing | built-in tests, `proptest`, `insta`/golden fixtures, `cargo-fuzz`, `criterion` (or `divan`) | Property tests for intervals/masks/sync; fuzz parsers; D1 benchmarks. |
| UI | **Rune** (pinned git `dev` rev) + `rune-kit` components; `rune-text`/`rune-image` for reader | Android + web from shared Rust views; see research 06. |

Versions are not guessed here; M1 records the toolchain, crates and Rune rev in `Cargo.lock` and `docs/versions.md`.

---

## 3. Language strategy: Rust now, Rune for UI, Blood port gated

The full Blood evidence is in [05-blood-readiness](../research/05-blood-readiness.md). The owner's direction (2026-12-22) settles the reference language: **Rust**. This supersedes the earlier Go proposal.

### 3.1 Why Rust + Rune is the chosen reference

- **Blood portability.** Rust's ownership/value semantics, algebraic data types, explicit error handling, no GC and native compilation align with Blood's stated model (`needs`/`fails`, value semantics, zero `unsafe`). Blood's own internal apps (Crypt, Psychoscript) are built with Rust-like native toolchains and C FFI. Pure Rust crates are the natural first Blood ports.
- **One stack across server, web and app.** Shared DTOs, validation, interval/HLC math, text model, reader layout and UI components reduce duplicated behaviour and make drift between clients and server less likely.
- **Rune-native reader strengthens truthfulness.** Because the app lays out EPUB itself, visible canonical ranges and highlight anchors come from our own layout (doc 04 §2.2), not from a third-party webview or synthetic position scheme.
- **Costs accepted:** slower iteration than Go in some areas, Rust compile times, and building a text-centric EPUB renderer/PDF page layer that Readium would otherwise supply. These are offset by shared crates and by keeping the reader scope narrow in v1 (doc 05 §6).

### 3.2 What stays Rune/Rust even when Blood lands

- Rune is a Rust UI framework; Blood has no public Android/web UI stack and no Rune port. The UI layer (`sanguine-ui`, `sanguine-web`, `sanguine-android`) remains Rust + Rune.
- The Blood port targets the **server and shared pure crates** first: `sanguine-core`, `sanguine-text`, range algebra, HLC/op rules, ISBN/catalogue transforms, then workers, then the HTTP/auth/SQLite edge.
- The SQLite schema, blob formats, API contract, error codes and golden vectors stay fixed across implementations. No dual writes.

### 3.3 Blood status after v0.0.19 (2026-12-22)

- **Released.** `anomalyco/blood` published public source and its first tagged release, **v0.0.19** (2026-12-22T20:38:16Z, tag commit `2d107f1`, MIT), with prebuilt Linux x86-64/arm64 and macOS arm64 archives. We verified the Linux x86-64 archive's SHA-256, ran the compiler, built a native hello binary, fetched pinned packages, and passed a pure-Blood SQLite/FTS5 probe and a `@derive(http.Api)` loopback probe. Evidence: [research 07](../research/07-blood-v0.0.19-release.md).
- **What exists now:** self-hosting compiler + std (3.66M lines of Blood in the repo), incremental checks/tests, typed effects, ownership checking with known gaps, refinement types, property tests/model checking, docs/guides/skill; 87 first-party packages including **`bsqlite`/`sql.sqlite`** (SQLite 3 reader/writer, WAL, transactions, external-content FTS5, typed SQL), **`pkg/http`** (HTTP/1.1+2 client/server, routing, cookies, SSE, typed derive), **`std.crypto.Argon2`** (RFC 9106), `pkg/tls` (TLS 1.3), `pkg/zip`, `pkg/xml`, `pkg/pdf`, `pkg/image`, and **`pkg/ui`** for desktop, iOS, Android and web.
- **What is still not production-grade:** early pre-alpha with no backward compatibility before 1.0; ownership checker "still accepts some unsafe programs"; `std.crypto`/TLS unaudited (vendor says do not use in production; terminate TLS in front with Caddy/nginx/HAProxy or link an audited native library); Argon2 outside constant-time checks; archives built by private CI and not byte-reproducible; only one public release; `pkg/ui.android` needs manual C23 NDK/Vulkan host compilation and is not a turnkey Android app story.
- **Consequences for Sanguine:** Blood is now testable for the pure-core and server-slice spikes, but the production reference remains **Rust + Rune**. Do not put Blood on the network edge or in auth/storage production paths until the production gates below pass. Full assessment: research 07.

### 3.4 Adoption gates and current status

Mirrors research 05 §4; status evaluated against v0.0.19 in research 07 §6.

| Gate | Passing condition | Status at v0.0.19 |
|---|---|---|
| G1 Public compiler | Official source release and tags on `anomalyco/blood`, MIT, native Linux x86_64/arm64 toolchain from an official channel, reproducible build. | **Pass with caveat** — source/tag/archives exist and run; builds are private-CI and not byte-reproducible. |
| G2 Docs + versioning | Public language reference (refinements, effects, ownership, FFI/concurrency) and stdlib API docs; explicit breaking-change policy; ≥ 2 documented official releases. | **Partial** — strong docs/guides/API sigs; one public release; explicit no-backcompat-before-1.0 policy. |
| G3 Data | Public SQLite package with FTS5, WAL, transactions, migrations and tests. | **Pass with limits** — `bsqlite`/`sql.sqlite` (WAL, savepoints, FTS5 external-content `unicode61`, ACID oracle, 99 test modules); SQL subset limits (no recursive CTE, right/full/natural joins, GLOB/REGEXP/MATCH, custom collations, other virtual tables, UTF-16, general correlated subqueries, virtual columns); test our schema/queries/perf. |
| G4 Network + security | HTTP server/client; TLS 1.2+ with system trust and named implementation; security policy with advisory history; auth-grade crypto no longer pre-alpha/unaudited (including a password KDF or audited FFI route). | **Partial** — `pkg/http` present and usable behind a reverse proxy; Argon2 exists but crypto/TLS are unaudited and TLS lacks revocation checks/TLS 1.2. Production needs reverse-proxy TLS + an accepted Argon2 posture or audited FFI KDF. |
| G5 Packages | Pinned, checksummed package sources; dependencies resolve without private repos; licence metadata. | **Pass** — monorepo packages + Git deps with `package.lock` commit/BLAKE3 pins and capability grants; verified `blood pkg lock`/fetch. No central registry (by design). |
| G6 Operations | Linux CI builds, debugger/profiler diagnostics, container/systemd packaging, structured logging story. | **Partial** — full CLI (check/test/build/run/lint/profile/bench/LSP/daemon), precompiled std-store, SHA-256 archives; private-CI non-reproducible builds, pre-alpha bug/security cadence, one release. |
| G7 Ecosystem + proof | Public libraries or accepted plan for password KDF, EPUB/ZIP/XML, HTML sanitising, PDF metadata and images; at least one external production service and accurate docs. | **Emerging** — huge first-party corpus (24 apps, 87 packages), PDF page count/text, ZIP/XML/image packages; no external production service proof yet, no HTML5/XHTML tree parser package (pkg/xml is a tokenizer), PDF rasterization not covered. |

**Port stages**

- **B1 — pure core (unblocked now; timeboxed ≤ 2 engineer-weeks):** port one or more of `sanguine-text` normalization/manifest, `sanguine-core` interval/mask algebra + HLC, ISBN/catalogue transforms into Blood, compiled native and/or WASM, checked against the same `contracts/` fixtures. No network, no DB, no FFI. If the timebox is missed or core stdlib/ownership-checker friction is high, abandon porting for now and keep Rust.
- **B1.5 — optional server-slice spike (not production):** `bsqlite`/`sql.sqlite` schema subset + FTS5 index/triggers, `pkg/http` JSON endpoints, `std.crypto.Argon2` + `std.SecureMap`, behind Caddy; benchmark and compatibility-test against our schema/API (research 07 §7.3).
- **B2 — sandboxed workers (after G3–G6 production conditions):** metadata fetch/merge worker, EPUB analysis worker or acquisition search parsing behind JSON/stdio/RPC. Rust host still owns HTTP/TLS, auth, SQLite and the catalog.
- **B3 — deeper extraction/analysis**, still behind the host or a sidecar.
- **B4 — edge and storage last:** HTTP/TLS, Argon2id auth, IRC/DCC listener, SQLite ownership. Only after G7 and ≥ 6 months of stable public releases with production conditions met, with the Rust host as instant rollback.

**Production conditions and review points**

- **Security:** audited or FFI-backed KDF (e.g. libsodium/argon2), TLS terminated by the reverse proxy (in-process Blood TLS stays off), clarity on ownership-checker soundness and a security-fix record.
- **Stability:** several 0.x releases with a documented cadence; our schema/tests pass across at least two releases.
- **Data proof:** Sanguine's schema + FTS5 queries + ACID/recovery/WAL-reader benchmark pass on `bsqlite`.
- **Supply chain:** reproducible Linux builds or an accepted provenance policy.
- **UI:** keep Rune/Rust for the reference app/web; a Blood UI port (pkg/ui Android/web) is a separate future spike, not part of the server port.
- **Review points:** production-readiness review by **2027-06-30** — if the conditions above are not met, drop Blood from the production roadmap and keep it as an optional experiment/tooling. A second review by **2027-12-22** checks crypto/TLS audit status, ownership-checker fixes, bsqlite FTS5/SQL coverage and pkg/ui Android packaging.
- A compiler/runtime security advisory without a timely public fix keeps Blood away from untrusted input and the network.

If the production conditions never pass, the Rust implementation remains the product. Ported pure-logic slices are low-risk either way; the UI stays Rune.
### 3.5 Rune pin policy

- All Rune lines in the workspace use one git URL and one `rev` (e.g. a pinned 2026-12 dev commit; the exact rev is chosen in M2 and recorded in `docs/versions.md`). No floating branches.
- Bumps are dedicated commits: update rev(s), run `cargo check`/tests, Android APK build, Rune Web `--dual-gpu` build, headless UI snapshot re-baseline, and the reading golden suite; record results in the bump commit. When a Rune bump is blocked by an upstream bug, pin back and file an issue upstream rather than vendoring a fork silently.
- Rune's Android and web host code used by Sanguine is pinned alongside the Rune rev; local Kotlin extensions live under `android/` and are reviewed on every bump.
- The web admin build uses Rune's dual WebGPU/WebGL2 output; the server embeds the release bundle (hashed assets) and serves a no-script fallback page for unsupported browsers.

---

## 4. Storage design

### 4.1 Directory layout

```text
$SANGUINE_HOME/                     (default: /var/lib/sanguine or ./data)
├── config.toml                     (optional; env/flags override)
├── secrets.toml                    (0600; provider keys, IRC credentials; excluded from backups)
├── sanguine.db                     SQLite database (WAL + SHM beside it)
├── blobs/
│   └── sha256/ab/cd/abcdef...      original ebook files, cover masters, thumbnails
├── inbox/                          watched: drop an ebook here → staged import
├── quarantine/                     failed/unsafe downloads awaiting deletion (not served)
├── tmp/                            atomic-write scratch, cleaned at startup
├── backups/                        timestamped backup sets
└── logs/                           optional; prefer stdout/journald
```

Paths inside `blobs/` are derived only from hex SHA-256 values. Original filenames are metadata. `inbox/` is scanned by a debounced watcher plus a periodic sweep; a file is processed only after its size and mtime are stable for one poll interval.

### 4.2 Schema groups

The full column list is doc 02; the physical schema adds:

- `user`, `device`, `pairing_code`, `web_session` (opaque session id hash, user, CSRF token hash, expiry, last_seen), `rate_limit_bucket`.
- `catalog_log(catalog_seq INTEGER PRIMARY KEY AUTOINCREMENT, entity_type TEXT NOT NULL DEFAULT 'work', entity_id TEXT NOT NULL, op TEXT NOT NULL, revision INTEGER, changed_at INTEGER)`; indexes on `(catalog_seq)` and `(entity_id, catalog_seq)`. Genre tree changes bump `genres_revision`.
- `sync_op(user_id, seq INTEGER, op_id TEXT, device_id, type, asset_id?, collection_id?, annotation_id?, session_id?, hlc, base_seq, payload_json, server_received_at, PRIMARY KEY(user_id, seq), UNIQUE(user_id, op_id))` — append-only per-user ops log; `user_sync_counter(user_id PRIMARY KEY, next_seq)`; `sync_snapshot(user_id PRIMARY KEY, snapshot_seq, state_json, daily_stats_json, created_at)`.
- `processed_op(user_id, op_id, type, result, seq, accepted_at, PRIMARY KEY(user_id, op_id))`; `op_archive(user_id, seq, op_id, type, payload_json, archived_at)`.
- `reading_position(user_id, asset_id, device_id, locator_json, reason, hlc, seq, updated_at)`, `read_evidence(user_id, asset_id, start, end, source, hlc, device_id, op_id, session_id, created_at)`, `read_mask(...)`, `annotation_history`, `annotation_conflict`, `collection_item`; materialized `read_interval`, `read_segment`, `asset_progress`, `daily_stats`.
- `job` with partial unique index on `dedupe_key` where `state IN ('queued','running','waiting_retry')`.
- `upload`, `staged_import`, `acquisition_search`, `acquisition_request`, `provider_cache`, `metadata_claim`, `field_lock`, `image`, `reading_session`, `annotation`, `reading_state`, `collection`, `server_meta(log_epoch, genres_revision, ...)`.
- `idempotency_key(scope, key, request_hash, response_json, expires_at)` for HTTP idempotency.

### 4.3 SQLite discipline

- Pragmas: `journal_mode=WAL`, `synchronous=NORMAL`, `foreign_keys=ON`, `busy_timeout=5000`, `wal_autocheckpoint=1000`, `temp_store=MEMORY`; verify FTS5 at startup (`sqlite_compileoption_used('ENABLE_FTS5')`-equivalent).
- **One writer thread** owns the write connection and serializes all write transactions (`BEGIN IMMEDIATE`); callers send commands over a channel and `await` results from tokio without blocking the runtime. Reads use a small pool (2–4 WAL reader connections) on blocking threads. No network or large parsing inside a write transaction.
- Migrations are numbered SQL files embedded in the binary, applied inside a transaction at startup with a `schema_migrations` table. Downgrade is unsupported; a backup is taken/warned before major schema changes. Any schema change a Blood component depends on bumps a documented schema version.
- FTS5 index is maintained in the same service transaction as catalog writes (not SQL triggers). `works_fts` indexes title, subtitle, authors, series, tags, genres, description with weights (title 10, authors 6, series 3, tags 3, genres 2, description 1) in `bm25()`; ISBN/identifier queries hit the identifier index. Rebuild/consistency check is an admin command and a test.
- Full-text search over normalized EPUB text (`epub_text_v1`) becomes possible because the model is stored per asset; v1 Android in-book search can search locally from the parsed text; a server-wide search index is post-v1.

### 4.4 Blobs, dedupe and GC

- Write path: stream to `tmp/`, compute SHA-256 while writing, fsync, atomically rename to `blobs/sha256/xx/yy/<hash>`. If the target exists, verify size/hash and discard the temp file.
- Reading path: check asset state and blob existence; stream with range support; missing blob marks the asset `missing` and raises a server warning — never silently re-download.
- GC collects blobs with no `asset`, active `staged_import`, `image`, upload or incoming reference and older than the grace period (24 h [target]). GC is a low-priority job and never runs concurrently with a backup snapshot without coordination.
- Covers/thumbnails are content-addressed images with bounded fetch/decode limits (e.g. 10 MiB [target]); a bad image is a failed job, never a crash.
- **Backup/restore:** `sanguine backup` uses SQLite's online backup/`VACUUM INTO` into `backups/<utc>/sanguine.db`, copies/hard-links blobs, writes `manifest.json` with schema version, row counts, blob hashes/sizes and its own checksum. Restore verifies the manifest and every referenced blob, reports missing/corrupt blobs, then swaps in the database. Restore is tested in CI on every schema change. `secrets.toml` is excluded by default.

---

## 5. Request path and transactions

1. Reverse proxy (if used) terminates TLS and forwards to `127.0.0.1:8080`.
2. Axum/Tower middleware: request ID, panic catch, body limits, auth (Bearer device token, or admin web session cookie + CSRF header for unsafe methods), per-route rate limits, compression.
3. Handler decodes JSON with unknown-field rejection, calls one service method.
4. Service validates domain rules in `sanguine-core`, then runs one write transaction through the store writer: entity + claims + FTS + `catalog_log` append (shared) or sync op append + materialized-state update (personal) + job enqueue. The response is built from the committed state.
5. The job dispatcher is notified via a tokio channel (no polling latency) with a periodic tick as a safety net.

**Idempotency keys** are stored with route scope, actor, request hash and response for 24 h [target]; same key + same body returns the stored response; different body returns `409 idempotency_key_reused`.

**Timeouts:** JSON requests get a 15 s write timeout [target]; uploads/downloads stream; provider calls run in jobs (or a capped synchronous lookup ≈ 4 s [target] returning partial results).

---

## 6. Durable jobs

- **States:** `queued → running → succeeded | failed | canceled`, with `running → waiting_retry → queued`; acquisition jobs may expose `waiting_remote` as a sub-state while the helper waits for the bot/search results (doc 06).
- **Claiming:** one dispatcher task claims due jobs in a short write transaction and hands them to bounded tokio worker pools per kind (metadata 4, covers 2, ingest analysis 1–2, acquisition 1, backup/GC 1). No many-poller write contention.
- **Leases:** running jobs have a lease/heartbeat; expired leases are requeued at startup and periodically, with a guard in finalize so a stale worker cannot mark success after losing its lease.
- **Retries:** exponential backoff with full jitter (base 30 s, cap 6 h), per-kind `max_attempts`; permanent errors (`unsupported_format`, `unsupported_fixed_layout`, `drm_protected`, `invalid_isbn`, provider 4xx except 429) go straight to `failed`; `Retry-After` is honored.
- **Dedupe:** partial unique index on `dedupe_key`; joining an existing queued/running job instead of duplicating it.
- **Cancellation and progress:** `cancel_requested` checked at safe points and via cancellation tokens; progress JSON throttled to ~1 write/second or 1% change.
- **Idempotent handlers:** at-least-once execution is safe (claims upsert, imports keyed by upload ID, downloads by request state).
- **Job kinds (v1):** `ingest.analyze`, `metadata.enrich`, `cover.fetch`, `acquisition.search`, `acquisition.download`, `backup.create`, `blob.gc`, `calibre.import`, `sync.compact`.

Blocking work (SQLite, file hashing/parsing) runs on blocking threads; network work uses async clients with explicit timeouts.

---

## 7. Metadata and ingest pipelines (summary)

Detailed behaviour is in [06-cataloging-and-acquisition](06-cataloging-and-acquisition.md).

**Metadata lookup (scan or manual):**  
`normalize identifiers → check catalog (exact ISBN) → parallel provider queries with per-provider timeout → normalize + dedupe candidates → rank/merge fields with provenance → cache response (TTL) → return candidates with existing matches`.

**Enrichment (background):**  
`load work/edition + locks → fetch allowed providers → store claims → resolve unlocked empty fields + flag material conflicts → choose cover if none selected → update FTS → append catalog_log`.

**Ingest:**  
`receive bytes (upload complete or inbox stable) → sniff real type + limits → SHA-256 dedupe → store blob → create staged_import → extract embedded metadata + DRM check + build canonical coordinate model (epub_text_v1 via sanguine-text, or PDF page count) → provider lookup → propose match → needs_review or auto-approve if eligible → approve creates digital copy + ready asset with coord fields → FTS/catalog_log → job ends`.

EPUB parsing must be hardened against zip bombs, path traversal, XML entity expansion (disable DTD/external entities), absurd spine sizes and malformed OPF. PDF parsing reads metadata/page count without rendering; JavaScript/embedded files are never executed. DRM (Adobe ADEPT, Kindle/locked EPUB, Readium LCP markers) is detected and rejected with `drm_protected`; Sanguine does not remove DRM. Fixed-layout EPUB/CBZ/MOBI/AZW3/CBR are rejected as unsupported in v1.

The canonical text model is shared (`sanguine-text`) with `sanguine-reader`, so server ingest and app layout cannot drift; the manifest hash is still verified on device (doc 04 §2.2).

---

## 8. Security model

**Assumptions:** the server is single-owner or a small household, usually reached through a reverse proxy on a private network or VPN. It may be exposed to the internet; design as if it is.

| Area | Controls |
|---|---|
| Passwords | Argon2id (`argon2`), per-password salt, tuned memory/time, constant-time verification; no passwords in logs. |
| Device tokens | 256-bit CSPRNG, prefix + hash stored (SHA-256 + optional server pepper or Argon2id; high-entropy tokens make SHA-256 acceptable as defense in depth), revocable, last-used updated lazily. Android stores its token via Rune's Keystore-backed credentials. |
| Web admin auth | Same-origin Rune Web app. `POST /api/v1/auth/web-login` sets an HttpOnly, Secure (when HTTPS), SameSite=Strict session cookie and returns a CSRF token held only in wasm memory. Unsafe `/api/v1` requests using the cookie must send `X-CSRF-Token`; device Bearer requests are unaffected. Session TTL ≤ 12 h [target], rotated on login, revocable. No device tokens in browser storage. |
| Pairing | Single-use code, ≤ 10 min TTL, hashed, rate-limited by IP and user, invalidated on use/new code. |
| Web admin hosting | Static Rune Web bundle embedded in the server, served at `/admin` (hashed assets, `.wasm` as `application/wasm`, compressed). Strict CSP: `default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; connect-src 'self'; img-src 'self' data: blob:; style-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'`. No remote scripts, no inline script; unsupported-browser fallback page only. |
| Uploads | Size limits, streaming hash, magic/structure sniffing, never executed, stored outside web root, served only via authorized handlers; originals use `Content-Disposition: attachment`. |
| Archives | Zip traversal rejected; entry count/size/compression-ratio caps; no symlinks/hardlinks; extraction only of allowlisted files into a fresh temp dir. |
| IRC/DCC | Disabled by default, explicit user config (no hardcoded upstream); honest client version; no searches without user request; ≥ 10 s between searches. Helper runs as a separate process with no DB/API-token access, only a per-spawn RPC token and its quarantine directory. DCC offers only from allowed server nicks, only public routable addresses (reject loopback/private/link-local/multicast/reserved), allowed non-privileged ports, size cap, connect/read deadlines, cancel; offered filenames never become paths. |
| SSRF | Provider base URLs and cover hosts fixed per adapter, never from book records/user URLs; redirects limited and re-validated. |
| Files/paths | No user-controlled path components; filenames sanitized for display; SQLite is the only metadata store. |
| Secrets | `secrets.toml` mode 0600, excluded from backups/logs; env override supported. |
| Transport | TLS via reverse proxy (recommended) or optional built-in `rustls` self-signed mode with warning; pairing QR carries cert fingerprint. |
| Rate limiting | Token bucket per device/IP for general API, stricter for auth, scans, uploads and acquisition. |
| Logging | Structured `tracing`, request IDs, secrets/tokens/passwords redacted; no request bodies by default. |
| Supply chain | Minimal pinned dependencies; `cargo audit`/`cargo deny`, `cargo vet` considered, `#![forbid(unsafe_code)]` in our crates, release builds from tagged tree; Rune pinned to an exact rev. |

---

## 9. Operations and observability

- **Binaries:** one multi-call `sanguine` binary: `serve`, internal `acquire-worker`, `backup`, `restore`, `check`, `admin create`. A normal deployment runs one `serve` process; the helper is spawned only when acquisition is enabled and configured.
- **Web admin:** built from `sanguine-web` with Rune's dual WebGPU/WebGL2 pipeline and embedded in the binary (or served from a configured static directory in development); server-side settings page shows Wasm build id.
- **Health/status:** `/api/v1/healthz` liveness; `/api/v1/admin/status` readiness with DB integrity, disk free, missing blobs, queue lag, last backup, acquisition helper status, provider status, Rune Web build id.
- **Logs:** `tracing` JSON to stdout, level configurable; job failures include job id/kind/attempt, never credentials. Log rotation left to systemd/journald/Docker.
- **Metrics:** not in v1; optional Prometheus text endpoint later from the same counters.
- **Deployment:** systemd unit with hardened flags or Dockerfile; documented Caddy/nginx reverse-proxy example; data volume `/var/lib/sanguine`; `sanguine check` for DB/blob/FTS consistency. No auto-update in v1; single-process restart, migrations at startup in a transaction, backup recommended before major schema upgrades.
- **Resource targets:** server idle RSS ≤ 64 MB, ready ≤ 500 ms, D1 budgets in doc 01 §6.2. Rust + SQLite should meet these comfortably; measure, don't assume.

---

## 10. Testing strategy

| Layer | What is tested | How |
|---|---|---|
| Pure Rust crates | Interval union/mask algebra, coverage metrics, HLC/op ordering, ISBN checks, genre acyclicity, ranking, merge planning, `epub_text_v1` normalization | Unit tests + `proptest` invariants; golden vectors in `contracts/reading/` |
| Stores | Schema constraints, transactions atomic with catalog_log/op-log/jobs, read-set materialization, FTS consistency, migrations | Integration tests on temp SQLite files; no mocks |
| Sync | Idempotent push, cursor pagination, concurrent devices, offline divergence, rejections, compaction, epoch | Randomised multi-device simulation against the real service; invariant check each step |
| API contract | Docs 04/07 wire shapes, status codes, errors, auth (Bearer, web cookie+CSRF), ETags/ranges | `contracts/` fixtures replayed against the server; also usable against a Blood port |
| Providers | Normalizers, merge decisions, rate-limit/backoff, malformed payloads | Recorded fixtures + optional live smoke tests behind a feature/flag |
| Ingest/security | Malicious zips, traversal, oversized metadata, DRM stubs, MIME confusion, malformed OPF/PDF | Corpus tests + `cargo-fuzz` targets for EPUB/PDF parsing |
| Jobs | Lease expiry, retry/backoff, dedupe, cancellation, at-least-once side effects | Fault-injecting clock/worker kills |
| Performance | Budgets in doc 01 §6.2 on D1/D2 | Criterion/divan + end-to-end harness; results in `docs/measurements/` |
| Backup/restore | Snapshot consistency, missing/corrupt blob detection, full restore equivalence | CI: populate → backup → wipe → restore → compare |
| Rune UI | Shared components, admin screens, reader flows | Rune headless snapshots/element-tree/scripted-input tests on native; Rune Web build + browser smoke tests (WebGPU/WebGL2, auth/CSP); Android instrumentation on emulator/device for host bridge, scanner, reader, sync |
| Rune pin bumps | Full Android APK + Rune Web builds, snapshots re-baselined, golden suite | Dedicated bump procedure in §3.5 |

CI gates: `cargo fmt --check`, `cargo clippy --all-targets -- -D warnings`, `cargo test`, Android build (`rune android build`/NDK toolchain), Rune Web build (`--dual-gpu`), contract fixtures, migration/backup tests. Version pins live in `Cargo.lock` and `docs/versions.md`.

---

## 11. Key risks and mitigations

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Blood slips or production gates are not reached | Medium (v0.0.19 released, pre-alpha) | Low if gated | Rust reference; pure-core port spike only against golden vectors; production gates/production-readiness review 2027-06-30; UI stays Rune. |
| Rune is pre-release; API churn or an upstream bug blocks the app/web | High over time | Medium | Pin one `dev` rev; bumps as dedicated commits with Android+web builds and snapshot re-baseline; keep Rune behind `sanguine-ui`/entry crates; file upstream issues; budget for a fallback UI path only if a must-have is blocked. |
| Custom Rune-native EPUB renderer is too costly or incomplete | Medium–High | High (reader core) | Narrow v1 to reflowable text-centric EPUB with a documented style subset; spike S1/S2 before M3; parse/layout in shared Rust crates; defer FXL/comics/advanced CSS; no webview fallback on Android. |
| PDF rasterizer performance/memory/packaging | Medium | Medium | `PageRasterizer` trait; S3 corpus; primary Rust PDF backend, fallback thin Kotlin `PdfRenderer`; defined max PDF size/page count. |
| Thin Kotlin shell grows | Medium | Medium | Keep it to stock Rune host + scanner Activity + intent bridge + optional rasterizer/scheduler; no UI; review on Rune bumps. |
| Rune Web experimental/WebGPU/WebGL2 availability, wasm size/CSP | Medium | Medium (admin only) | Dual WebGPU+WebGL2 build, `--split`/size reports, fallback page for unsupported browsers, browser matrix tests; admin is desktop-first and not needed for reading. |
| SQLite driver/performance in Rust | Low–Medium | Low–Medium | `rusqlite` bundled + single writer; M1 benchmark; repository boundary allows driver swap without domain changes. |
| IRC Highway refuses a non-OpenBooks client or changes format | Medium | Acquisition unavailable | Establish acceptance with upstream before shipping; honest client id; module optional; manual upload/OPDS/public-domain sources remain; no impersonation. |
| Scope creep into a Calibre replacement/reader mega-app | Medium | v1 slips | Non-goals in doc 01; roadmap gates; FXL/comics/PDF annotations/TTS deferred. |
| Metadata provider terms/limits change | Medium over time | Enrichment degraded | Pluggable adapters, quota state, caching with TTL, optional providers; core flows never depend on a provider. |

---

## 12. Related decisions

ADRs live in [`docs/decisions.md`](../decisions.md): domain model (ADR-001), evidence-based reading (ADR-002), SQLite/blobs/jobs (ADR-003), per-user ops log + epoch (ADR-004), Rust reference + gated Blood port (ADR-005), Rune UI + Kotlin platform shell (ADR-006), acquisition helper (ADR-007), IDs/HLC (ADR-008), Rune Web admin (ADR-009), contract-first (ADR-010), copy lifecycle (ADR-011), canonical text model (ADR-012), unified Rust workspace (ADR-013).