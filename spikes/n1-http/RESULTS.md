# N1 — `pkg/http` + Blood auth slice behind a reverse proxy (Blood v0.0.19)

**Date:** 2026-12-22  
**Package:** `spike_http` (`/home/luis/Projects/sanguine/spikes/n1-http`)  
**Compiler:** `/tmp/opencode/blood-bin/v0.0.19/blood`  
**Runtime data / logs:** `/tmp/opencode/n1-http/`  
**Verdict:** Feasible for M1/M2. A real `pkg/http` server on loopback with cookie sessions, hashed session IDs, CSRF, problem+json errors, bounded bodies, security headers and an Argon2id login works end to end and is fast. Production still needs the audited native KDF and TLS egress wired through `packages/ffi` (ADR-015).

---

## 1. What was built

| File | Role |
|---|---|
| `package.blood` / `package.lock` | Package manifest; pins `http`, `schedule`, `tls`, `tls.io` from Blood v0.0.19; declares FFI `-lsodium` symbols for the optional native KDF boundary. |
| `main.blood` | Runnable entry `spike_http.main`. Binds `127.0.0.1:18080` (override `--port N` or `SPIKE_HTTP_PORT`), seeds owner `luis`, serves via `BoundServer.bind` + `BoundServer.run`. `SPIKE_SECURE_COOKIE=1` adds `Secure` to the session cookie behind an HTTPS proxy. |
| `model.blood` | Pure DTOs, RFC 9457 problem+json helpers, cookie formatting (`http.Cookie.format`), `application/json` media-type check, login/work validation, constants (12 h TTL, body/field caps, Argon2id params). |
| `store.blood` | In-memory `AuthStore` service: one owner, Argon2id verify via `std.crypto.Argon2` + `std.crypto.ct_eq`, sessions keyed by SHA-256 hex of the 256-bit cookie token, per-session 128-bit CSRF token, login failure counter, seeded 2-work catalog + created works. |
| `api.blood` | `http.Exchange` layer `SpikeRoutes(secure_cookie)`: routes/body plans, auth/cookie/CSRF middleware helpers, `on_send` security headers, handlers. |
| `native.blood` | Optional libsodium FFI boundary (`sodium_init`, `crypto_pwhash_str`, `crypto_pwhash_str_verify`) proving the production KDF ABI. Not wired into the default login path. |
| `api_tests.blood` | 9 `blood test` tests: pure helpers, AuthStore (Argon2id, expiry, revoke, rate limit), full HTTP flow via `http.TestServer` (zero-socket `pkg/http` pipeline), Secure cookie variant, native libsodium FFI. |
| `live_test.py` | Stdlib Python live HTTP contract test (28 checks) against the running binary. |
| `load_test.py` | Stdlib Python load test: login KDF timing, 1000 sequential keep-alive mixed requests, 1000 concurrent mixed requests over 32 workers. |
| `Caddyfile.sample` | Sample TLS-terminating reverse proxy config (Caddy is not installed here). |

### Endpoints implemented

| Method & path | Auth | Behavior |
|---|---|---|
| `GET /healthz`, `GET /api/v1/healthz` | none | `200` JSON `{status:"ok",service,version}`; no body buffered (`BodyPlan.Discard`). |
| `POST /api/v1/auth/login` | none | JSON `{username,password}` (unknown fields rejected). Verifies Argon2id. Sets `sanguine_admin` cookie (`HttpOnly; SameSite=Strict; Path=/; Max-Age=43200`, `Secure` when configured) and returns `200` `{user,csrf_token,expires_at}`. Bad credentials: uniform `401 invalid_credentials`. |
| `POST /api/v1/auth/web-login` | none | Alias with the same web-session semantics (API contract name). |
| `GET /api/v1/auth/me` | session cookie | `200` `{user,auth:"web_session",expires_at}`; `401 unauthenticated` when missing/invalid/expired/revoked. |
| `GET /api/v1/works` | session cookie | `200` `{items:[WorkView...],next_cursor:null}`; `401` without session. |
| `POST /api/v1/works` | cookie + `X-CSRF-Token` | `401` no session; `403 csrf_failed` missing/wrong token; `415` wrong Content-Type; `400 malformed_request` bad JSON; `422 validation_failed` unknown field/empty title/empty author; `413` over 32 KiB route cap; `201` created `WorkView` + `Location: /api/v1/works/<uuidv7>`. |
| `POST /api/v1/auth/web-logout` | cookie + `X-CSRF-Token` | `403` bad/missing CSRF; `204` and revokes session + clears cookie (`Max-Age=0`). |
| unknown route / wrong method | — | `404 not_found` / `405 method_not_allowed` + `Allow`, both `application/problem+json`. |

