# 03 — Server architecture (Blood-first)

**Status:** working draft · 2026-12-22  
**Depends on:** [01-product](01-product.md), [02-domain-model](02-domain-model.md), [07-api-contract](07-api-contract.md).  
**Research input:** [07-blood-v0.0.19-release](../research/07-blood-v0.0.19-release.md), [03-acquisition-and-metadata](../research/03-acquisition-and-metadata.md), [06-rune-platform](../research/06-rune-platform.md) (fallback/donor evidence only).

---

## 1. Shape

Redspine is a **Blood-first** workspace. The server, shared domain/text/store packages, web admin, Android app, reader and acquisition helper are written in **Blood** (pinned v0.0.19 toolchain or a later explicitly pinned release). Rust/Rune are not part of the runtime baseline; they are donor code for ports and a gated fallback UI option only (ADR-014/016).

```text
 Blood Android app (pkg/ui android + Blood reader) ──HTTPS──┐
 Blood Web admin (pkg/ui web wasm + JS host, at /admin) ────┤  reverse proxy (Caddy/nginx: TLS, compression, limits)
                                                            ▼
                                     ┌──────────────────────────────────────────────┐
                                     │ redspine server (Blood, pkg/http)            │
                                     │  /api/v1 · /admin static bundle              │
                                     │  Catalog · Metadata · Ingest · Search        │
                                     │  Reading & Sync · Jobs · Assets · Auth       │
                                     │  bsqlite (WAL + FTS5)   content-addressed    │
                                     └───────┬───────────────────────┬──────────────┘
                                             │ outbound HTTPS        │ local RPC, off by default
                                      metadata providers       ┌────▼──────────────────────────────┐
                                      (native TLS FFI)         │ redspine acquire-worker (Blood)   │
                                                               │ IRC + DCC + safe extraction       │
                                                               │ no DB/token access                │
                                                               └───────────────────────────────────┘
```

**Blood-first rules**

1. **Blood is the first choice for every component.** Application logic, HTTP handling, storage, sync, reader, UI and acquisition are written in Blood. Missing functionality is **built in Blood** or **ported** from Rust/other permissive sources; large/audited native libraries are wrapped through Blood FFI only when building/porting is not sensible (ADR-014).
2. **No Rust/Rune in the baseline build.** The server binary, web bundle and Android APK must build from the Blood workspace plus system/native libraries, without requiring Rust or Rune. Rune may return only as an explicit, spike-gated fallback UI decision (ADR-016), never silently.
3. **Security boundaries use audited native code where Blood's own crypto is not ready.** Inbound TLS terminates at Caddy/nginx; outbound TLS (providers, IRC) and password/token KDF use audited native libraries through FFI until Blood's crypto/TLS are audited. Blood's `std.crypto.Argon2` is used in tests/development layers so we exercise it, not as the production KDF (doc 03 §8, research 07).
4. **Every gap has an owner and a register entry.** `docs/gap-register.md` lists each built/ported/wrapped gap, why, source/licence, tests and removal trigger. Adding an FFI dependency requires an ADR update.
5. **Pin the compiler.** Blood is early pre-alpha with no backward compatibility before 1.0; the workspace pins one compiler version (v0.0.19 first) and upgrades in dedicated commits with all golden tests and builds (server, wasm, Android).

---

## 2. Blood workspace layout

```text
redspine/
├── workspace.blood                members: core, text, api, store, server, web, reader, android, acquire, cli, ...
├── package.lock                   pinned fetched packages (http, bsqlite, sql.sqlite, zip, image, pdf, ui, ui.web, ui.android, …)
├── packages/
│   ├── core/                      pure: IDs/UUIDv7 helpers, validation, HLC/op keys, interval/mask algebra, coverage math, ReaderLocator
│   ├── text/                      epub_text_v1 normalization, spine manifest, hashing (shared server + reader)
│   ├── api/                       wire DTOs, error codes, sync op types, OpenAPI/route tables, client contracts
│   ├── store/                     bsqlite/sql.sqlite schema, migrations, repositories, blob store, durable job queue
│   ├── metadata/                  provider adapters, normalization, claims/ranking, cover selection
│   ├── ingest/                    upload/inbox analysis, EPUB/PDF parsing, archive safety, DRM detection, staging
│   ├── xhtml/                     XHTML/HTML + CSS-subset parser for epub_text and the reader (built/ported, gap)
│   ├── acquire/                   optional IRC/DCC helper protocol + worker implementation
│   ├── reader/                    Blood-native EPUB flow tree/layout/pagination, selection/highlight geometry, PDF rasterizer trait, page cache
│   ├── ui/                        shared Blood UI theme/components/formatting for web admin + Android app
│   ├── web/                       pkg/ui web entry (wasm + JS host) for the admin console
│   ├── android/                   pkg/ui android entry (cdylib) for Redspine Reader
│   ├── server/                    pkg/http API, services, jobs, auth, admin static hosting, CLI commands
│   ├── cli/                       redspine binary entry: serve, acquire-worker, backup, restore, check, admin
│   └── ffi/                       native boundaries: audited KDF, native TLS egress, PDFium wrapper, Android services bridge
├── android/                       APK packaging for pkg/ui android host (C23/Vulkan/JNI NDK host + Blood cdylib)
├── web/                           generated wasm/JS bundle and fallback page served at /admin
├── contracts/                     golden vectors, API fixtures, provider/ingest fixtures, mock IRC/DCC fixtures
└── docs/
```

