# 03 — Server architecture (Blood-first)

**Status:** living architecture contract · updated 2026-12-30 (originally drafted 2026-12-22; current layout/status also summarized in [DEVELOPMENT](../DEVELOPMENT.md))  
**Depends on:** [01-product](01-product.md), [02-domain-model](02-domain-model.md), [07-api-contract](07-api-contract.md).  
**Research input:** [07-blood-v0.0.19-release](../research/07-blood-v0.0.19-release.md) (historical initial evaluation), [19-blood-ecosystem-2026-12-30](../research/19-blood-ecosystem-2026-12-30.md) and [M60](../measurements/M60-blood-0.0.28-upgrade-community.md) (current v0.0.28 upgrade; [M42](../measurements/M42-blood-0.0.26-upgrade.md) previous), [03-acquisition-and-metadata](../research/03-acquisition-and-metadata.md), [06-rune-platform](../research/06-rune-platform.md) (fallback/donor evidence only).

---

## 1. Shape

Redspine is a **Blood-first** workspace. The server, shared client, sync-store, Web host, Android app/reader and acquisition code are written in **Blood** (currently pinned to **v0.0.28**, upgraded 2026-12-30 — see [M60](../measurements/M60-blood-0.0.28-upgrade-community.md), [M42](../measurements/M42-blood-0.0.26-upgrade.md) and [M41](../measurements/M41-blood-0.0.25-upgrade.md); originally started on v0.0.19). Rust/Rune are not part of the runtime baseline; they are donor code for ports and a gated fallback UI option only (ADR-014/016).

```text
 Shared client (Web wasm + Android shared shell) ──HTTPS──┐
 Native Android Reader (pairing/EPUB/PDF/outbox) ─────────┤ reverse proxy (Caddy/nginx: TLS, compression, limits)
                                                           ▼
                              ┌──────────────────────────────────────────────────┐
                              │ redspine_server (Blood, pkg/http)                │
                              │  /api/v1 · /view (+ legacy /admin fallback)      │
                              │  Catalog · Metadata · Ingest · Covers · Search   │
                              │  Reading & Sync · Libraries/shelves · Options    │
                              │  Jobs (subprocess) · Assets · Auth · IRC acquire │
                              │  sql.sqlite (WAL + FTS5) · content-addressed     │
                              └───────┬───────────────────────────┬──────────────┘
                                      │ outbound HTTPS            │ durable job acquire.irc
                              metadata providers          IRC over TLS + DCC receive
                              (packages/egress,           safe extraction → ingest_stage
                               native TLS FFI)            → staged import review
```

**Blood-first rules**

1. **Blood is the first choice for every component.** Application logic, HTTP handling, storage, sync, reader, UI and acquisition are written in Blood. Missing functionality is **built in Blood** or **ported** from Rust/other permissive sources; large/audited native libraries are wrapped through Blood FFI only when building/porting is not sensible (ADR-014).
2. **No Rust/Rune in the baseline build.** The server binary, web bundle and Android APK must build from the Blood workspace plus system/native libraries, without requiring Rust or Rune. Rune may return only as an explicit, spike-gated fallback UI decision (ADR-016), never silently.
3. **Security boundaries use audited native code where Blood's own crypto is not ready.** Inbound TLS terminates at Caddy/nginx; outbound TLS (providers, IRC) and password/token KDF use audited native libraries through FFI until Blood's crypto/TLS are audited. Blood's `std.crypto.Argon2` is used in tests/development layers so we exercise it, not as the production KDF (doc 03 §8, research 07).
4. **Every gap has an owner and a register entry.** `docs/gap-register.md` lists each built/ported/wrapped gap, why, source/licence, tests and removal trigger. Adding an FFI dependency requires an ADR update.
5. **Pin the compiler.** Blood is early pre-alpha with no backward compatibility before 1.0; the workspace pins one compiler version (currently **v0.0.28** in `.blood-version`/`workspace.blood`; v0.0.19 was the initial pin) and upgrades in dedicated commits with all golden tests and builds (server, wasm, Android).

---

## 2. Blood workspace layout

As built (2026-12-27) the root workspace contains one Blood toolchain pin and these product packages (the original target decomposition — core/text/api/store/ingest/xhtml/acquire/reader/ui/cli/ffi — was consolidated during implementation into the packages below):