**Request caps:** `Config { max_body: 1 MiB, max_chunked_wire: 2 MiB, idle_ms: 15 s, read_progress_ms: 5 s, write_ms: 10 s, linger_ms: 1 s }`, `max_conns: 256`; per-route `BodyPlan.Buffer` caps: login/web-login 4 KiB, logout 1 KiB, works POST 32 KiB; GET/health use `BodyPlan.Discard`.

**Security headers on exchange responses (`on_send`):** `X-Content-Type-Options: nosniff`, `Cache-Control: no-store`, `Referrer-Policy: no-referrer`, `X-Frame-Options: DENY`, `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'`, `X-Sanguine-Api: v1`.

**Session details:** 256-bit OS-random cookie token (64 hex chars), stored server-side only as SHA-256 hex; 128-bit OS-random CSRF token returned in login body, compared with `std.crypto.ct_eq`; 12 h TTL; new login creates a new session; logout revokes it server-side.

---

## 2. Commands and outputs

All compiler invocations used `BLOOD_DB=/tmp/opencode/n1-http/blood-db`; no git commands were run.

```sh
cd /home/luis/Projects/sanguine/spikes/n1-http
export BLOOD_DB=/tmp/opencode/n1-http/blood-db
B=/tmp/opencode/blood-bin/v0.0.19/blood

$B pkg lock
# pkg: 4 verified dependencies

$B check
# ok: check

$B test
# ok listed=0 picked=9 executed=7 passed=9 failed=0 skipped=0 refused=0 cached=2

$B build --release spike_http.main -o /tmp/opencode/n1-http/spike_http_server
# ok: built spike_http.main -> /tmp/opencode/n1-http/spike_http_server   (987,808 bytes)
```

`blood lint` completes with no errors; it reports advice/warnings in spike code (`needless_clone`, `silent_catch` in fallible random/port/Argon wrappers, `unwired_export` for the two native KDF helpers) plus upstream `pkg/http`/`pkg/tls` advice.

### Run the server

```sh
/tmp/opencode/n1-http/spike_http_server --port 18080
# spike_http: listening on http://127.0.0.1:18080 (owner=luis, secure_cookie=false)

# Behind HTTPS reverse proxy (sets Secure on the cookie):
SPIKE_SECURE_COOKIE=1 /tmp/opencode/n1-http/spike_http_server --port 18080
```

Seeded owner for the spike: username `luis`, password `correct-horse-battery-staple`. (Spike fixture only; there is no setup endpoint yet.)

### Live contract test

```sh
python3 /home/luis/Projects/sanguine/spikes/n1-http/live_test.py 18080
```

```text
PASS healthz 200 + json ok
PASS healthz security headers
PASS api healthz 200
PASS me without session 401 + problem+json
PASS works GET without session 401
PASS login wrong password 401 invalid_credentials
PASS login right 200
PASS login body has csrf_token + expires_at
PASS cookie HttpOnly + SameSite=Strict + Path=/ + Max-Age
PASS cookie not Secure on plain loopback
PASS me with cookie 200
PASS works GET with cookie 200 catalog
PASS works POST without csrf 403 csrf_failed
PASS works POST wrong csrf 403 csrf_failed
PASS works POST valid 201
PASS works POST Location header
PASS works POST unknown field 422
PASS works POST empty title 422 validation_failed
PASS works POST malformed json 400
PASS works POST wrong content type 415
PASS works POST oversized body 413
PASS unknown route 404 problem+json
PASS wrong method 405 + Allow
PASS logout without csrf 403
PASS logout valid 204 + clearing cookie
PASS me after logout 401
PASS me forged cookie 401
PASS web-login alias 200 + cookie

SUMMARY: 28 passed, 0 failed
```