**Dependency rule:** `core` and `text` are pure Blood (`caps: []`, no FFI, no I/O); `api` is data-only; `store` owns all SQL/`bsqlite`; `server` owns HTTP/effects; UI packages never touch SQL or sockets directly (they call the typed API client); `ffi` is the only package allowed native/native-callback code, and only with explicit root `allow_ffi`/grants. Effect rows in `needs {}` make the I/O boundary visible (`Fs`, `Net`, `Clock`, `Tasks`, `Env`, `Stdio`, `Random`, `Scheduler`).

---

## 3. Blood stack, gaps and port policy

### 3.1 Starter stack (pinned in `package.lock` / `docs/versions.md`)

| Layer | Blood choice | Notes / gaps to build or port |
|---|---|---|
| Compiler/toolchain | **Blood v0.0.19** (`blood` pinned; Linux x86-64-v3 build; Clang 16+ at build time) | Early pre-alpha; checksum-verified release archive or self-built from source; no auto-update. |
| HTTP server/API | **`pkg/http`** HTTP/1.1 + HTTP/2 server, routing, `@derive(http.Api)`, cookies, SSE, streaming, OpenAPI | Behind Caddy/nginx for TLS; build range/ETag/static caching/compression-policy/multipart as needed; verify HTTP/1.1 keep-alive + cookie/CSRF behavior under load. |
| Outbound HTTPS | `pkg/http` client with a **native TLS egress layer** (OpenSSL or libcurl via FFI) | `pkg/http/tls` uses unaudited `pkg/tls` (TLS 1.3 only, no OCSP/CRL); not for production auth/provider egress. Use native TLS via the `http.Tls` service seam or a small FFI transport (gap G-TLS-EGRESS). |
| SQLite | **`bsqlite` + `sql` + `sql.sqlite`** (pure Blood; SQLite 3 format, WAL, transactions, savepoints, triggers, reader pool, prepared-statement LRU) | Verified FTS5 probe. Writer: `synchronous=FULL` (not NORMAL), foreign_keys ON, explicit clock; avoid unsupported SQL (no recursive CTE, RIGHT/FULL/NATURAL joins, GLOB/REGEXP/MATCH, custom collations, non-FTS5 virtual tables, UTF-16, general correlated subqueries, virtual columns). |
| FTS5 | External-content FTS5 with `unicode61` (phrases, prefixes, column-scoped `MATCH`, joined to content table) | No `bm25()`/rank auxiliary function found in bsqlite; build ranking (weighted BM25) in Blood or fetch candidates and rank in Blood (gap G-FTS-RANK). Maintain index via triggers or explicit service transaction. |
| JSON | `std.json`, `@derive(std.Json)` | Audit size/depth limits for untrusted bodies; build strict decoding helpers in `api`. |
| Auth/crypto | Session/device tokens via OS RNG (`std.sys.Random`); **Argon2id + HMAC/constant-time helpers via audited native FFI (libsodium/argon2)**; `std.crypto.Argon2` layer for tests/Bleeding-edge mode | Blood's `std.crypto` is unaudited; `std.SecureMap` for untrusted keys; no Blood TLS in production. |
| IDs/time | `std.uuid`, `std.time`; integers in DB | UUIDv7 generator built/ported in `core` if `std.uuid` lacks v7; set `bsqlite` wall clock explicitly. |
| ZIP | **`pkg/zip`** (stored + deflate, ZIP64, CRC, bounded: default 16,384 entries / 256 MiB archive / 64 MiB entry / 128 MiB total) | Configure limits for EPUB uploads; rejected features (encrypted/split/other methods) handled with clear errors. |
| XML / XHTML / CSS | `pkg/xml` XML 1.0 token scanner + **`redspine-xhtml`** parser/CSS-subset package (to build/port) | `pkg/xml` is not a tree builder or HTML5 parser; v1 needs a tolerant XHTML parser producing the `epub_text_v1` model and a style/flow tree. Port a permissive Rust parser (e.g. html5ever-style logic) or build a focused XHTML + CSS-subset parser in Blood (gap G-XHTML). |
| PDF | **`pkg/pdf`** for page count/text/metadata-ish parsing; PDF rasterization through FFI PDFium or Android bridge | No Blood PDF renderer; reader's `PageRasterizer` gap G-PDF-RENDER; server ingest only needs page count/structure. |
| Images | **`pkg/image`** (PNG/JPEG/GIF/WebP/BMP/QOI/PPM decoders, resizing, encoders) | Covers/EPUB images; bound pixel counts and memory. |
| UI web | **`pkg/ui` + `ui.web`** wasm host (JS window/render/input host) | Primary web admin path; spike S5 (build pipeline, browser matrix, CSP, text input, a11y). Fallback: Blood `pkg/http` server-rendered HTML + minimal JS, still Blood-first. |
| UI Android | **`pkg/ui` + `ui.android`** surface driver + C23/Vulkan/JNI NDK host (NativeActivity, `hasCode=false`) | Android target/NDK code paths exist in compiler; host compiled manually with NDK. Spike S4 (APK build/sign/install, lifecycle, IME, text, a11y, touch, performance). |
| Jobs/concurrency/limits | `std.tasks`, channels, `pkg/schedule`, `pkg/ratelimit`, `pkg/cache` | Our durable job table/leases/queue built in Blood on top. |
| Compression | `std.compress` (deflate/gzip/zstd) + `pkg/brotli`/`pkg/lz4`/`pkg/xz`/`pkg/snappy` as needed | Response compression at reverse proxy; archive extraction in worker. |
| CLI | Blood package entries (`redspine` binary with verbs) | Use Blood `cli`/`std.os.args` parsing; or `@derive(cli.Command)`. |