```text
redspine/
├── .blood-version / workspace.blood   pinned Blood v0.0.28 (members + native grants)
├── package.lock                       single root lockfile
├── packages/
│   ├── server/                        pkg/http API, sql.sqlite schema/migrations/services,
│   │                                  auth/KDF FFI, uploads/ingest, metadata claims/locks,
│   │                                  reading/annotations, sync API, libraries/shelves/facets,
│   │                                  covers, durable jobs, IRC acquisition, settings, /view + /admin
│   ├── client/                        redspine_client: shared model, Outbox/DTOs, shared UI screens,
│   │                                  theme/icons and model tests (Web + Android)
│   ├── web/                           ui.web wasm host wrapper, browser JS/CSS assets, scripts and evidence
│   ├── sync-store/                    sync op codec, persistence, replay/conflict copies, snapshots,
│   │                                  archive/compaction
│   ├── egress/                        native TLS egress wrapper/client for outbound provider/IRC traffic
│   ├── metadata/                      ISBN validation + provider adapters/lookup (Open Library, Google Books, …)
│   ├── android/                       shared-shell Android host (C23/Vulkan/JNI NativeActivity, abi.blood),
│   │                                  core native pairing/reader/outbox, tiny Java RedspineActivity bridge,
│   │                                  vendored HTML parser, build script, artifacts and scripts
│   └── spikes/                        historical feasibility spikes/fixtures retained for tests
├── scripts/                           server/web/version/backup/calibre/verify helpers
└── docs/                              design, measurements, research, evidence
```

The initial sketch's responsibilities are preserved, just organized differently: pure coverage/HLC/interval logic lives in `packages/sync-store` and `packages/client`, EPUB/PDF parsing and server jobs in `packages/server`, the native reader/PDFium/Keystore/SAF/MediaStore bridge and host in `packages/android`, provider adapters in `packages/metadata`, and the shared UI in `packages/client` + `packages/web`.

**Dependency rule:**

**Dependency rule:** `core` and `text` are pure Blood (`caps: []`, no FFI, no I/O); `api` is data-only; `store` owns all SQL/`bsqlite`; `server` owns HTTP/effects; UI packages never touch SQL or sockets directly (they call the typed API client); `ffi` is the only package allowed native/native-callback code, and only with explicit root `allow_ffi`/grants. Effect rows in `needs {}` make the I/O boundary visible (`Fs`, `Net`, `Clock`, `Tasks`, `Env`, `Stdio`, `Random`, `Scheduler`).

---

## 3. Blood stack, gaps and port policy

### 3.1 Starter stack (pinned in `.blood-version` / `workspace.blood` / `package.lock`)