### Raw evidence (curl, loopback)

`/healthz`:

```http
HTTP/1.1 200 OK
Content-Type: application/json
X-Content-Type-Options: nosniff
Cache-Control: no-store
Referrer-Policy: no-referrer
X-Frame-Options: DENY
Content-Security-Policy: default-src 'none'; frame-ancestors 'none'
X-Sanguine-Api: v1
Content-Length: 65

{"status":"ok","service":"sanguine-spike-http","version":"0.1.0"}
```

Login success (plain loopback):

```http
HTTP/1.1 200 OK
Content-Type: application/json
Set-Cookie: sanguine_admin=<64 hex>; Path=/; Max-Age=43200; SameSite=Strict; HttpOnly
...
{"user":{"id":"019b0000-0000-7000-8000-000000000001","username":"luis","role":"owner"},"csrf_token":"<32 hex>","expires_at":"2026-12-23T09:37:44.000Z"}
```

Same login with `SPIKE_SECURE_COOKIE=1` (HTTPS-proxy mode, observed live on port 18082):

```http
Set-Cookie: sanguine_admin=<64 hex>; Path=/; Max-Age=43200; SameSite=Strict; Secure; HttpOnly
```

Wrong password / missing session problem+json:

```json
{"type":"https://sanguine.dev/problems/invalid_credentials","title":"Unauthorized","status":401,"code":"invalid_credentials","detail":"invalid username or password"}
```

```json
{"type":"https://sanguine.dev/problems/unauthenticated","title":"Unauthorized","status":401,"code":"unauthenticated","detail":"missing, invalid or expired session"}
```

CSRF failure (missing or wrong `X-CSRF-Token` on `POST /api/v1/works` or `/auth/web-logout`):

```json
{"type":"https://sanguine.dev/problems/csrf_failed","title":"Forbidden","status":403,"code":"csrf_failed","detail":"missing or invalid X-CSRF-Token"}
```

Created work (`201`):

```json
{"id":"<uuidv7>","title":"N1 Spike Book","authors":["Ada Lovelace"],"revision":3}
```

---

## 3. Load test

```sh
python3 /home/luis/Projects/sanguine/spikes/n1-http/load_test.py 18080 1000 1000 32
```

Final run (release binary, loopback, single-threaded server; mixed ops: `GET /healthz`, `GET /api/v1/auth/me`, `GET /api/v1/works`, `POST /api/v1/works` with valid CSRF — 25% each; Python stdlib client with keep-alive):

```text
login (Argon2id 4096 KiB t=2 p=1 + SHA-256/Hex + session): n=10 mean=1.56ms p50=1.43ms max=2.36ms first=2.84ms
created_works=250
sequential keep-alive: n=1000 errors=0 wall=0.055s throughput=18294.4 req/s mean=0.054ms p50=0.049ms p95=0.084ms p99=0.174ms max=0.532ms
concurrent x32: n=1000 errors=0 wall=0.125s throughput=8030.0 req/s mean=2.829ms p50=2.013ms p95=7.776ms p99=12.364ms max=18.062ms
```

Earlier run on the same host gave 19,799 req/s sequential (p99 0.115 ms) and 4,410 req/s concurrent (p99 26.2 ms); the concurrent figure is dominated by the Python GIL/client and varies roughly 4.4k–8.0k req/s. Zero HTTP errors in all runs. The server process is one thread (`NLWP=1`) and used **~7.3 MB RSS** (`VSZ 11.5 MB`) after the live + load runs, well under the 64 MB idle RSS target. Argon2id login with the lighter dev parameters is ~1.5–2 ms mean; a 19 MiB/t=2 OWASP-sized setting will cost more and should be measured with the native KDF.

---

## 4. Native KDF / TLS egress FFI