### 3.2 Gap policy: build → port → FFI (ADR-014)

For every missing capability, in order:

1. **Build it in Blood.** Default for domain logic, API, sync, jobs, reader layout, UI chrome, provider adapters, FTS ranking, archive safety, XHTML/CSS subset, scanner UI. Keep it in a small package with tests and golden vectors.
2. **Port it from Rust/other languages.** When a proven implementation exists, port the algorithm/data model into Blood with its tests, keeping licence notices (`THIRD-PARTY-NOTICES`). Initial port candidates: XHTML/HTML5 tokenizer/tree-builder subset (from Rust `html5ever`-style logic or a compact C/Rust parser), EPUB sanitization rules, BM25 ranking, CSS selector/property subset, PDF page-count edge cases (already in `pkg/pdf`), text layout/pagination ideas from Rune (`rune-text`/reader design), URL/IDNA helpers if `std.url` is insufficient.
3. **Wrap an audited/necessary native library via FFI.** Only when building/porting is unreasonable or security demands an audited implementation: libsodium/argon2 for KDF/HMAC, OpenSSL/libcurl for egress TLS, PDFium for rasterization, platform camera/barcode/SAF/Keystore JNI bridges. Each entry in `docs/gap-register.md` names the library, version, licence, ABI, capabilities granted, tests and exit plan.

No "temporary" Rust/Rune dependency in the runtime baseline. Experimental branches may use a donor implementation to generate vectors or compare behavior, but the merged path is Blood + the registered native libraries.

### 3.3 What we know about Blood v0.0.19 (release, 2026-12-22)

Hands-on verification (research 07): checksum-verified Linux archive, compiler ran, native hello binary built in ~0.4 s, public packages fetched and locked, pure-Blood FTS5 probe passed, `@derive(http.Api)` loopback probe passed.

What exists: self-hosting compiler/std, 87 first-party packages including `bsqlite`/`sql.sqlite`, `pkg/http`, `pkg/ui` (desktop/iOS/Android/web), `pkg/zip`, `pkg/xml`, `pkg/pdf`, `pkg/image`, `std.crypto.Argon2` (unaudited).

