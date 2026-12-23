# Egress — audited-native TLS client via OpenSSL FFI (M2)

**Date:** 2026-12-23 · **Package:** `redspine_egress` (`packages/egress`) · **Compiler:** Blood v0.0.19
(`#5e13f0cd`) · **Native library:** system OpenSSL 4.1.0 (`libssl`/`libcrypto`), Linux x86-64.

## What this closes

`G-TLS-EGRESS` (outbound HTTPS for metadata providers/ingestion) and the transport foundation for
`G-ACQ-TLS` (IRC TLS without using Blood's unaudited TLS in production paths, ADR-015). Blood owns
URLs, policy, HTTP request framing, response parsing and limits; a narrow C shim (`src/tls_shim.c`,
declared in `src/tls_ffi.blood`) owns DNS/TCP connect, SNI, X.509 chain + hostname verification and
the TLS record layer through OpenSSL.

- **No insecure/skip-verify mode and no plaintext fallback.** `ca_file == ""` loads the system trust
  store; a non-empty `ca_file` adds an explicit CA bundle (for private/test CAs) while still
  enforcing chain and hostname checks.
- SNI + `X509_VERIFY_PARAM_set1_host` for DNS names; `set1_ip_asc` (no SNI) for IP literals.
- TLS >= 1.2; `SSL_OP_IGNORE_UNEXPECTED_EOF` treats a TCP FIN without `close_notify` as EOF for
  HTTP/1.1 close-delimited bodies (Content-Length/chunked truncation is still rejected by the
  Blood framing parser).
- Blood API: `connect` / `write_all` / `read_some` / `close` (raw verified TLS stream for IRC or
  other line protocols) and `https_request` / `get` / `post_json` with `HttpsOptions` (timeout,
  CA file, max response bytes), `HttpsResponse`, `header_value`, plus pure `build_request_head`
  and `parse_http_response` (Content-Length, chunked + trailers, close-delimited, HEAD/204/304,
  no automatic redirects, header/CR-LF/path validation).
- Error enum `EgressError`: `InvalidRequest`, `Resolve`, `Connect`, `Timeout`, `TlsInit`,
  `Handshake`, `Certificate`, `Hostname`, `Io`, `HttpProto`, `ResponseTooLarge`.

## Verification

```sh
export PATH=<blood-bin>:$PATH
cd packages/egress
blood check .                                  # ok: check
blood test .                                   # listed=0 picked=3 executed=3 passed=3 failed=0 refused=0
blood build redspine_egress.main -o <tmp>/redspine-egress
python3 scripts/tls_live_test.py               # TLS_LIVE_TESTS passed=26 failed=0
```

The live test starts local Python mock servers (`scripts/mock_tls_server.py`) with committed
test-only fixtures generated on demand by `scripts/gen_fixtures.sh` (`fixtures/tls/` (generated, gitignored): test CA, valid
localhost/127.0.0.1 cert, expired cert, self-signed cert, wrong-host cert; gitignored and not committed), drives the compiled
Blood CLI and asserts the results. Transcript: `evidence/tls-live.log`.

| Check | Result |
|---|---|
| Pure Blood parsing/request tests | 3/3 pass (builder framing + injection rejection; CL/chunked/close/HEAD/204/302; malformed/truncated/conflicting/oversized rejection) |
| Local valid CA, IP and `localhost` SNI | 200, `TLSv1.3 TLS_AES_256_GCM_SHA384 verify=0`, body matches |
| POST JSON echo / chunked / close-delimited / 404 / 302 / 204 / HEAD / 2 MiB body | all pass; 302 not followed; 204/HEAD empty; chunked trailers handled |
| Body over limit (`1 MiB` vs 2 MiB) | `EgressError.ResponseTooLarge` |
| Slow response with 800 ms timeout | `EgressError.Timeout` |
| Raw TLS stream (`stream` mode) | reads HTTP/1.1 200 over verified TLS |
| Local valid cert but system roots only (no test CA) | `EgressError.Certificate` (unable to get local issuer) |
| Expired / self-signed / hostname mismatch | `Certificate` (expired, self-signed) / `Hostname` (hostname mismatch) |
| HTTPS to plaintext HTTP port | `EgressError.Handshake` (wrong version number), no plaintext fallback |
| Invalid host (`https://example.com`), refused port, DNS `.invalid` | `InvalidRequest`, `Connect`, `Resolve` |
| Public `example.com` + `api.github.com/zen` with system trust | 200, TLSv1.3, chunked and Content-Length responses |
| Public `wrong.host.badssl.com` / `expired.badssl.com` / `self-signed.badssl.com` | `Hostname` / `Certificate` (expired) / `Certificate` (self-signed) |
| Provider endpoint smoke (2026-12-23) | `openlibrary.org/search.json?...` -> 200, 3,785 B JSON, TLSv1.3; `googleapis.com/books/v1/volumes?q=isbn:...` keyless -> 429 (confirms design note that Google Books needs an API key) |

## Limitations / next

- Linux x86-64 only (links system OpenSSL 4.1). Android needs an audited OpenSSL/Conscrypt build
  per ABI or a thin platform TLS bridge; not built here.
- HTTP/1.1 only; no HTTP/2, proxy/CONNECT, redirect following, cookie jar or transparent
  decompression (callers handle redirects/gzip deliberately).
- No streaming response body API yet; `https_request` buffers up to `max_response_bytes` (16 MiB
  default). Raw `TlsStream` supports streaming for IRC.
- Not yet wired into the A1 acquisition worker loop or a metadata provider client; that is the
  next integration step (`packages/acquire` / `packages/metadata`).
- OpenSSL system library version is not vendored/ABI-pinned yet; supply-chain track should pin a
  verified build for release artifacts.