Environment probe on the host:

- `libsodium.so.26` + `/usr/include/sodium.h` present (`pkg-config --libs libsodium` → `-lsodium`).
- OpenSSL 4.1.0 shared library + headers present (`libssl.so.3`, `libcrypto`, `-lssl -lcrypto`).
- Clang 23.1.5 present.
- No `caddy`, `nginx` or `haproxy` binary installed.

### Verified libsodium Argon2id FFI (G-KDF sketch)

`native.blood` binds three exact libsodium symbols via `pub shareable extern service SodiumSys` and `ffi: Ffi { symbols: [...], common: Link { libs: ["sodium"] } }`:

- `sodium_init() -> i32`
- `crypto_pwhash_str(@ptr mut out: [u8], passwd: CStr, passwd_len: u64, opslimit: u64, memlimit: u64) -> i32`
- `crypto_pwhash_str_verify(hashed: CStr, passwd: CStr, passwd_len: u64) -> i32`

The Blood test `native libsodium Argon2id FFI hashes and verifies passwords` passes: it produces a PHC string starting `$argon2id$`, verifies the correct password, and rejects a wrong password (opslimit 2, memlimit 64 MiB in the test). The arguments use `@ptr`/CStr single-pointer slots so the C ABI argument registers match (using `[u8]` for `char out[128]` would shift arguments; `@ptr` avoids that). This is a verified ABI sketch, **not yet wired into the server login path** — per ADR-015/gap G-KDF the production path should live in the first-party `packages/ffi` with pinned libsodium version, argument validation and FFI boundary tests.

### TLS egress (G-TLS-EGRESS) — pending

No outbound provider/IRC TLS client was built in N1. The host has OpenSSL available for a future `pkg/http` `Tls`/transport FFI seam, but nothing is verified here; do not use Blood `pkg/tls` for production provider egress. `pkg/http` inbound serving in this spike runs plain HTTP on loopback behind the future proxy, matching ADR-015.

---

## 5. Reverse proxy

Caddy/nginx/haproxy are not installed, so no live proxy TLS test was run. `Caddyfile.sample` in this directory shows TLS termination, gzip/zstd, a 2 MiB body cap, HSTS + security headers, and `reverse_proxy 127.0.0.1:18080`. The Blood server must be started with `SPIKE_SECURE_COOKIE=1` when TLS terminates at the proxy (the app does not trust `X-Forwarded-Proto` on its own; this is an explicit deployment flag). Plain HTTP loopback without the flag emits the cookie without `Secure` for local testing, as required by the spike.

---

## 6. Limitations and follow-ups