What is still true and shapes this design: early pre-alpha, no backward compatibility before 1.0; ownership checker has known gaps; `std.crypto`/TLS unaudited; single public release; private-CI non-reproducible archives; `pkg/ui` Android needs manual C23 NDK host packaging; `pkg/xml` is a tokenizer (no XHTML tree builder); `pkg/pdf` has no rasterizer; `pkg/http` client is IPv4-only and lacks transparent decompression; `pkg/http` TLS is unaudited. These are engineering tasks/gaps, not reasons to fall back to Rust.

### 3.4 Compiler pin and upgrade policy

- Pin Blood **v0.0.19** (or a later tagged release after spike evaluation) in `docs/versions.md` and CI images; install from the checksummed GitHub archive (or build the compiler from the matching tag when reproducibility is needed).
- No automatic `blood update` in CI/prod. Upgrades are dedicated commits: bump toolchain + `package.lock`, run `blood check`, `blood test`, `blood lint`, `blood build`, web wasm build, Android APK build, golden vectors, Android/web smoke tests, and `blood bench --compare` before/after; record results.
- Because 0.x releases can break syntax/APIs, budget upgrade time every release; keep package boundaries small and tests dense (`blood test` runs only affected tests, which makes this cheap).

---

## 4. Storage design

### 4.1 Directory layout

```text
$REDSPINE_HOME/                     (default: /var/lib/redspine or ./data)
├── config.toml                     (optional; env/flags override)
├── secrets.toml                    (0600; provider keys, IRC credentials, KDF params; excluded from backups)
├── redspine.db                     SQLite database (WAL + SHM beside it)
├── blobs/
│   └── sha256/ab/cd/abcdef...      original ebook files, cover masters, thumbnails
├── inbox/                          watched ebook drop folder → staged import
├── quarantine/                     failed/unsafe downloads (not served)
├── tmp/                            atomic-write scratch, cleaned at startup
├── backups/                        timestamped backup sets
└── logs/                           optional; prefer stdout/journald
```

Paths in `blobs/` are derived only from hex SHA-256. Original filenames are metadata. The inbox watcher uses `pkg/watch` (or an owned polling fallback) and processes a file only after size/mtime are stable for one poll interval.

### 4.2 Schema groups (within bsqlite's SQL subset)

- `user`, `device`, `pairing_code`, `web_session`, `rate_limit_bucket`, `idempotency_key`.
- `catalog_log(catalog_seq INTEGER PRIMARY KEY AUTOINCREMENT, entity_type TEXT NOT NULL, entity_id TEXT NOT NULL, op TEXT NOT NULL, revision INTEGER, changed_at INTEGER)`; `server_meta(key PRIMARY KEY, value TEXT)` for `log_epoch`, `genres_revision`, `schema_version`.
- `sync_op(user_id TEXT, seq INTEGER, op_id TEXT, type TEXT, asset_id TEXT, collection_id TEXT, annotation_id TEXT, session_id TEXT, hlc TEXT, base_seq INTEGER, payload_json TEXT, server_received_at INTEGER, PRIMARY KEY(user_id, seq))` plus a unique index on `(user_id, op_id)`; `user_sync_counter(user_id PRIMARY KEY, next_seq INTEGER)`; `sync_snapshot(user_id PRIMARY KEY, snapshot_seq INTEGER, state_json TEXT, daily_stats_json TEXT, created_at INTEGER)`.
- `processed_op(user_id, op_id, type, result_json, seq, accepted_at, PRIMARY KEY(user_id, op_id))`; `op_archive(user_id, seq, op_id, type, payload_json, archived_at)`.
- `reading_position`, `read_evidence`, `read_mask`, `annotation`, `annotation_history`, `annotation_conflict`, `collection`, `collection_item`, `reading_state`, `reading_session`, and materialized `read_interval`, `read_segment`, `asset_progress`, `daily_stats`.
- `job`, `upload`, `staged_import`, `acquisition_search`, `acquisition_request`, `provider_cache`, `provider_state`, `metadata_claim`, `field_lock`, `image`.
- `works_fts` external-content FTS5 over a denormalized `work_search` table; maintained by triggers or the catalog service. Ranking is computed in Blood (G-FTS-RANK).

Schema rules: use only bsqlite-supported SQL (no recursive CTE, RIGHT/FULL/NATURAL joins, GLOB/REGEXP/MATCH, custom collations, extra virtual tables, general correlated subqueries, virtual columns); keep queries simple and test each on bsqlite and, where practical, against stock SQLite via the ACID oracle. Identifiers are TEXT UUIDs; timestamps INTEGER ms; JSON columns via JSON1/`std.json`; no recursive CTE-dependent features.