| Layer | Blood choice | Notes / gaps to build or port |
|---|---|---|
| Compiler/toolchain | **Blood v0.0.28** (current pin, upgraded 2026-12-30; Linux x86-64-v3 build; Clang 16+ at build time; M60) | Early pre-alpha; checksum-verified release archive or self-built from source; no auto-update. |
| HTTP server/API | **`pkg/http`** HTTP/1.1 + HTTP/2 server, routing, `@derive(http.Api)`, cookies, SSE, streaming, OpenAPI | Implemented in `packages/server` behind Caddy/nginx; problem+json, Range/ETag/304/416, strict JSON and static `/view` CSP are wired. Verify keep-alive/cookie/CSRF behavior under load. |
| Outbound HTTPS | **Native TLS egress** (`packages/egress`, OpenSSL via FFI) behind an `http.Tls` service seam | Implemented for metadata providers and IRC; `pkg/http/tls` (unaudited Blood TLS) is not used for production auth/provider egress. |
| SQLite | **`bsqlite` + `sql` + `sql.sqlite`** (pure Blood; SQLite 3 format, WAL, transactions, savepoints, triggers, reader pool, prepared-statement LRU) | Verified FTS5 probe. Writer: `synchronous=FULL` (not NORMAL), foreign_keys ON, explicit clock; avoid unsupported SQL (no recursive CTE, RIGHT/FULL/NATURAL joins, GLOB/REGEXP/MATCH, custom collations, non-FTS5 virtual tables, UTF-16, general correlated subqueries, virtual columns). |
| FTS5 | External-content FTS5 with `unicode61` (phrases, prefixes, column-scoped `MATCH`, joined to content table) | Ranking implemented in Blood (`spike_store` RankConfig/search_works weighted title/author/series ranking over FTS5 candidates), closing G-FTS-RANK; maintain index via triggers/service transaction. |
| JSON | `std.json`, `@derive(std.Json)` | Audit size/depth limits for untrusted bodies; build strict decoding helpers in `api`. |
| Auth/crypto | Session/device tokens via OS RNG (`std.sys.Random`); **Argon2id via libsodium FFI** (`packages/server/src/kdf.blood`); `std.crypto.Argon2` layer for tests/Bleeding-edge mode | Implemented; Blood's `std.crypto` is unaudited; `std.SecureMap` for untrusted keys; no Blood TLS in production. |
| IDs/time | `std.uuid`, `std.time`; integers in DB | UUIDv7 generator built/ported in `core` if `std.uuid` lacks v7; set `bsqlite` wall clock explicitly. |
| ZIP | **`pkg/zip`** (stored + deflate, ZIP64, CRC, bounded: default 16,384 entries / 256 MiB archive / 64 MiB entry / 128 MiB total) | Configure limits for EPUB uploads; rejected features (encrypted/split/other methods) handled with clear errors. |
| XML / XHTML / CSS | **Vendored `blood_html`** parser (`packages/android/vendor/blood_html`) for Android EPUB/XHTML + server ingest `spike_reader` text model | No separate `redspine-xhtml` package; server ingest and Android reader currently keep separate copies (copy from spike), so consolidating `epub_text_v1` remains a gap. |
| PDF | **`pkg/pdf`** for page count/structure on the server; **PDFium FFI** (`chromium/8218`, `packages/android/pdfium_shim.c`) for Android rasterization | Implemented (S3 chosen PDFium); server ingest needs page count/structure; PDF rotation/pinch and annotations remain open. |
| Images | **`pkg/image`** (PNG/JPEG/GIF/WebP/BMP/QOI/PPM decoders, resizing, encoders) | Covers/EPUB images; bound pixel counts and memory. |
| UI web | **`redspine_client` shared UI** via **`pkg/ui` + `ui.web`** wasm host (`packages/web`) | Primary Web client at `/view`, also shared with Android; minimal Blood server-rendered fallback HTML/JS remains. |
| UI Android | **`redspine_client` shared shell** + **`pkg/ui` + `ui.android`** surface driver + C23/Vulkan/JNI NDK host (`NativeActivity`, no Java UI screens) | Host/APK build/signing/install implemented (`build-apk.sh`, artifacts); native Blood pairing/reader + thin `RedspineActivity` bridge. |
| Jobs/concurrency/limits | `std.tasks`, channels, `pkg/schedule`, `pkg/ratelimit`, `pkg/cache` | Our durable job table/leases/queue built in Blood on top. |
| Compression | `std.compress` (deflate/gzip/zstd) + `pkg/brotli`/`pkg/lz4`/`pkg/xz`/`pkg/snappy` as needed | Response compression at reverse proxy; archive extraction in worker. |
| CLI | Single **`redspine_server`** binary (`packages/server/src/main.blood`) + Python operational scripts | No multi-call `redspine` CLI; `scripts/backup.py`, `scripts/calibre_import.py` and build/deploy scripts provide operations. |

### 3.2 Gap policy: build → port → FFI (ADR-014)

For every missing capability, in order:

1. **Build it in Blood.** Default for domain logic, API, sync, jobs, reader layout, UI chrome, provider adapters, FTS ranking, archive safety, XHTML/CSS subset, scanner UI. Keep it in a small package with tests and golden vectors.
2. **Port it from Rust/other languages.** When a proven implementation exists, port the algorithm/data model into Blood with its tests, keeping licence notices (`THIRD_PARTY_NOTICES.md`). Initial port candidates: XHTML/HTML5 tokenizer/tree-builder subset (from Rust `html5ever`-style logic or a compact C/Rust parser), EPUB sanitization rules, BM25 ranking, CSS selector/property subset, PDF page-count edge cases (already in `pkg/pdf`), text layout/pagination ideas from Rune (`rune-text`/reader design), URL/IDNA helpers if `std.url` is insufficient.
3. **Wrap an audited/necessary native library via FFI.** Only when building/porting is unreasonable or security demands an audited implementation: libsodium/argon2 for KDF/HMAC, OpenSSL/libcurl for egress TLS, PDFium for rasterization, platform camera/barcode/SAF/Keystore JNI bridges. Each entry in `docs/gap-register.md` names the library, version, licence, ABI, capabilities granted, tests and exit plan.

