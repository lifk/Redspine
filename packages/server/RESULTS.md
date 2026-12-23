# Redspine M2 server core — implementation and verification results

**Date:** 2026-12-22  
**Package:** `redspine_server` at `<repo>/packages/server`  
**Compiler:** `<blood-bin>/blood` (Blood v0.0.19)  
**Verdict:** Runnable loopback HTTP server backed by file-based bsqlite (WAL, synchronous=FULL, FK ON, explicit Blood timestamps), libsodium FFI Argon2id auth, persistent catalog with FTS5 + Blood ranking, pairing + Bearer devices, and `/admin` static/fallback hosting. `blood check`, `blood test packages/server` and the live Python contract test all pass.

---

## 1. What was built

| File | Role |
|---|---|
| `package.blood` | Existing deps/FFI unchanged (`http`, `sql.sqlite`, `sql`, `spike_store`, `spike_sync`, libsodium symbols). Added `.Tty` to `caps`/`test_caps` because `std.os.args` via `std.sys.Host` requires it. |
| `src/main.blood` | CLI/env config, DB open, migrations on startup, loopback `pkg/http` server run. |
| `src/db.blood` | Explicit `now_ms`/`now_s` from `std.time.wall_ns()/1_000_000`, parent-dir creation, product migration 7, `prepare_database` (`spike_store.configure_store` + `apply_migrations` over `spike_store.migrations()` + our migration). |
| `src/kdf.blood` | libsodium FFI boundary: `sodium_init`, `crypto_pwhash_str`, `crypto_pwhash_str_verify`; opslimit 2 / memlimit 64 MiB; `kdf_ready`, `hash_password`, `verify_password`, fixed dummy PHC hash for unknown-user timing work. |
| `src/model.blood` | Wire DTOs (`@derive(std.Json)`, `deny_unknown_fields` + loose twins where needed), validation, RFC 9457 `problem+json` helpers, cookie formatting, RFC 3339 helpers, media-type check. |
| `src/auth_store.blood` | `ServerEnv` service/layer (port, secure-cookie flag, web dir, in-memory per-username login limiter), persistent owner/session/pairing/device DB operations, pairing-code normalization, API role mapping (`admin` to `owner`). |
| `src/catalog.blood` | Persistent work create/list/get/search; UUIDv7 IDs; contributor/contribution/work_search/works/catalog_log insert in one `sql.tx_write`; authors from contributions with `work_search.authors` fallback; FTS5 search via `spike_store.compute_corpus_stats()` + `search_works(q, stats, RankConfig.default())`. |
| `src/static_admin.blood` | Safe single-segment filename allowlist, content types, disk file serving from `REDSPINE_WEB_DIR`, and built-in fallback HTML + same-origin `fallback.js` admin page. |
| `src/api.blood` | `RedspineRoutes` `http.Exchange` layer: routing, body plans, cookie/Bearer auth, CSRF `std.crypto.ct_eq`, handlers, `on_send` security headers/CSP split for API vs admin. |
| `src/kdf_tests.blood`, `src/model_tests.blood`, `src/api_tests.blood` | 14 Blood tests: native KDF, validation/model/static helpers, rate limiter service, in-memory TestServer API flow, pairing/Bearer/device revocation, fallback+real static admin assets, file-backed persistence across close/reopen. |
| `live_test.py` | Python 3 stdlib live contract test; starts the release binary on a temp file DB, runs 78 checks including a real process restart, or tests an existing server with `--base-url`. |
| `Caddyfile.sample` | Sample TLS/reverse-proxy config (not validated; Caddy absent on host). |

### Configuration / CLI

- `redspine_server [--port N | --port=N]` — port defaults to `REDSPINE_PORT` or **8080**.
- `REDSPINE_DB` — default `./data/redspine.db`; missing parent directories are created.
- `REDSPINE_WEB_DIR` — default `packages/web/web` relative to the process cwd; used for `/admin` static assets. Missing/incomplete directory serves the built-in fallback admin page.
- `REDSPINE_SECURE_COOKIE=1|true|yes` — always add `Secure` to the session cookie. Also honors `X-Forwarded-Proto: https` per request for Secure cookies.
- Binds loopback `127.0.0.1` only; TLS is expected at Caddy/nginx.

### Product migration (version 7, applied by `spike_store.apply_migrations`)

- `ALTER TABLE devices ADD COLUMN platform TEXT` and `app_version TEXT`
- `user_credentials(user_id PK -> users, password_hash, updated_at)`
- `web_session(token_hash PK, user_id, csrf_token, created_at, expires_at_s, revoked_at, last_seen_at)` + user index
- `pairing_code(code_hash PK, user_id, expires_at_s, used_at, created_at)` + user index
- `server_meta(key PK, value)`
- `catalog_log(catalog_seq INTEGER PK, entity_type, entity_id, op, revision, changed_at)` + entity index

Startup calls `spike_store.configure_store()` (sets `PRAGMA synchronous = FULL`, `foreign_keys = ON`; WAL/FK/busy timeout come from `sql.sqlite.Open(path, readers: 4, busy_ms: 5000)`), then `spike_store.apply_migrations` with `spike_store.migrations()` + version 7. Tests verify `journal_mode=wal`, `synchronous=2`, `foreign_keys=1`, `busy_timeout_ms=5000`. All persisted timestamps are explicit Blood millisecond values from `std.time.wall_ns()/1_000_000` (session/pairing expiry stored as Unix seconds in `*_at_s`).

### Endpoints implemented