### 4.3 bsqlite discipline

- Use **`sql.sqlite.Open(path, readers: 2-4, busy_ms: 5000, trusted: false, scratch: ...)`** (typed SQL, statement cache) or `bsqlite.Database.open_rw` directly where lower-level control is needed.
- **Durability:** immediately set `PRAGMA synchronous = FULL` on the writer (default `NORMAL` in WAL can lose recent commits on power failure; `bsqlite` flushes every commit under FULL). Use `PRAGMA foreign_keys = ON` (raw bsqlite defaults OFF; `sql.sqlite.Open` sets it ON), `busy_timeout`/`busy_ms=5000`, `journal_mode=WAL`. Do not use `trusted: true` on user-supplied files.
- **Clock:** `bsqlite` defaults to a frozen deterministic wall clock (`2026-12-15T16:00:00Z`); set the real clock explicitly at startup (`Database.set_clock_wall_ns` / `set_zone_offset_s` or equivalents) so `CURRENT_TIMESTAMP` behaves as expected; our own timestamps come from `std.time` anyway.
- **Concurrency:** one writer (capacity-1 writer checkout in `sql.sqlite`) + a small read-only WAL reader pool. Network/parsing never runs inside a transaction. Retry `Busy` with bounded backoff.
- **Admission:** on open, `bsqlite` validates B-trees and schema; do not bypass with trusted paths for untrusted files. After a failed publish, close and reopen.
- **Hash keys:** use `Database.*_with_key` with a key from `std.sys.Random` (or `std.SecureMap` where applicable) when querying data influenced by untrusted input.
- **Migrations:** numbered `.sql`/Blood migrations embedded in `store`; `PRAGMA user_version` or a `schema_migrations` table; apply in a transaction on startup; backup before major upgrades. `sql.migrate` can be used if it fits; migrations are tested on fixture databases and with the ACID oracle.
- **Backup/restore:** quiesce writes, checkpoint WAL, copy `redspine.db` + blobs (or `VACUUM MAIN`/export via `bsqlite` CLI), write `manifest.json` with schema version, row counts, blob hashes/sizes and checksum; restore verifies the manifest and every referenced blob. Tested in CI. (No dependency on external `sqlite3` in production; the oracle harness may use it in tests.)
- **Full-text ranking:** bsqlite FTS5 handles matching (`MATCH`, phrases, prefixes, column scoping, unicode61; Porter fold tables exist in the package). No `bm25()` SQL function surfaced in v0.0.19 docs/tests: implement BM25/weighted title-author-series ranking in `search` (Blood) over the candidate rowids from FTS5, or port SQLite's rank algorithm; measure D1 p95. This is gap G-FTS-RANK.
- **SQL verification:** `pkg/bsqlite/oracle` ACID harness + our schema/recovery tests run on dev machines; CI runs in-memory/FTS tests and a smaller file-backed test; periodic full oracle runs.

### 4.4 Blobs, covers, GC

- Blob writes: stream to `tmp/`, SHA-256 via `std.crypto`/`pkg` or ported SHA-256 (non-secret), fsync via `std.sys.Fs`, atomic rename to `blobs/sha256/xx/yy/<hash>`. Existing target → verify and discard temp.
- Reads: asset state + Range/ETag support (implement range parsing in `pkg/http` handler); missing blob marks asset `missing` and raises a health warning.
- GC: unreferenced blobs older than 24 h [target] removed by a low-priority job; never concurrently with backup without coordination.
- Covers/thumbnails: content-addressed, `pkg/image` decode/resize/encode (JPEG/WebP/PNG), bounded pixel/byte limits, provenance recorded.

---

## 5. Request path, jobs and observed gaps

1. Caddy/nginx terminates TLS, applies body/rate limits/compression, forwards to `127.0.0.1:8080`.
2. Blood `pkg/http` app: request ID, panic/trap mapping to 500 JSON, auth middleware (Bearer device token or HttpOnly admin cookie + CSRF header), body size limits, JSON decode with unknown-field rejection.
3. Handler calls one service; service validates in `core`, then one store transaction: entity + claims + FTS trigger/update + `catalog_log` append or sync op append/materialize + job enqueue. Response built from committed state.
4. Job dispatcher wakes via `std.sync.Channel`/task and runs bounded worker tasks (`std.tasks`); periodic tick via `pkg/schedule`.