No "temporary" Rust/Rune dependency in the runtime baseline. Experimental branches may use a donor implementation to generate vectors or compare behavior, but the merged path is Blood + the registered native libraries.

### 3.3 What we knew about Blood v0.0.19 at initial evaluation (2026-12-22; current pin v0.0.28)

*Historical baseline: releases v0.0.20–v0.0.26 have since shipped; M60 (2026-12-30) upgraded to v0.0.28 across v0.0.27+v0.0.28 (AWS-LC, explicit TLS/crypto capabilities, `.Random` seeding) and M42 (2026-12-29) upgraded v0.0.26, M41 (2026-12-27) refreshed 0.0.25, and v0.0.24 split `pkg/ui` into color/motion/gpu helpers noted in [research 15](../research/15-blood-ecosystem-2026-12-27.md). The facts below describe the initial evaluation only.*

Hands-on verification (research 07): checksum-verified Linux archive, compiler ran, native hello binary built in ~0.4 s, public packages fetched and locked, pure-Blood FTS5 probe passed, `@derive(http.Api)` loopback probe passed.

What exists: self-hosting compiler/std, 87 first-party packages including `bsqlite`/`sql.sqlite`, `pkg/http`, `pkg/ui` (desktop/iOS/Android/web), `pkg/zip`, `pkg/xml`, `pkg/pdf`, `pkg/image`, `std.crypto.Argon2` (unaudited).

What is still true and shapes this design: early pre-alpha, no backward compatibility before 1.0; ownership checker has known gaps; `std.crypto`/TLS unaudited; single public release; private-CI non-reproducible archives; `pkg/ui` Android needs manual C23 NDK host packaging; `pkg/xml` is a tokenizer (no XHTML tree builder); `pkg/pdf` has no rasterizer; `pkg/http` client is IPv4-only and lacks transparent decompression; `pkg/http` TLS is unaudited. These are engineering tasks/gaps, not reasons to fall back to Rust.

### 3.4 Compiler pin and upgrade policy

- Pin Blood **v0.0.28** (current; originally v0.0.19) in `.blood-version` and `workspace.blood`, plus CI images; install from the checksummed GitHub archive (or build the compiler from the matching tag when reproducibility is needed). Upgrades such as M42 (2026-12-29) and M41 (2026-12-27) are dedicated commits with lock refreshes and full verification.
- No automatic `blood update` in CI/prod. Upgrades are dedicated commits: bump toolchain + `package.lock`, run `blood check`, `blood test`, `blood lint`, `blood build`, web wasm build, Android APK build, golden vectors, Android/web smoke tests, and `blood bench --compare` before/after; record results.
- Because 0.x releases can break syntax/APIs, budget upgrade time every release; keep package boundaries small and tests dense (`blood test` runs only affected tests, which makes this cheap).

---

## 4. Storage design

### 4.1 Directory layout

```text
REDSPINE_DB (default ./data/redspine.db)   SQL database (WAL + SHM beside it)
REDSPINE_BLOB_DIR (default sibling blobs/) content-addressed storage:
├── sha256/xx/yy/<sha256>          original ebook blobs
├── covers/                        uploaded/provider cover masters
├── cover_variants/<variant>/      server-side thumb/large derivatives
├── uploads/                       in-progress resumable upload chunks
├── source-images/                 allowlisted cached source images (1000-file mtime eviction)
└── acquire-tmp/<request_id>/      IRC/DCC download/extraction scratch (cleaned on completion/error)
stdout/journald                    logs (structured/redacted)
```