| Method & path | Auth | Behavior |
|---|---|---|
| `GET /healthz`, `GET /api/v1/healthz` | none | `200 {status:"ok",service:"redspine",version:"0.2.0"}`. |
| `GET /api/v1/setup/status` | none | `200 {initialized: bool}`. |
| `POST /api/v1/setup` | none while no user exists | JSON body cap 4 KiB, Content-Type JSON, unknown field 422, malformed 400, validation 422; username trimmed 1..64, no control chars; password 12..256 bytes; Argon2id hash; creates `users(role='admin')` + `user_credentials` + optional `server_meta` in one transaction; `201 {user:{id,username,role:"owner"}}`; `409 already_initialized` after first owner. |
| `POST /api/v1/auth/login`, `POST /api/v1/auth/web-login` | none | JSON body cap 4 KiB; user lookup + libsodium verify (dummy verify for unknown users); 10 failures/60 s per username to `429 rate_limited` + `Retry-After: 60`; uniform `401 invalid_credentials`; creates 256-bit random session token (only SHA-256 hex stored), 128-bit CSRF token (stored), 30-day persistent TTL, `web_session` row; sets `redspine_admin=<token>; Path=/; Max-Age=2592000; SameSite=Strict; HttpOnly` (+ `; Secure` when secure mode); `200 {user,csrf_token,expires_at}`. |
| `GET /api/v1/auth/me` | session cookie | `200 {user,auth:"web_session",expires_at}`; `401 unauthenticated` if missing/invalid/expired/revoked. |
| `POST /api/v1/auth/web-logout` | cookie + `X-CSRF-Token` | `403 csrf_failed`, `401`, `204` with session `revoked_at` set and clearing `Set-Cookie ... Max-Age=0`. |
| `GET /api/v1/works?q=&limit=` | cookie session OR `Authorization: Bearer <device-token>` | `200 {items:[WorkView...],next_cursor:null}`; `WorkView {id,title,authors:[str],revision}`; nonempty `q` uses FTS5 candidates from `spike_store.search_works` in hit order; empty `q` lists non-deleted works ordered `updated_at DESC, id DESC`; limit default 50, clamped max 200, invalid/0 -> 422; authors from contributions with `work_search.authors` split fallback. |
| `POST /api/v1/works` | cookie + CSRF | JSON body cap 32 KiB; `{title,authors,subtitle?,description?}` with unknown fields 422, malformed 400, wrong CT 415; title nonempty <=200, authors 1..50 each nonempty <=100; UUIDv7 id; one transaction inserts work (revision 1, sort_title=lower title), work_search (FTS5 trigger indexes it), contributors + author contributions, catalog_log; `201 WorkView` + `Location: /api/v1/works/<id>`. |
| `GET /api/v1/works/{id}` | cookie OR Bearer | `200 WorkView` or `404 not_found` (only non-deleted). |
| `POST /api/v1/devices/pairing-codes` | cookie + CSRF | Optional JSON `{ttl_seconds?}` (default/max 600 s, >600 or 0 -> 422, cap 4 KiB); 8-char uppercase code from 32-char unambiguous alphabet `ABCDEFGHJKLMNPQRSTUVWXYZ23456789`; SHA-256 hex hash stored; `200 {code,expires_at,qr_payload:"redspine://pair?url=http%3A%2F%2F127.0.0.1%3A<port>&code=<code>"}`. |
| `POST /api/v1/auth/pair` | none | JSON `{code, device:{name,platform,app_version}}`, cap 4 KiB, unknown/nested unknown fields 422; code normalized (trim, uppercase, ignores hyphens/spaces), hashed lookup requires unused and unexpired; bad/reused/expired -> `401 invalid_pairing_code`; creates UUIDv7 device row with `platform`/`app_version`, 256-bit token `sng_<64 hex>` returned once, only SHA-256 hex stored; marks code used; `200 {token, device_id, user:{id,username,role:"owner"}}`. |
| `GET /api/v1/devices` | session cookie | `200 {items:[{id,name,platform,created_at,last_seen_at,revoked_at}]}`, timestamps RFC 3339 UTC; includes revoked devices with `revoked_at` string. |
| `DELETE /api/v1/devices/{id}` | cookie + CSRF | Revokes device row (`revoked_at`) -> `204`; missing/foreign -> `404 not_found`; CSRF missing/wrong -> `403`; idempotent for already-revoked own device. |
| `GET /admin`, `GET /admin/`, `GET /admin/{file}` | none | Serves `index.html` and safe single-segment allowlisted assets from `REDSPINE_WEB_DIR` (`index.html`, `*.js`, `*.wasm`, `*.wgsl`, `*.css`, `*.png`, `*.svg`), correct Content-Types, `Cache-Control: no-cache`; rejects `..`, dot-leading names, slashes/encoded traversal, unknown extensions (404/400); missing/incomplete web dir serves built-in fallback HTML + same-origin `/admin/fallback.js` with login/setup/works/add-work/logout using cookie + `X-CSRF-Token`. |

**Security headers:** API responses: `X-Content-Type-Options: nosniff`, `Cache-Control: no-store`, `Referrer-Policy: no-referrer`, `X-Frame-Options: DENY`, `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'`, `X-Redspine-Api: v1`. Admin routes: `nosniff`, `Referrer-Policy: no-referrer`, `X-Frame-Options: DENY`, `Cache-Control: no-cache`, and `Content-Security-Policy: default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; connect-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'`.

**Body caps:** route bodies are buffered up to the server 1 MiB global limit and application caps are enforced before parsing (setup/login/pair 4 KiB, logout 1 KiB, works POST 32 KiB, pairing codes 4 KiB), returning RFC 9457 `application/problem+json` `413 payload_too_large` with security headers. Requests above the 1 MiB global parser limit still receive pkg/http's parser-level plain 413 (same v0.0.19 limitation as N1).

---

## 2. Commands and outputs

Run from `<repo>` with `export PATH=<blood-bin>:$PATH`:

```sh
blood check
# ok: check
# real 0m4,581s

blood test packages/server
# ok listed=0 picked=14 executed=8 passed=14 failed=0 skipped=0 refused=0 cached=6
# real 0m5,722s

blood build --release redspine_server.main -o <tmp>/redspine-server
# ok: built redspine_server.main -> <tmp>/redspine-server
# real 0m2,756s
# -rwxr-xr-x 1 luis luis 6291776 dic 22 23:44 <tmp>/redspine-server
```