**Built-in gaps to close in `server`/`httpd` packages (tracked in gap register):**
- JSON/HTTP edge hardening: strict content-type, request size limits, slowloris/deadline tuning, chunked upload limits, structured error problem+json; test against malformed requests.
- Idempotency-Key store + replay, ETag/If-Match/If-None-Match, Range/206, static bundle serving with hashed caching, CSP and security headers (or set at reverse proxy).
- Cookie/CSRF middleware for web admin; session rotation/TTL; web-login endpoint.
- Multipart/chunked upload endpoints (or raw binary chunk PUT with Content-Range) for Android/web.
- Outbound native TLS transport for provider/IRC HTTPS (FFI); `pkg/http` client is IPv4-only — either accept IPv4-only for providers or port dialer IPv6 support / use native HTTP client bridge only for TLS+connect, keeping Blood HTTP parsing.
- Streaming downloads for large assets; response compression (proxy can handle).
- Rate limiting with `pkg/ratelimit` persisted per-provider/account in `provider_state`.

**Durable jobs:** table-based jobs (queued/running/succeeded/failed/canceled/waiting_retry, `waiting_remote` sub-state), dispatcher with lease/heartbeat, per-kind bounded workers, exponential backoff with jitter via `pkg/schedule`, dedupe keys, cancel flags, throttled progress; idempotent handlers. Kinds: `ingest.analyze`, `metadata.enrich`, `cover.fetch`, `acquisition.search`, `acquisition.download`, `backup.create`, `blob.gc`, `calibre.import`, `sync.compact`.

---

## 6. Security model

**Assumptions:** personal/small-household server behind a reverse proxy/VPN; design as if internet-facing.

| Area | Controls |
|---|---|
| Transport | TLS 1.2/1.3 at Caddy/nginx (audited/PROXY); Blood listens on loopback; HSTS/security headers at proxy or middleware. Blood `pkg/tls` is not used in production paths. |
| Outbound TLS | Native TLS backend (OpenSSL/libcurl via FFI) for metadata providers and IRC; certificate validation on, no `InsecureSkipVerify`-equivalent. Track replacing with audited Blood TLS if it matures. |
| Passwords | **Argon2id via audited native FFI (libsodium/argon2)** in production; `std.crypto.Argon2` layer for tests/dev so Blood crypto is exercised; tuned params, per-password salt, constant-time verify. Never log passwords. |
| Device tokens / sessions | 256-bit secrets from OS RNG; only hashes stored (HMAC/SHA-256 via native FFI or constant-time compare); prefix lookup; revocable; web sessions HttpOnly/Secure/SameSite=Strict cookies + in-memory CSRF token, 30-day persistent TTL [target]. |
| Web admin | Blood Web static bundle served at `/admin` with strict CSP (`script-src 'self' 'wasm-unsafe-eval'` as required by wasm host; no remote scripts), no device tokens in browser storage. Fallback server-rendered HTML is same-origin with CSP/CSRF. |
| Pairing | Single-use codes, ≤ 10 min TTL, hashed, rate-limited, invalidated on use/new code; QR carries server URL + cert fingerprint. |
| Untrusted input | Upload/archive/EPUB/PDF/XHTML/JSON/CSS/HTML all size/depth-bounded; `pkg/zip` bounded reader; custom XHTML/CSS parser fuzzed and corpus-tested; no script execution; remote resources blocked. `std.SecureMap` for untrusted keys. |
| Native/FFI | Only `packages/ffi` with declared symbols/caps in root manifest; pinned library versions; no fetched package gets `allow_ffi` except first-party vetted packages; wrappers tested/fuzzed at ABI boundaries; document each in gap register. |
| IRC/DCC | Disabled by default; explicit config, no hardcoded upstream; helper process with no DB/token access, RPC per-spawn secret, quarantine-only workspace; honest client version; ≥10 s searches; DCC nick/IP/port/size/deadline policy; native TLS via FFI. |
| Files/paths | No user-controlled path components; derived blob names; filename sanitized for display; content-addressed storage. |
| Secrets & logs | `secrets.toml` 0600, excluded from backups/logs; structured `std.Log` with redaction; no request bodies by default. |
| Supply chain | Pinned Blood compiler version + `package.lock` commit/BLAKE3 pins; no floating Git refs; checksum-verified compiler archive or self-built; dependency review in gap register; no `blood update` in prod. |
| Known residual risk | Blood is pre-alpha: ownership-checker gaps and compiler bugs are an accepted test risk; mitigations: keep core safe/pure, fuzz, run behind proxy, backups, no untrusted unaudited crypto, monitor advisories and pin fixed versions. |