Paths in `blobs/` are derived only from hex SHA-256; original filenames are metadata. Configuration is via `REDSPINE_*` environment variables, server flags and DB `app_setting` rows (Options); there are no `config.toml`/`secrets.toml` files in the current build. Provider API keys (Google Books, Hardcover) and IRC settings saved from Options are stored in SQLite `app_setting` (with env-var fallback) and are therefore included in database backups — treat backup artifacts as sensitive. The watched `inbox/` drop folder is **not implemented**; files enter via upload, Android SAF picker, or IRC staging. Backups are produced by `scripts/backup.py --data-dir --out`.

### 4.2 Schema groups (within bsqlite's SQL subset)

Current server tables are defined by the numbered migrations in `packages/server/src/db.blood` (and catalog/sync code); exact names supersede the original sketch. They include:
- `user_credentials`, `web_session`, `pairing_code`, `server_meta`, `catalog_log`; `app_setting` for persisted Options (provider keys, IRC settings).
- Core catalog tables (works, editions, copies, assets, identifiers, claims, personal libraries/shelves) plus `personal_collection`, `personal_collection_item`, `work_metadata_score`, `work_read_status` (migration 15 adds libraries/shelves/facets/ratings; migration 16 adds manual read status).
- Migration 17 adds `work_media_kind` (`book|light_novel|manga|webtoon`), `work_chapter` (ordered chapters with optional asset/source identity) and `user_chapter_progress`; migration 18 adds `source_plugin` (opt-in declarative JSON/HTML source plugins, disabled by default); migration 19 adds `work_source_link` (source series-to-work linkage for add-to-library and chapter refresh).
- `upload_session`, `ingest_stage` (staged imports), `staged_import` (compatibility/legacy shape), `image`, `metadata_cache`, `metadata_claim`, `metadata_lock`, `job`, `acquisition_request` + `acquisition_request_v2`, `sync_archive`.
- Sync personal state/materialized read sets, snapshots, op log and processed ops are managed by `packages/sync-store` + `packages/server/src/sync_api.blood` (`sync_op`, snapshot state, archive; reading/annotation tables in server).
- FTS5 external-content search over works is implemented in Blood (`spike_store`/server search + Blood ranking; G-FTS-RANK closed).

Schema rules: use only bsqlite-supported SQL (no recursive CTE, RIGHT/FULL/NATURAL joins, GLOB/REGEXP/MATCH, custom collations, extra virtual tables, general correlated subqueries, virtual columns); keep queries simple and test each on bsqlite and, where practical, against stock SQLite via the ACID oracle. Identifiers are TEXT UUIDs; timestamps INTEGER ms; JSON columns via JSON1/`std.json`; no recursive CTE-dependent features.

### 4.3 bsqlite discipline

- Use **`sql.sqlite.Open(path, readers: 2-4, busy_ms: 5000, trusted: false, scratch: ...)`** (typed SQL, statement cache) or `bsqlite.Database.open_rw` directly where lower-level control is needed.
- **Durability:** immediately set `PRAGMA synchronous = FULL` on the writer (default `NORMAL` in WAL can lose recent commits on power failure; `bsqlite` flushes every commit under FULL). Use `PRAGMA foreign_keys = ON` (raw bsqlite defaults OFF; `sql.sqlite.Open` sets it ON), `busy_timeout`/`busy_ms=5000`, `journal_mode=WAL`. Do not use `trusted: true` on user-supplied files.
- **Clock:** `bsqlite` defaults to a frozen deterministic wall clock (`2026-12-15T16:00:00Z`); set the real clock explicitly at startup (`Database.set_clock_wall_ns` / `set_zone_offset_s` or equivalents) so `CURRENT_TIMESTAMP` behaves as expected; our own timestamps come from `std.time` anyway.
- **Concurrency:** one writer (capacity-1 writer checkout in `sql.sqlite`) + a small read-only WAL reader pool. Network/parsing never runs inside a transaction. Retry `Busy` with bounded backoff.
- **Admission:** on open, `bsqlite` validates B-trees and schema; do not bypass with trusted paths for untrusted files. After a failed publish, close and reopen.
- **Hash keys:** use `Database.*_with_key` with a key from `std.sys.Random` (or `std.SecureMap` where applicable) when querying data influenced by untrusted input.
- **Migrations:** numbered `.sql`/Blood migrations embedded in `store`; `PRAGMA user_version` or a `schema_migrations` table; apply in a transaction on startup; backup before major upgrades. `sql.migrate` can be used if it fits; migrations are tested on fixture databases and with the ACID oracle.
- **Backup/restore:** implemented as standalone operational scripts `scripts/backup.py` (online SQLite + blob backup/verify/restore with manifest/checksums; tested in the offline gate as `BACKUP_TEST_OK`), not a server CLI/job. (No dependency on external `sqlite3` in production; the oracle harness may use it in tests.)
- **Full-text ranking:** bsqlite FTS5 handles matching (`MATCH`, phrases, prefixes, column scoping, unicode61). Ranking is implemented in Blood (`spike_store` RankConfig/search_works weighted title-author-series ranking over FTS5 candidates), closing gap G-FTS-RANK; D1 p95 measurement is tracked in measurements.
- **SQL verification:** `pkg/bsqlite/oracle` ACID harness + our schema/recovery tests run on dev machines; CI runs in-memory/FTS tests and a smaller file-backed test; periodic full oracle runs.