`blood lint packages/server` runs with no lint errors but reports warnings/advice in our code and deps (`silent_catch` wrappers for fallible random/IPC wrappers, `needless_clone` mostly in tests, `swappable_str_params`, unused `needs` reading in `run_server`); it is not a gate and was not made clean.

### Live contract test

```sh
python3 packages/server/live_test.py --binary <tmp>/redspine-server --port 18082
# real 0m0,809s
# SUMMARY: 78 passed, 0 failed
```

Full output:

```text
PASS healthz 200 json
PASS healthz security headers
PASS api healthz 200
PASS setup status uninitialized
PASS setup rejects short password 422
PASS setup rejects blank username 422
PASS setup rejects unknown field 422
PASS setup malformed json 400
PASS setup wrong content type 415
PASS setup oversized body 413 problem+json
PASS setup creates owner 201
PASS setup status initialized
PASS setup closed after initialization 409
PASS login wrong password 401 uniform
PASS login unknown user 401 uniform
PASS login unknown field 422
PASS login malformed 400
PASS login wrong content type 415
PASS login 200 cookie + body
PASS login Set-Cookie flags
PASS web-login alias + X-Forwarded-Proto Secure cookie
PASS me without cookie 401
PASS me forged cookie 401
PASS me with cookie 200
PASS works GET unauthenticated 401
PASS works GET empty catalog
PASS works POST without CSRF 403
PASS works POST wrong CSRF 403
PASS works POST wrong content type 415
PASS works POST malformed 400
PASS works POST unknown field 422
PASS works POST empty title 422
PASS works POST empty authors 422
PASS works POST small valid 201
PASS works POST valid 201 WorkView
PASS works POST second valid 201
PASS works POST oversized body 413 problem+json
PASS works list limit=2 ordered recent first
PASS works list includes authors
PASS works FTS5 search title finds work
PASS works FTS5 search author finds work
PASS works FTS5 search miss empty
PASS works invalid limit 422
PASS work get by id 200
PASS work get missing 404
PASS pairing code POST without CSRF 403
PASS pairing code created
PASS pair bad code 401 invalid_pairing_code
PASS pair unknown nested field 422
PASS pair creates device token
PASS pair code single-use 401
PASS Bearer works GET 200
PASS Bearer forged token 401
PASS Bearer work get by id 200
PASS devices list includes paired device
PASS admin fallback 200 html
PASS admin CSP allows wasm host and inline styles
PASS admin security headers
PASS admin fallback.js 200 javascript
PASS admin unknown extension 404
PASS admin traversal rejected
PASS logout without CSRF 403
PASS restart: session persists
PASS restart: works persist and list
PASS restart: FTS5 search works after reopen
PASS restart: setup still initialized
PASS restart: device Bearer token persists
PASS logout with CSRF 204 + clearing cookie
PASS me after logout 401
PASS re-login after restart works
PASS device delete without CSRF 403
PASS device delete 204
PASS revoked device Bearer token 401
PASS devices list shows revoked_at
PASS unknown route 404 problem+json
PASS wrong method 405 + Allow
PASS login rate limit 429 after 10 failures
PASS server log has no passwords/secrets
SUMMARY: 78 passed, 0 failed
```

The live test covers health/headers, setup validation/creation/lock, login failure/validation/cookie flags/Secure via `X-Forwarded-Proto`, `/auth/me`, forged cookie, CSRF failures, work create/list/search/miss/by-id/limits/caps, oversized bodies returning problem+json 413, pairing code creation/bad code/single-use/device token, Bearer works/by-id/forged/revoked, device list/delete/CSRF, admin fallback HTML/JS/CSP/traversal/unknown asset, logout/CSRF/clear cookie, unknown route 405/404, rate-limit 429, restart persistence of session/works/FTS5/setup state/device token, and no password/token leakage in server log.

### Blood tests (14 passed)

- `kdf_tests.blood`: libsodium Argon2id hash prefix `$argon2id$`, verify correct/incorrect, unique salts, dummy hash rejection.
- `model_tests.blood`: media-type parsing, cookie flags/Secure/rejection of injection, RFC 9457 problem shape, setup/login/work/pair validation bounds, RFC 3339 formatting, static filename/content-type allowlist, in-memory login limiter (10 failures/60 s + clear).
- `api_tests.blood`:
  - full in-memory `http.TestServer` flow: setup/login/me, CSRF, works create/list/FTS5 title+author search/by-id/validation/oversized 413, logout;
  - pairing + Bearer works + device list/delete/revocation;
  - static admin fallback and real MemFs bundle assets + CSP/content-types/traversal;
  - file-backed SQLite temp DB: pragmas (WAL, synchronous=FULL, FK ON, busy 5000), migration version 7 applied then no-op on reopen, setup/session cookie/works/FTS5 search/device token all survive process/DB close and reopen.

---

## 3. Limitations and gaps