---

## 7. Operations and observability

- **Binary:** `redspine` multi-call: `serve`, `acquire-worker`, `backup`, `restore`, `check`, `admin create`. Built from Blood `cli`/server packages with `blood build --release`.
- **Web admin:** built from `packages/web` via Blood wasm target + `pkg/ui/web` JS host; output (index.html, JS, wasm) is content-hashed and either embedded in the server binary (preferred) or served from a configured directory. Build id shown in admin status.
- **Health:** `/api/v1/healthz` liveness; `/api/v1/admin/status` readiness: DB integrity (`PRAGMA integrity_check` via bsqlite), disk free, missing blobs, queue lag, last backup, helper/provider status, web build id.
- **Logs:** structured JSON via `std.Log`/`pkg/log` to stdout, level configurable; job failures include id/kind/attempt with secrets redacted; rotation to systemd/journald/Docker.
- **Metrics:** not v1; `pkg/metrics` (Prometheus) optional later.
- **Deployment:** systemd unit or Docker image; Caddy/nginx reverse proxy example with TLS + security headers + compression; data volume `/var/lib/redspine`; `redspine check` for DB/blob/FTS consistency; migrations at startup in a transaction; backup before major upgrades; no auto-update.
- **Resource targets:** idle RSS ≤ 64 MB, ready ≤ 500 ms, D1 budgets (doc 01 §6.2); measure on the Blood server — research 07 only measured a hello build, not server throughput.

---

## 8. Testing, verification and CI

| Layer | What is tested | How (Blood-native) |
|---|---|---|
| Pure core/text | Interval/mask algebra, coverage metrics, HLC/op ordering, ISBN, genre acyclicity, ranking, `epub_text_v1` | `blood test` inline tests + property tests with shrinking/replay; golden vectors in `contracts/reading/`; `@budget` limits on hot functions. |
| Store | Schema constraints, migrations, transactions atomic with logs/jobs, read-set materialization, FTS consistency, WAL recovery | `sql.sqlite.Memory` and file-backed WAL tests; `pkg/bsqlite/oracle` ACID harness; fixture DBs; crash/kill loops. |
| Sync | Idempotent push, cursor pagination, multi-device divergence, rejections, compaction, epoch | `provide` deterministic tasks/clock; randomized operation schedules; model/property tests; `pkg/verify` state-machine checking where practical. |
| HTTP/API | Docs 04/07 wire shapes, status codes, errors, auth (Bearer + web cookie/CSRF), ETags/ranges, limits | `http.Client`/`http.Call.Loopback` tests; `blood test`; live bound-server smoke on loopback; contract fixtures; load/fuzz harness. |
| Providers/metadata | Normalizers, merge decisions, rate limits/backoff, malformed payloads | Recorded fixtures + `http.Client.Stub`; optional live smoke flag. |
| Ingest/security | Malicious ZIP/EPUB/PDF/XHTML/CSS, traversal, bombs, DRM markers, MIME confusion, huge metadata | Corpus tests + property/fuzz harness (Blood tests; external fuzz driver if needed); parser limits. |
| Jobs | Lease expiry, retry/backoff, dedupe, cancel, at-least-once side effects | Deterministic clock/tasks + fault-injection layers. |
| Reader/UI | Pagination, canonical range mapping, reflow equivalence, selection/highlights; web and Android UI flows | Headless `pkg/ui` hosts (`FakeShell`, `Window.headless`, `OutlineText`) for deterministic unit/snapshot tests; wasm browser tests; Android emulator/device tests. |
| Performance | Doc 01 §6.2 budgets on D1/D2; server throughput, bsqlite queries, HTTP handlers, reader layout/page turn, web startup, APK size | `blood bench`, `blood profile`, `@budget`, end-to-end harness; `docs/measurements/` with dataset/tool/date. |
| Builds | Server binary, web wasm bundle, Android APK | CI jobs: `blood check/test/lint`, release build, web build + browser smoke, Android NDK build + emulator install/smoke; compiler version pinned. |

**Quality gates:** `blood check` + `blood lint` clean; `blood test` green (full affected set); golden vectors pass; release server/web/Android artifacts build from a clean checkout; no open P0/P1 data-loss/security bug; budgets measured or explicitly flagged; gap register up to date.

---