### 4.4 Blobs, covers, GC

- Blob writes: stream to `tmp/`, SHA-256 via `std.crypto`/`pkg` or ported SHA-256 (non-secret), fsync via `std.sys.Fs`, atomic rename to `blobs/sha256/xx/yy/<hash>`. Existing target → verify and discard temp.
- Reads: asset state + Range/ETag support (implement range parsing in `pkg/http` handler); missing blob marks asset `missing` and raises a health warning.
- GC: the online server keeps blobs append-only (including rejected imports) so online backups stay consistent; `scripts/backup.py gc --data-dir ./data [--dry-run]` reclaims unreferenced asset/cover blobs offline. A scheduled online GC job remains planned.
- Covers/thumbnails: implemented content-addressed covers via `packages/server/src/covers.blood` (provider fetch, URL replace, upload, remove, server-side `thumb`/`large` variants, ETag/304, bounded pixel/byte checks).

---

## 5. Request path, jobs and observed gaps

1. Caddy/nginx terminates TLS, applies body/rate limits/compression, forwards to `127.0.0.1:8080`.
2. Blood `pkg/http` app: request ID, panic/trap mapping to 500 JSON, auth middleware (Bearer device token or HttpOnly admin cookie + CSRF header), body size limits, JSON decode with unknown-field rejection.
3. Handler calls one service; service validates in `core`, then one store transaction: entity + claims + FTS trigger/update + `catalog_log` append or sync op append/materialize + job enqueue. Response built from committed state.
4. Job dispatcher wakes via `std.sync.Channel`/task and runs bounded worker tasks (`std.tasks`); periodic tick via `pkg/schedule`.

**Delivered vs remaining server gaps (as built, 2026-12-27):**
- **Delivered:** strict JSON decode/unknown-field rejection, body caps, problem+json errors, chunked upload with Content-Range, Range/ETag/304/416 asset serving, static `/view` bundle with CSP and legacy `/admin` fallback, cookie/CSRF + Bearer auth, `/auth/me` for both auth modes, native KDF/egress TLS with DNS/IP public-address filtering for source fetches, provider/IRC egress, resumable uploads, catalog cursor pagination, conditional work/import updates and cleanup on delete, backup restore log-epoch rotation, job retry/cancel/dedupe, Web/Android real smoke/live contract suites.
- **Remaining / partial:** generic Idempotency-Key replay (only sync per-`op_id` and pairing single-use), catalog If-Match/428 preconditions (not implemented; `revision` returned in bodies), provider token-bucket/rate-limit persistence (job retry/backoff exists; provider buckets planned), blob GC job, optional inbox watcher, separate IRC worker isolation/process credentials, single-instance assumption unchanged.

**Durable jobs (as built):** table-based `job` queue with states queued/running/succeeded/failed/canceled/waiting_retry, lease/heartbeat, attempts/backoff, dedupe, cancel flags, progress; dispatcher/ticker in `redspine_server` spawns a detached `--job-worker` subprocess, and explicit `POST /api/v1/jobs/run` spawns one-shot `--job-run-id` worker subprocesses (coordination via `<db>.worker.lock` and atomic DB claims). Implemented kinds: `ingest.analyze`, `metadata.enrich`, `cover.fetch`, `acquire.irc`. There is **no** separate `waiting_remote` job sub-state; acquisition uses request states (`queued/searching/awaiting_selection/downloading/import_queued/failed/canceled`). Backup/Calibre are standalone scripts; sync compaction is an HTTP endpoint.