1. **No `/api/v1/sync/*` endpoints** — intentionally out of scope (sync-store worker owns persistence/endpoints). `catalog_log` and `server_meta` are created and `catalog_log` is appended on work creation so the parent can wire sync catalog deltas.
2. **Login/auth semantics:** per this task, both `/api/v1/auth/login` and `/api/v1/auth/web-login` create web-session cookies. Design doc 07 `2.2's device-password-login response (`token`, `device_id`) is not implemented; Android-style devices are onboarded via pairing codes today. `/api/v1/auth/me` returns the web-session shape; there is no Bearer `/me` response shape or `/api/v1/auth/logout` device route yet.
3. **Pairing format/status:** code is 8 characters with no hyphen (alphabet excludes I/O/0/1) rather than the doc example `K7QM-4PXA`; pair input ignores hyphens/spaces and uppercases. `POST /api/v1/devices/pairing-codes` returns `200` (not 201) with QR payload for `http://127.0.0.1:<port>` and no TLS certificate `fp` parameter. Multiple unused codes per user are not automatically invalidated when a new one is issued.
4. **Rate limiting:** in-memory fixed-window 10 failures/60 s per trimmed username in a single process; resets on restart; no per-IP bucket or persistence. Unknown-user logins run libsodium verify against a fixed dummy PHC hash for roughly constant work.
5. **Global body limit:** requests above pkg/http's 1 MiB `max_body` receive the parser-level plain 413 (no problem+json/security headers) before the handler; endpoint caps up to that limit return proper `413 payload_too_large` problem+json.
6. **KDF/FFI:** production auth requires system libsodium (`-lsodium`, present here). Argon2id uses opslimit 2 / memlimit 64 MiB; load/timing tuning under concurrency was not benchmarked beyond the live run (`live_test.py` total ~0.81 s including restart and 10 rate-limit failures). If libsodium init/hash fails, setup/login return `500 internal_error` with a clear detail (no in-memory or Blood KDF fallback).
7. **Trusted proxy header:** `X-Forwarded-Proto: https` is trusted unconditionally for Secure cookies. Run behind Caddy/nginx or use `REDSPINE_SECURE_COOKIE=1`. Inbound TLS is not terminated by the Blood server.
8. **Static admin:** `packages/web/web` bundle is not produced in this package (web worker owns it); default path is relative to cwd. All admin static assets use `Cache-Control: no-cache` (no hashed-name immutable caching, ETag or Range yet). Only single-segment basenames in the allowlist are served; unknown assets/directories 404. Fallback page is minimal same-origin JS/CSS (login, setup, works list, add work, logout) and requires a login to obtain the in-memory CSRF token; after browser reload it shows the login form again rather than recovering the CSRF token (CSRF token is deliberately not persisted in browser storage).
9. **Catalog scope:** minimal M2 `WorkView` (id/title/authors/revision) only; no subtitle/description in responses, editions/copies/genres/tags/images/scan/lookup/upload endpoints, no PATCH/DELETE/merge, no duplicate suppression, no default genre seeding. `GET /api/v1/works` ignores unknown query params; limit >200 is clamped; `q` uses AND-only token search via spike_store ranking (Unicode/diacritic/folding limitations inherited from D1).
10. **List ordering tie-break:** created works with identical millisecond `updated_at` order by `id DESC` per the required contract; UUIDv7 random bits mean two works created in the same millisecond may not reflect creation sequence.
11. **Sessions/tokens:** only SHA-256 hex hashes of 64-hex session tokens / `sng_<64 hex>` device tokens / pairing codes are stored; CSRF token is stored raw in `web_session` as specified. No admin session-listing/revocation endpoint, no session rotation beyond creating a new session on each login. Login timestamps/session expiry use Unix seconds in `expires_at_s`; response `expires_at` is RFC 3339 UTC.
12. **Operations:** no backup/restore endpoint, no job queue endpoints, no graceful signal handling beyond default process stop, no structured access logs/request IDs (N1 also lacked these); server is single-process with one bsqlite writer plus 4 WAL readers.
13. **Reverse proxy:** `Caddyfile.sample` was not validated because Caddy is not installed on this host.
14. **lint:** warnings noted above; `blood check` and tests are clean.


---

## M2 sync endpoint integration (2026-12-23)

`packages/server/src/sync_api.blood` wires `redspine_sync_store` into the real server (package dep added with caps `[.Clock, .Fs, .Stdio]`):

| Route | Auth | Behavior |
|---|---|---|
| `POST /api/v1/sync/ops` | device Bearer only; body `device_id` must equal token device | Strict `decode_ops_body`; loads/replays the user's bsqlite log, pushes to S6 `Server`, persists accepted + synthetic conflict-copy ops transactionally via `persist_push_from_server`; returns sync push JSON (200) or problem+json for 400/403/409/413/415/422. |
| `GET /api/v1/sync/ops?after=&limit=&types=&log_epoch=` | Bearer or web cookie | `load_pull_page`; 200 pull page or 410 `cursor_expired`; old `log_epoch` → 409 `epoch_mismatch`. |
| `GET /api/v1/sync/snapshot` | Bearer or web cookie | Envelope with `snapshot_seq`, `catalog_seq`, `min_retained_seq`, `log_epoch`, server time/HLC, `catalog` (works summary + `genres: []`), `assets` (from DB), and `personal` from `redspine_sync_store.encode_personal_state`; `ETag` = state hash + catalog seq, `If-None-Match` → 304. |
| `GET /api/v1/sync/catalog?after=&limit=` | Bearer or web cookie | Reads `catalog_log` changes with current WorkView data (or `data:null` if missing) and `next_cursor`/`has_more`. |
| `GET /api/v1/sync/status` | Bearer or web cookie | `personal_seq`, `catalog_seq`, `min_retained_seq`, `min_retained_catalog_seq`, `log_epoch`, `server_time`, `server_hlc`. |

Server-wide `log_epoch` is lazily created as a UUIDv7 in `server_meta(key='log_epoch')`. Devices come from active `devices` rows; assets come from `assets` rows with `coord_total IS NOT NULL` (ready vs deleted flag) so future ingest-created assets work unchanged. `load_sync_server` aligns `srv.now_ms`/clock to the Blood wall clock so current-era client HLCs pass the S6 ±24h skew check.

### Sync live verification

```sh
python3 packages/server/live_sync_test.py --binary <tmp>/redspine-server --port 18083
# SUMMARY: 54 passed, 0 failed   (transcript: packages/server/evidence/sync-live.log)
```

Covers two paired devices, all 11 op types, duplicate/rejected replay, concurrent edit-vs-delete conflict copy, pull pagination/filter/410, snapshot personal state + ETag/304, catalog sync, epoch 409, validation/limits, revoked device, and full state persistence across a real server restart. Root `scripts/verify-m2.sh` runs all M2 checks: **PASS=13 FAIL=0**.

Sync-phase limitations: push accepts Bearer only (web cookie is read-only for sync); asset rows must exist (no ingest/upload API yet — the test seeds one asset row directly); `load_server_catalog` replays the full log per sync request (no cache); compaction metadata only (no archive/row deletion or snapshot `state_json` materialization/gzip); snapshot catalog works are WorkView summaries, not full WorkDetail; `catalog_log` records work creation only; `min_retained_catalog_seq` is 0 and genres are empty.