## 9. Key risks and mitigations

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Blood v0.0.19 compiler/language bugs (pre-alpha, ownership-checker gaps, no back-compat) | High | Medium–High | Pin compiler version; small packages; `blood test`/property tests/golden vectors; avoid clever compiler features; keep donor implementations for differential tests; scheduled upgrade commits; report bugs upstream; keep backups and rollback binaries. |
| `pkg/ui` Android host/packaging too immature (manual C23/Vulkan/JNI, no turnkey APK, text/a11y/keyboard gaps) | Medium–High | High (app UI) | Spike S4 first (build/install minimal APK, text/IME/touch/a11y/perf). Build/port missing host pieces in `android/` + Blood. If irrecoverable, explicit owner decision to use Rune UI for the app while keeping Blood server/core/reader; recorded as ADR-016 fallback. |
| `pkg/ui` web host too immature for admin | Medium | Medium (admin only) | Spike S5; fallback to Blood `pkg/http` server-rendered HTML + minimal JS, still Blood-first; optimize wasm build/browser matrix. |
| bsqlite SQL/FTS5/durability limitations or bugs | Medium | High (data) | Stick to supported SQL; `synchronous=FULL`, FK ON, explicit clock, SecureMap keys; our schema + ACID oracle + WAL reader/checkpoint/backup tests; benchmark D1; custom BM25 in Blood; contributefix upstream if needed. |
| Custom Blood XHTML/CSS parser incomplete or slow | Medium–High | High (EPUB) | Spike S1 on a 10-book corpus; narrow v1 style subset; port a permissive HTML parser/CSS tokenizer from Rust; fuzz/corpus tests; defer FXL/comics. |
| PDF rasterization gap | Medium | Medium | `PageRasterizer` trait; FFI PDFium (primary) or Android platform bridge; spike S3; lower limits/defer PDF if needed. |
| Crypto/TLS unaudited in Blood | High (known) | High if ignored | Reverse-proxy TLS; native audited KDF and outbound TLS via FFI; no Blood TLS in production; test Blood Argon2 via layer; revisit as Blood crypto matures. |
| FFI/native libraries expand (libsodium, OpenSSL, PDFium, Android host, camera) | Medium | Medium | Gap register + ADR per FFI; pinned versions, minimal ABI, wrappers tested/fuzzed; prefer pure Blood/port when feasible; track removal triggers. |
| Outbound HTTPS via Blood `pkg/tls` or IPv4-only client blocks providers | Medium | Medium | Native TLS egress layer behind `http.Tls`/transport gap; accept IPv4-only initially or port dialer IPv6; tests with loopback/stub providers. |
| Reproducibility/provenance of Blood compiler archives | Medium | Medium | Pin version + verify SHA-256; self-build compiler from tagged source in release pipeline where required; keep artifacts/checksums. |
| Scope expands to a language/UI project | High | High | Separate `redspine-*` packages from upstream Blood; file Blood issues/patches upstream rather than forking the compiler; timebox UI/reader spikes; non-goals in doc 01. |
| IRC upstream refuses non-OpenBooks client/format drift | Medium | Acquisition unavailable | Establish acceptance before shipping; honest client id; module optional; manual/OPDS/public-domain sources remain; no impersonation. |

---

## 10. Related documents and decisions

- Gap register: [`docs/gap-register.md`](../gap-register.md) (v0 maintained through delivery; XHTML parser, FTS BM25 ranking, outbound native TLS, audited KDF FFI, PDFium rasterizer, web admin host, Android host/platform/a11y bridges, text layout, HTTP edge features).
- ADRs: [domain model](../decisions.md#adr-001--work--edition--copy--asset), [evidence-based reading](../decisions.md#adr-002--reading-progress-is-evidence-not-position), [bsqlite/blobs/jobs](../decisions.md#adr-003--bsqlite--content-addressed-blobs--in-process-jobs), [sync protocol](../decisions.md#adr-004--per-user-ops-log-snapshot--compaction-and-log-epoch), [Blood-first](../decisions.md#adr-005--blood-first-reference-implementation-rustrune-are-donorfallback-only), [Android](../decisions.md#adr-006--android-blood--pkgui-android-with-a-blood-native-reader), [Web admin](../decisions.md#adr-009--blood-web-admin-on-pkgui-web-with-a-server-rendered-fallback), [gap policy](../decisions.md#adr-014--gap-policy-build-in-blood--port--audited-ffi), [security boundary](../decisions.md#adr-015--security-boundary-reverse-proxy-tls--native-audited-kdftls-egress), [UI policy](../decisions.md#adr-016--blood-pkgui-first-for-web-and-android-ui-rune-only-as-gated-fallback).