1. **KDF is the unaudited Blood layer in the running server.** `std.crypto.Argon2` with 4096 KiB, t=2, p=1 is intentionally lighter than production parameters (OWASP Argon2id baseline is ~19 MiB, t=2, p=1). It is fine for exercising login/session flow and tests, but production auth must call an audited native KDF through `packages/ffi` (G-KDF), with tuned parameters measured under load and RFC 9106 vectors. The working libsodium FFI helper proves the boundary on this host.
2. **In-memory store.** One seeded owner, sessions, works and rate-limit counters live in a `Mutex<...>` in the process. No `bsqlite` persistence; restarts lose sessions/created works. Production replaces `AuthStore` with `store`/`sql.sqlite` (hashed session rows, 12 h TTL, rotation/revocation, audit). It also means this spike does not test concurrent session writes across processes.
3. **Auth contract deviation for device login.** API contract doc 07 §2.2 defines `POST /api/v1/auth/login` as device login returning a Bearer token, while §2.4 defines `POST /api/v1/auth/web-login` for the cookie session. This N1 deliverable asked for cookie+CSRF at `/api/v1/auth/login`; the spike implements cookie semantics at both `/auth/login` and `/auth/web-login`. Device Bearer auth, pairing codes, setup endpoint and `/auth/logout` are not implemented.
4. **Rate limiting is basic and only unit-tested live path not exercised.** 10 failed logins per username in a 60 s fixed window → `429 rate_limited` with `Retry-After: 60`. No per-IP bucket (handler has no peer IP in `Request`), no persistence, and a successful login clears the counter. We did not trigger 10 live failures to avoid locking the single seeded owner during the live/load run; the store logic is covered by `blood test`.
5. **Parser-level refusals are plain, not problem+json.** Oversize bodies hit `pkg/http`'s pre-body `413` (tested: 413 status) before the handler/`on_send`, so those responses lack the RFC 9457 body and security headers by design of `pkg/http` v0.0.19. Application-level errors (400/401/403/404/405/415/422/429) are all `application/problem+json` with `code`.
6. **Error-code mapping for malformed vs unknown field.** Unknown fields are detected with a permissive twin decode and return `422 validation_failed`; malformed JSON, missing required fields and wrong field types return `400 malformed_request`. The API contract would likely refine field-level details (`fields` map) later.
7. **Crypto helpers.** Session tokens and CSRF tokens come from OS `getrandom` via `std.sys.Random`; token hashing uses `std.crypto.sha256`; CSRF compare uses `std.crypto.ct_eq`; all of `std.crypto` is unaudited and pending the native FFI replacement. Session map lookup by SHA-256 hex key is a normal map lookup, not constant-time, but keys are 256-bit random and never attacker-chosen.
8. **No reverse-proxy execution, no TLS egress, no admin static bundle, no CORS, no compression, no request IDs/structured access logs, no Idempotency-Key, no ETag/Range/multipart** in this N1 slice. `Caddyfile.sample` is unvalidated because Caddy is not installed.
9. **Lint warnings.** `blood lint` has no errors but reports advice/warnings in the spike (`silent_catch` in a few fallible wrappers, `needless_clone`, and `unwired_export` for the native KDF helpers) plus upstream package advice.
10. **Method handling.** Wrong-method returns 405 with `Allow` (verified for `DELETE /api/v1/auth/me`). `pkg/http`'s route policy implicitly answers HEAD for GET routes; HEAD was not separately tested.

---

## 7. Recommendation

**Go for M2 on `pkg/http` + a Blood auth/middleware package.** The spike shows `http.Exchange` with `BoundServer.bind/run` is stable enough to express the API slice cleanly: route-table matching, per-route `BodyPlan` caps, buffered bodies, `on_send` header hooks and the zero-socket `TestServer` all worked on the first integration pass. Cookie formatting, Set-Cookie handling and problem+json are usable directly from `pkg/http`; the missing HTTP-edge items (cookie/CSRF/session middleware, problem helpers, security headers, validation/error mapping, rate limit) are small Blood layers that should become the shared `server/http` package (gap G-HTTP-EDGE).

Next steps, in order:

1. Extract `model.blood`/`api.blood` helpers into Sanguine's `server/http` middleware (cookie parser, session lookup, CSRF guard, problem+json helper, body limits, security headers, request ID) and add contract fixtures for all error codes; make parser-level 413/431 responses part of the contract or wrap them at the proxy.
2. Implement `packages/ffi` KDF wrapper with pinned libsodium (the host already has `libsodium.so.26`; the FFI call shape is proven), RFC 9106/PHC tests, parameter tuning, and constant-time token HMAC/SHA-256; switch auth behind a KDF seam so tests can use Blood Argon2 and production uses native FFI (ADR-015, G-KDF).
3. Move owner/session/catalog state to `bsqlite`/`sql.sqlite` with hashed session rows, expiry sweeps, rotation and transactional writes; add setup endpoint and device-login/pairing semantics per doc 07 §2.1–2.4.
4. Add the reverse-proxy integration test with a real Caddy/nginx in CI (TLS, HSTS, body cap, Secure cookie, CSRF flow through proxy) and add the native TLS egress layer for provider/IRC (G-TLS-EGRESS) using the available OpenSSL.
5. Extend load/security tests: malformed HTTP corpus, slowloris/timeout behavior, 10 MiB body/chunked limits, login rate-limit live test, concurrent logins, and a comparison of Argon2id parameters against latency budgets before locking production defaults.