---

## Metadata lookup route (2026-12-23)

Added `packages/server/src/metadata_api.blood` and `Dep { name: "redspine_metadata", allow_ffi: true, ... }`; `RedspineRoutes` now also needs/wires `redspine_egress.TlsNative` + `std.mem.Arena` (provided in `main.blood` and server tests).

- `GET /api/v1/metadata/lookup?q=<title>&author=<author>&isbn=<isbn>&limit=<n>` — requires web session cookie or device Bearer token. `isbn` takes precedence; otherwise title/author search (`limit` 1..10, default 5). Calls `redspine_metadata` (OpenLibrary over OpenSSL TLS egress with system trust store) and returns `{candidates:[{source,source_ref,title,subtitle,authors,publish_year,publishers,isbn13,cover_id,cover_url}]}`. Never creates catalog works. 422 `invalid_isbn`/`validation_failed`; 502 `provider_unavailable`/`provider_error`.
- Verified by `python3 packages/server/live_metadata_test.py --binary <tmp>/redspine-server --port 18084` → **METADATA_LIVE_TESTS passed=11 failed=0** (transcript `packages/server/evidence/metadata-live.log`), plus server's existing 14 Blood tests, 78 contract checks and 54 sync checks.
- Limitation: live network lookup per request, no cache/job/claims persistence yet; handler blocks the connection worker for up to the 10 s provider timeout (acceptable for M2 loopback; move to job/worker pool in M3).

---

## Upload → ingest → asset pipeline (2026-12-23)

Migration 8 adds `upload_session` and `staged_import`; `src/uploads.blood` wires resumable uploads, synchronous analysis with `spike_reader` (EPUB) and `pkg/pdf` (PDF), staged review/edit, atomic approval into work/edition/copy/asset rows and content-addressed blobs under `REDSPINE_BLOB_DIR` (default `<db-dir>/blobs`). New deps: `spike_reader`, `zip`, `pdf` (all workspace/Blood packages) and `ServerEnv.blob_dir()`.

Routes: `POST /api/v1/uploads`, `PUT/DELETE /api/v1/uploads/{id}`, `POST /api/v1/uploads/{id}/complete`, `GET /api/v1/imports`, `GET/PATCH /api/v1/imports/{id}`, `POST /api/v1/imports/{id}/approve|reject`, `GET /api/v1/assets/{id}/file`. Write routes accept cookie+CSRF or device Bearer; read routes accept cookie or Bearer.

Verification (run from repo root with `PATH=<blood-bin>:$PATH`):

```sh
blood check packages/server
# ok: check
blood test packages/server
# ok listed=0 picked=14 executed=8 passed=14 failed=0 skipped=0 refused=0 cached=6
python3 packages/server/live_ingest_test.py --binary <tmp>/redspine-server --port 18089
# INGEST_LIVE_TESTS passed=47 failed=0   (packages/server/evidence/ingest-live.log)
python3 packages/server/live_sync_test.py --binary <tmp>/redspine-server --port 18083
# SUMMARY: 59 passed, 0 failed   (now uploads mini.epub and approves the asset; no direct SQL seed)
```

`live_ingest_test.py` covers chunked upload (3 chunks), wrong-offset conflict with `next_offset`, EPUB analysis (704 code points, 4 spine items, `epub_text_v1`, text-model hash, OPF title/language/identifier), author PATCH, approve new, catalog visibility, byte-exact asset download via cookie and Bearer with ETag, catalog sync, duplicate upload, second EPUB approved into an existing work (revision 2), PDF 1-page/2-page analysis with fixed_pages, reject/cancel flows, encrypted/corrupt/unsupported failure states, checksum mismatch, restart persistence, blob/temp-file checks and secret-free log. Details and limits: `docs/measurements/M3-ingest.md`.

---

## Reading APIs, work detail/delete, asset ranges (2026-12-23)

- `GET /api/v1/works/{id}` returns `WorkDetail` (work + editions/copies/assets metadata) via `src/detail.blood`; `DELETE /api/v1/works/{id}` soft-deletes work/editions/copies/assets and appends a catalog delete event.
- `GET /api/v1/works/{id}/reading`, `GET /api/v1/annotations`, `GET /api/v1/reading/overview` in `src/reading_api.blood` derive per-user progress/positions/annotations/overview from the replayed sync `Server` state (read-only).
- `GET/HEAD /api/v1/assets/{id}/file` now supports ETag/If-None-Match→304, If-Range, single Range (start-end/start-/suffix) → 206 Content-Range, invalid → 416, HEAD Content-Length with empty body.
- Verification: `live_ingest_test.py` **57/57**, `live_sync_test.py` **63/63** (including Range/HEAD/304, work detail, work reading view, annotations filters, reading overview, delete + catalog delete event). Details: `docs/measurements/M4-reader.md`.

---

## Metadata cache, claims/locks and durable job queue (2026-12-23)