---

## 6. Security model

**Assumptions:** personal/small-household server behind a reverse proxy/VPN; design as if internet-facing.

| Area | Controls |
|---|---|
| Transport | TLS 1.2/1.3 at Caddy/nginx (audited/PROXY); Blood listens on loopback; HSTS/security headers at proxy or middleware. Blood `pkg/tls` is not used in production paths. |
| Outbound TLS | Native TLS backend (OpenSSL/libcurl via FFI) for metadata providers and IRC; certificate validation on, no `InsecureSkipVerify`-equivalent. Track replacing with audited Blood TLS if it matures. |
| Passwords | **Argon2id via audited native FFI (libsodium/argon2)** in production; `std.crypto.Argon2` layer for tests/dev so Blood crypto is exercised; tuned params, per-password salt, constant-time verify. Never log passwords. |
| Device tokens / sessions | 256-bit secrets from OS RNG; only hashes stored (HMAC/SHA-256 via native FFI or constant-time compare); prefix lookup; revocable; web sessions HttpOnly/Secure(conditionally)/SameSite=Strict cookies + persisted CSRF token, 30-day TTL. |
| Web client | Shared Blood Web bundle served at `/view` (legacy `/admin` fallback) with strict CSP (`script-src 'self' 'wasm-unsafe-eval'`; no remote scripts), no device tokens in browser storage. Fallback server-rendered HTML is same-origin with CSP/CSRF. |
| Pairing | Single-use 8-character codes, short expiry, hashed, invalidated on use/new code; native Android pairing screen shows server URL + code for manual entry (QR/cert-fingerprint display not rendered in current UI). |
| Untrusted input | Upload/archive/EPUB/PDF/XHTML/JSON/CSS/HTML all size/depth-bounded; `pkg/zip` bounded reader; custom XHTML/CSS parser fuzzed and corpus-tested; no script execution; remote resources blocked. `std.SecureMap` for untrusted keys. |
| Native/FFI | Native boundaries live in first-party packages with root workspace grants: `packages/egress` (OpenSSL TLS), `packages/server/src/kdf.blood` (libsodium Argon2id), `packages/android` (C23/Vulkan/JNI host, PDFium FFI, Keystore/SAF/MediaStore Java bridge); wrappers tested/fuzzed and listed in gap register. |
| IRC/DCC | Disabled by default; configurable in Options/DB + env (current defaults/prefill exist for public IRC settings, editable/overridable); durable `acquire.irc` job on Landlock-confined subprocess workers with per-job quarantine and retention TTL; persistent ≥10 s search pacing; DCC nick/IP/port/size/deadline policy; safe extraction; TLS through native egress with `irc_verify_tls`/CA toggle. Certificate verification is off by default (`irc_verify_tls=false` when unset) for compatibility with legacy/self-signed IRC servers; enable it with a CA bundle when the server supports verified TLS 1.2+. |
| Files/paths | No user-controlled path components; derived blob names; filename sanitized for display; content-addressed storage; acquisition temp under `blobs/acquire-tmp/<request_id>`. |
| Secrets & logs | Provider/IRC secrets saved from Options live in SQLite `app_setting` (not a separate secrets file), with env-var fallback; they are included in database backups, so protect backup artifacts. Secrets are not returned to the browser (configured booleans only) and are excluded from logs; structured logging with redaction. |
| Supply chain | Pinned Blood compiler version + `package.lock` commit/BLAKE3 pins; no floating Git refs; checksum-verified compiler archive or self-built; dependency review in gap register; no `blood update` in prod. |
| Known residual risk | Blood is pre-alpha: ownership-checker gaps and compiler bugs are an accepted test risk; mitigations: keep core safe/pure, fuzz, run behind proxy, backups, no untrusted unaudited crypto, monitor advisories and pin fixed versions. |

---

## 7. Operations and observability