- **Migration 9** (`metadata_cache_claims_jobs`): tables `metadata_cache` (key/kind/query/outcome/response_json/fetched_at/expires_at/hit_count), `metadata_claim` (entity/field/value_json/source_kind/source_name/source_ref/confidence/fetched_at; unique per source_ref), `metadata_lock`, and `job` (state queued/running/succeeded/failed/canceled/waiting_retry, payload/result JSON, attempts/max_attempts, dedupe_key, priority/progress, run_after/lease_until, cancel_requested, timestamps) with state/priority and dedupe indexes.
- **Metadata lookup cache:** `GET /api/v1/metadata/lookup` now goes through `metadata_lookup_cached` (normalized lowercased query key; ISBN key; positive TTL 24 h; empty-result TTL 5 min; hit_count increment; expired rows deleted) and returns `X-Redspine-Metadata-Cache: hit|miss`, `X-Redspine-Metadata-Outcome: ok|empty`, and `X-Redspine-Metadata-Cache-Key`. Offline tests/dev can set `REDSPINE_METADATA_FIXTURE=1` for a deterministic fixture provider (including a no-match ISBN/query).
- **Claims, locks, review and enrichment (`src/metadata_store.blood`):** every work create/patch and new import approval writes user claims and locks title/authors (plus provided subtitle/description); `GET /api/v1/works/{id}/metadata` returns fields `title/subtitle/authors/description/first_published` with current value, lock state, derived `needs_review` and all claims (source kind/name/ref, value_json, confidence, fetched_at). `POST /api/v1/works/{id}/metadata/enrich` runs lookup, records provider claims, auto-fills only empty unlocked fields, and returns `{job, metadata}`; `.../accept` applies a chosen claim + locks, `.../lock` toggles a field lock. Resolution never silently replaces non-empty unlocked values.
- **Durable jobs (`src/jobs.blood`):** `metadata.enrich` jobs enqueue with dedupe key `metadata.enrich:<work_id>`, lease, exponential retry (`waiting_retry`), expired-lease reclaim, cancel and manual retry. Routes: `GET /api/v1/jobs?state=&limit=`, `POST /api/v1/jobs/run`, `POST /api/v1/jobs/{id}/cancel`, `POST /api/v1/jobs/{id}/retry`. Enrichment currently executes inline for interactive UI feedback; the queue is durable for background/worker use.
- **Verification:** `blood check packages/server` OK; `blood test packages/server` → **15/15** (including `metadata cache, claims, locks, enrichment and durable job queue`); offline gate `scripts/verify-m2.sh` → **PASS=17 FAIL=0**; live contract **78/78**, sync **63/63**, ingest **62/62**; Web admin real browser smoke exercises lock/unlock, fixture re-enrich, claims, Jobs screen (`WEB REAL SMOKE OK`).
- **Limits:** only OpenLibrary + fixture providers; no background scheduler loop (jobs run via enrich request or `/jobs/run`); cache/claim storage has no sweeper beyond lazy expiry; no jobs UI pagination/filter beyond `state`/`limit`; no cover/assets/tags/series metadata yet.

---

## Cover image pipeline (2026-12-23)

- **Migration 10** (`cover_images`): content-addressed `image` table (id, sha256 unique, media_type, byte_size, width, height, source, origin_url, created_at) and `works.cover_image_id`.
- **Fetch/storage (`src/covers.blood`):** metadata enrichment stores the first available provider cover for a work with no cover yet. Only allowlisted `https://covers.openlibrary.org/...` URLs are fetched over verified OpenSSL TLS egress (max 2 MB, timeouts, no arbitrary hosts/paths); fixture mode uses an embedded `fixture://` PNG. Bytes are magic-sniffed (PNG/JPEG/WebP), SHA-256 content-addressed and stored under `<blob_dir>/covers/<sha>`; the image row and `works.cover_image_id` are committed together with revision bump + catalog_log event.
- **Work responses:** `WorkView` list/search/get and `WorkDetail` include `cover_image_id` and `cover_url` (`/api/v1/images/{id}/cover` when present, else empty).
- **Serving:** `GET /api/v1/images/{id}/cover` requires web session cookie or device Bearer (401 otherwise), returns 404 for unknown/missing, `Content-Type` from stored media_type, `ETag: "sha256:<sha>"`, `Cache-Control: private, max-age=86400` and `If-None-Match` → 304 (the generic API no-store header is skipped for this route).
- **Verification:** server tests **15/15** (metadata test asserts cover stored from fixture, 886-byte PNG body, ETag/304, 401 unauth, 404 unknown, work list cover fields, and non-allowlisted URL rejection); offline gate **PASS=17 FAIL=0**; Web real browser smoke waits for a loaded `#covers img` from `/api/v1/images/<id>/cover` on both Library and Dashboard.
- **Limits:** first successful cover is kept (no replace/remove or user upload yet); no embedded EPUB/PDF cover extraction, resizing or size variants; only OpenLibrary/fixture cover URLs; no cover fetch retry job/backoff.

---

## Cover management, embedded cover extraction and retry jobs (2026-12-23)

- **Management API:** `POST /api/v1/works/{id}/cover` (write auth + CSRF) accepts `{"url":"https://covers.openlibrary.org/..."}` for forced replace or `{"from_provider":true}` to search providers and take the first usable cover; `DELETE /api/v1/works/{id}/cover` clears the selection. Both return updated `WorkDetail`; invalid hosts return 422 `cover_invalid_url`, transient failures return 502 and schedule a retry job.
- **Embedded covers on import:** `spike_reader.epub.extract_cover` finds EPUB3 manifest `properties="cover-image"`, EPUB2 `<meta name="cover">`, manifest id/href containing "cover", or guide cover reference. PDF extraction reads first-page (up to 4 pages) XObject images with `/DCTDecode` JPEG streams. Upload analysis stores the candidate sha/media type in `staged_import.analysis_json` and the cover blob under `covers/`; approval attaches it to the new/existing work when the work has no cover (source `embedded`). PDF analysis now uses `quick_page_count + collect_pages_strict` instead of `check_doc` so valid PDFs with DCTDecode images are accepted.
- **Bounded cover retry/backoff:** `cover.fetch` durable jobs store `{work_id,url}` payload, max_attempts 3, dedupe key `cover.fetch:<work_id>`. Transient failures (network/timeout/HTTP 408/429/5xx) re-queue with `waiting_retry⟧ + `run_after = now + 1000*attempts^2` ms (1 s then 4 s), final attempt fails; invalid URLs/working covers finish deterministically.
- **Verification:** server tests **16/16** (new cover management + backoff test asserts provider fetch, 886-byte PNG, remove, forced replace, allowlist 422, CSRF 403, 1 s/4 s retry delays, 3-attempt failure cap, and successful `cover.fetch` job); `live_ingest_test.py` **70/70** (EPUB cover PNG 886 B and PDF DCTDecode JPEG 741 B extracted, attached on approval, served byte-exact); offline gate **PASS=17 FAIL=0**.
- **Limits:** only first-page/first-four-page JPEG PDF images; no Flate/JPX image conversion, no embedded cover from existing works retroactively, no user binary upload/resizing, no cover fetch cancellation beyond job cancel.

---

## Background ingest analysis and conservative EPUB auto-approve (2026-12-23)

- **Migration 11** (`ingest_stage`): new staged-import table with `auto_approve` and `state` including `awaiting_analysis`; existing `staged_import` rows copied into `ingest_stage`, and upload/import APIs now read/write `ingest_stage`.
- **Async complete:** `POST /api/v1/uploads/{id}/complete` buffers JSON body (`{"auto_approve":true|false}`, default from `REDSPINE_INGEST_AUTO_APPROVE`), creates an `awaiting_analysis` stage and enqueues a durable `ingest.analyze` job (max 3 attempts, dedupe key per stage) returning `{staged_import_id,state:"awaiting_analysis",job_id,...}`. `main.blood` runs `BackgroundJobsTicker` every 500 ms with up to 4 jobs/tick via `job_run_all`, so queued analysis completes without client calls to `/jobs/run`.
- **Analysis job (`jobs.blood`):** `ingest.analyze` decodes `IngestAnalyzePayload{staged_import_id}` and calls `ingest_process_staged`; missing stage/blob return errors for exponential retry, invalid EPUB/PDF/format failures mark the stage `failed` with the job succeeding and reporting the stage state, and successful analysis yields `needs_review` or auto-`approved`.
- **Auto-approve rules:** only when requested/env-enabled, EPUB format with embeddable complete metadata (non-empty title and authors), and no active work with the same normalized title + author set; otherwise the import stays `needs_review`. Auto-approval reuses the normal approval path (work/edition/copy/asset, embedded cover attach, catalog log).
- **Import job fields:** import detail and list include `job_id/job_state/job_error/job_progress` from the latest ingest job for the stage.
- **Verification:** `blood check` OK; `BLOOD_NO_VERDICT_CACHE=1 blood test packages/server` → **17/17** (new test covers `ingest.analyze` retry backoff 1→2→3 attempts, `run_after` gating, cancel, retry); `live_ingest_test.py` → **78/78** (async complete awaiting_analysis + job id, import detail job state, `/jobs/run`, background ticker auto-approve with embedded PNG cover 886 B served byte-exact, jobs API lists succeeded ingest.analyze, duplicate title/author despite different bytes stays needs_review); offline gate **PASS=17 FAIL=0**.
- **Limits:** single in-process ticker (no cross-process job leasing); conservative auto-approve (PDFs and missing/conflicting metadata stay for review); Web client polls import state for a bounded window rather than receiving push progress.

---

## Local cover image upload (2026-12-23)

- **Route:** `POST /api/v1/works/{id}/cover/upload` (write auth + CSRF) reads raw image bytes from the buffered request body; server-wide `max_body` raised from 1 MiB to 4 MiB so the 2 MB handler cap can be reached, while JSON handlers keep their own 32 KiB/4 KiB caps. Empty body → 422 `validation_failed`; > 2 MB → 413; non PNG/JPEG/WebP magic → 422 `cover_invalid_image`; unknown work → 404.
- **Storage:** reuses `cover_store_bytes` with source `upload`, forced replace (`replace=true`), content-addressed blob under `covers/`, image row, work cover id + revision bump and catalog upsert log.
- **Verification:** `blood test packages/server` → **17/17** (cover test asserts no-CSRF 403, PNG upload 200 + served 886 B PNG, invalid bytes 422, empty body 422); `live_ingest_test.py` → **83/83** (JPEG upload replaces existing embedded PNG cover id, served JPEG byte-exact, invalid bytes 422, CSRF 403, unknown work 404); `live_sync_test.py` updated to await background ingest analysis → **63/63**; offline gate **PASS=17 FAIL=0**.
- **Limits:** no resize/variants/crop; JPEG/WebP dimensions not parsed; old image rows/blobs retained.

## Physical copies: add and edit copy metadata (2026-12-23)

- **Add copy:** `POST /api/v1/works/{id}/copies` (write auth + CSRF) creates a physical edition (binding allowlisted, default hardcover) + physical copy when `edition_id` is omitted, or adds a copy to an owned edition; accepts location (≤200), ownership_status, condition and notes (≤2000), bumps work revision/catalog log and returns `201 WorkDetail`.
- **Edit copy:** `PATCH /api/v1/copies/{id}` (write auth + CSRF) updates ownership_status, condition, location and notes (empty clears location/notes to null), validates enums/lengths, bumps copy + parent work revision and catalog log and returns `WorkDetail`. Empty body 422, invalid values 422, unknown copy 404, missing CSRF 403.
- **WorkDetail:** `CopyDetail` adds `notes` (nullable string).
- **Verification:** `blood test packages/server` → **17/17** (cover test extended with add copy, copy patch, revision bump, validation, CSRF and 404 checks); `live_ingest_test.py` → **89/89**; offline gate **PASS=17 FAIL=0**.
- **Limits:** no copy deletion, acquisition price/date/lent-to tracking or edition binding edit; Web copy edit form only targets physical copies.

## Borrower tracking on copies (2026-12-23)

- **API:** `CopyDetail` adds `lent_to`; `POST /api/v1/works/{id}/copies` and `PATCH /api/v1/copies/{id}` accept optional trimmed `lent_to` (≤100 chars, empty clears); PATCH clears `lent_to` automatically when `ownership_status` changes away from `lent` without an explicit `lent_to`. Empty patch includes `lent_to` in the required-one-of check.
- **Verification:** `blood test packages/server` → **17/17**; `live_ingest_test.py` → **90/90** (lent_to set with lending patch, then cleared when ownership returns to owned + Desk location); offline gate **PASS=18 FAIL=0**.
- **Limits:** no due dates/lending history/borrower contacts; `lent_at` remains unused.

---

## IRC acquisition worker, inbox-to-import and mock TLS tests (2026-12-23)

- **Migration 12 (`acquisition_request`)** with durable states (`queued/searching/downloading/import_queued/failed/canceled`), query/author, configured server/channel/bot snapshot, selected/result JSON, error, job id and staged import id.
- **API:** `POST/GET /api/v1/acquisition/requests`, `GET /api/v1/acquisition/requests/{id}`, `POST .../{id}/cancel` and `POST .../{id}/retry` (write auth + CSRF for mutations; 503 `acquisition_not_configured` when `REDSPINE_IRC_HOST` is unset; 409 for invalid cancel/retry states).
- **Worker (`acquire.irc`):** new `acquire.blood`, `acquire_protocol.blood`, `acquire_extract.blood` implement IRC line/NAMES/search-result/DCC parsing, DccPolicy (sender in channel+elevated, port ≥1024, size cap, public IP or explicit loopback test flag), TLS IRC session via `redspine_egress` raw stream, DCC TCP receive with bounded deadlines, direct ebook or safe single-entry ZIP extraction, content-addressed blob storage and `ingest_stage` (`awaiting_analysis`) + `ingest.analyze` enqueue. Job branch retries retryable failures with backoff and marks fatal failures immediately.
- **Config:** `REDSPINE_IRC_HOST`, `PORT`, `CHANNEL`, `BOT`, `NICK`, `CA_FILE`, `TIMEOUT_MS`, `ALLOW_LOOPBACK` (test only).
- **Verification:** `blood test packages/server` → **18/18** (new protocol/policy test + API config/auth checks); `live_acquire_test.py` → **22/22** with `mock_irc_tls.py` TLS IRC + DCC loopback server (MOCK_OK, search/echo/DCC, import needs_review with 704 units, approved asset byte-exact, jobs listed); offline gate includes `server_live_acquire` → **PASS=19 FAIL=0**.
- **Limits:** first allowed result only; no IRC auth/SASL/IPv6/proxy; single ticker worker; no result picker or auto-approve; tested against mock TLS local server only.

---

## Google Books metadata provider in cached lookup/claims (2026-12-23)

- **Pipeline:** `metadata_lookup_cached` now calls `lookup_isbn_all`/`lookup_search_all` (OpenLibrary + Google Books, per-provider fallback). Offline `REDSPINE_GOOGLEBOOKS_FIXTURE=1` (alone or combined with `REDSPINE_METADATA_FIXTURE=1`) supplies deterministic Google Books candidates; `REDSPINE_GOOGLEBOOKS_FIXTURE` and `GOOGLE_BOOKS_API_KEY` pass through Docker Compose.
- **Claims/accept:** enrichment records claims for up to 6 combined candidates; new server test confirms Google Books title/subtitle/authors/first_published claims, cache hit headers, automatic empty-field apply and accepting `provider:googlebooks` updates the work title to `Dune`.
- **Covers:** `covers.blood` now allowlists `https://books.google.com/books/content?` URLs with strict `id=` + character validation and stores covers with source `googlebooks`; invalid Google cover URLs are rejected without network.
- **Verification:** `blood test packages/server` → **19/19** (new Google Books fixture pipeline test; cover test adds invalid Google cover URL rejection); `live_metadata_test.py` → **11/11**; offline gate **PASS=19 FAIL=0**.
- **Limits:** Google Books unauthenticated quota can return HTTP 429 (falls back to OpenLibrary); no Google volume editions/TOC; no Hardcover provider yet.