- **Binary:** single `redspine_server` binary built from `packages/server` (`scripts/build-server.sh`; flags `--port`/`--bind`, env `REDSPINE_DB`/`REDSPINE_BLOB_DIR`/`REDSPINE_WEB_DIR`/`REDSPINE_*`); no multi-call `redspine` CLI. Operational helpers: `scripts/backup.py`, `scripts/calibre_import.py`, `scripts/docker-up.sh`, `packages/android/build-apk.sh`.
- **Web client:** `packages/client` shared UI wrapped by `packages/web` (`ui.web` wasm host + JS/CSS) built to `packages/web/web/surface.wasm`, served from `packages/web/web` or `REDSPINE_WEB_DIR` at `/view` (legacy `/admin` fallback). Release workflow publishes APK/`update.json` on edge/tags.
- **Health:** `/healthz` and `/api/v1/healthz` return `{status:"ok",service:"redspine",version}`. A `/api/v1/view/status` readiness endpoint is not implemented; use the backup script's verification and server logs. `update.json` is a release asset consumed by Android (not a server route).
- **Logs:** structured JSON via `std.Log`/`pkg/log` to stdout, level configurable; job failures include id/kind/attempt with secrets redacted; rotation to systemd/journald/Docker.
- **Metrics:** not v1; `pkg/metrics` (Prometheus) optional later.
- **Deployment:** Docker image/compose (Caddy/nginx reverse proxy with TLS + security headers + compression) and release bundles; data volume defaults to `./data/redspine.db` + sibling `blobs/` (including `source-images/` cache); migrations run at startup in a transaction; backup with `scripts/backup.py` before major upgrades (database backups include `app_setting` provider/IRC secrets — store them securely); no auto-update.
- **Resource targets:** idle RSS ≤ 64 MB, ready ≤ 500 ms, D1 budgets (doc 01 §6.2); measure on the Blood server — research 07 only measured a hello build, not server throughput.
- **Runbook/security docs:** see [OPERATIONS.md](../../OPERATIONS.md) and [SECURITY.md](../../SECURITY.md).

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
| Builds | Server binary, web wasm bundle, Android APK | CI jobs: `blood check`/tests, release build, web build + browser smoke, Android NDK build + emulator install/smoke; compiler version pinned. |

**Quality gates:** `blood check` + `blood test` green (full affected set); golden/fixture checks pass; release server/web/Android artifacts build from a clean checkout; no open P0/P1 data-loss/security bug; budgets measured or explicitly flagged; gap register up to date. (`blood lint` warnings are tracked but not a blocking gate.)

---

## 9. Key risks and mitigations

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Blood compiler/language bugs (pre-alpha, ownership-checker gaps, no back-compat; current pin v0.0.28) | High | Medium–High | Pin compiler version; small packages; `blood test`/property tests/golden vectors; avoid clever compiler features; keep donor implementations for differential tests; scheduled upgrade commits; report bugs upstream; keep backups and rollback binaries. |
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

- Gap register: [`docs/gap-register.md`](../gap-register.md) (v0 maintained through delivery; XHTML parser, FTS BM25 ranking, outbound native TLS, audited KDF FFI, PDFium rasterizer, WebView host, Android host/platform/a11y bridges, text layout, HTTP edge features).
- ADRs: [domain model](../decisions.md#adr-001--work--edition--copy--asset), [evidence-based reading](../decisions.md#adr-002--reading-progress-is-evidence-not-position), [bsqlite/blobs/jobs](../decisions.md#adr-003--bsqlite--content-addressed-blobs--in-process-jobs), [sync protocol](../decisions.md#adr-004--per-user-ops-log-snapshot--compaction-and-log-epoch), [Blood-first](../decisions.md#adr-005--blood-first-reference-implementation-rustrune-are-donorfallback-only), [Android](../decisions.md#adr-006--android-blood--pkgui-android-with-a-blood-native-reader), [WebView](../decisions.md#adr-009--blood-web-admin-on-pkgui-web-with-a-server-rendered-fallback), [gap policy](../decisions.md#adr-014--gap-policy-build-in-blood--port--audited-ffi), [security boundary](../decisions.md#adr-015--security-boundary-reverse-proxy-tls--native-audited-kdftls-egress), [UI policy](../decisions.md#adr-016--blood-pkgui-first-for-web-and-android-ui-rune-only-as-gated-fallback).