---

## Cover resize variants thumbnail and large (2026-12-23)

- **Resize:** added `pkg/image` dependency; `cover_generate_variant` decodes originals, fits aspect ratio downscaling only, flattens to white and encodes JPEG quality 82 for `thumb` (max 180×270) and `large` (max 720×1080). Variants cache at `<blob_dir>/cover_variants/<variant>/<sha>.jpg` and are generated atomically on first request.
- **API:** `GET /api/v1/images/{id}/cover?variant=thumb|large` serves JPEG variants with `X-Redspine-Image-Variant`, actual `X-Redspine-Image-Size`, variant ETag (`sha256:<sha>-<variant>`), `If-None-Match` 304 and the same auth/cache headers; unknown variant 400 `validation_failed`; base cover response unchanged. `WorkView` and `WorkDetail` add `cover_thumb_url` and `cover_large_url` (empty when no cover).
- **Verification:** `blood test packages/server` → **20/20** (new test stores an 800×1200 PNG, verifies URLs, thumb JPEG 180×270, large JPEG 720×1080, cache reuse, 304, unauth 401, unknown variant 400, original PNG byte preservation); offline gate **PASS=19 FAIL=0**.
- **Limits:** two sizes only, JPEG output, lazy generation, no eviction/background pre-generation; alpha/animation flattened to white/first frame; variant cache lives under blobs and is backed up.

---

## M19 — Sync compaction/archive endpoints and cursor expiry (2026-12-23)

- **Migration 13 (`sync_archive`)** and archive-aware persistence; migration-count assertions updated to 13.
- **Routes:** `POST /api/v1/sync/compact` (write auth/CSRF; optional `through_seq`, default current seq; 422 bounds; returns compact stats) and `GET /api/v1/sync/archive?after=&limit=` (stats + paged archived ops); `GET /api/v1/sync/status` adds `snapshot_seq`, `active_ops`, `archived_ops`; pull returns 410 `cursor_expired` for cursors `< snapshot_seq`, while cursor `== snapshot_seq` returns the active suffix.
- **Verification:** `blood test packages/server` → **20/20**; `live_sync_test.py` → **84/84** (21 new checks: archive stats, auth/CSRF, Web compaction, status, 410/allowed cursor, archive paging, unchanged snapshot state+ETag, archived-op dedupe, 422 bounds, malformed JSON, post-compaction pushes, partial compaction via device Bearer, suffix pull, restart persistence); offline gate **PASS=19 FAIL=0**; full gate **PASS=22 FAIL=0**.
- **Limits:** archived payload retention only (no prune/TTL), replay still O(N) over archive+active, compaction manual, catalog log not archived.
