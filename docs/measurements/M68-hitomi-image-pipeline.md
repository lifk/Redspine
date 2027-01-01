# M68 — Hitomi image pipeline: offload proxy fetches, reuse upstream TLS, right-size Android covers

**Date:** 2027-01-01  
**Compiler:** Blood v0.0.29 (`blood 0.0.29 (#60aab0c7, store vintage #0a10e4f8)`)  
**Scope:** Continue the Hitomi/Mihon image-speed investigation after M67. Profiling found that the plugin/network fetch itself was no longer the main limit: the server serialized image-proxy requests on its single reactor and opened a fresh TLS connection for every upstream image, while Android decoded every source-browse cover as a full reader page.

## 1. What was limiting image speed

1. **Single-reactor serialization:** `GET /api/v1/sources/{id}/image` ran inline in the HTTP reactor. The blocking upstream TLS fetch blocked every other request until it finished. Four concurrent cold covers took **3.50 s** total (serial 4 covers **4.05 s**); eight took **6.30 s**; eight reader pages took **7.33 s**.
2. **Fresh TLS handshake per image:** each image fetch used `https_request` with `Connection: close`, paying TCP + TLS + RTT (~0.3–0.9 s on dev host) for every thumbnail/page. Hitomi supports keep-alive (and HTTP/2); direct curl cold was ~0.46 s connect+TLS with ~0.15 s per subsequent request.
3. **Android cover decode/classification:** `abi_reader.blood` treated any URL beginning `/api/v1/sources/` as a reader page, so source-browse cover thumbnails decoded at `max_dim = 1536` instead of `256` (about 36× more pixels, plus large scratch buffers). Only reader slots 40..59 (or asset pages) are reader pages.
4. **First-cover serialization on Android:** rank-0 exclusive prefetch logic (intended for the active reader page) also ran for the first cover in a browse grid, delaying the rest of the visible row.
5. **Transient upstream 503 under burst:** concurrent Hitomi AVIF misses occasionally returned HTTP 503 from the CDN; a single immediate retry could still hit it.

## 2. Changes

- **Worker-lane offload (`api.blood`, `auth_store.blood`, `sources_api.blood`, `main.blood`):** mark `ROUTE_SOURCE_IMAGE` as `http.BodyPlan.Worker {}`; `RedspineRoutes.check_head` validates auth/source/allowlist and stores a per-request `SourceImageTicket` in shareable `ServerEnv`; `RedspineWorker: http.WorkerHandler` reads the ticket and serves disk hit or upstream fetch on an 8-worker `http.WorkerPool` without touching `sql.Db` on worker threads. Inline `WorkerLane.None` fallback still works (tests/API harnesses).
- **Upstream TLS connection pool (`egress_tls/tls_shim.c`, `lib.blood`, `http_client.blood`, `server/sources.blood`):** C-level process pool (up to 64 idle connections, 20 s idle limit, keyed by host/port/CA/public-only flag, idle-liveness check, `SSL_OP_NO_TICKET`), new `redspine_tls_connect_pooled`/`redspine_tls_close_pooled`, Blood `connect_pooled`/`https_request_pooled` (keep-alive request head, reuse only on fully framed non-5xx responses with no leftover bytes). Source text/image fetches now use pooled connections; image fetches retry up to 3 attempts (150/300 ms backoff) on 429/5xx/network errors.
- **Android cover path (`abi_reader.blood`, `android_platform_shim.c`):** only slots in the reader window decode at 1536/2048 px; source-browse covers decode at 256 px. Rank-0 exclusive scheduling now applies only when `max_dim > 256` (reader pages), so browse-grid covers fan out across all 4 image workers immediately.

## 3. Measured results

Fresh local release server, temp DB, real Hitomi network (dev host; ~0.15–0.2 s RTT to Hitomi), 2027-01-01. "cold" means empty server image cache:

| Workload | Before M68 | After M68 |
|---|---:|---:|
| 4 covers, sequential | 4.045 s | 1.424 s (first 0.82 s, reused ~0.18–0.22 s each) |
| 4 covers, 4 concurrent | 3.497 s total | 0.852 s total |
| 8 covers, 8 concurrent | 6.300 s total | 0.968 s total |
| 4 pages, sequential | 3.939 s | 2.267 s |
| 4 pages, 4 concurrent | 3.551 s total | 0.918 s total |
| 8 pages, 8 concurrent | 7.331 s total | 0.916 s total |
| 8 pages, 16 concurrent | 6.454 s total | 0.955 s total (all 200) |
| Full browse batch: 25 covers, 4 workers | ~25 s extrapolated (serialized) | **2.020 s** total |
| Full chapter batch: 24 pages, 4 workers | ~23.6 s extrapolated | **3.995 s** total (all 200 incl. 503 retry) |
| Cache hits, 4 covers / 8 pages | 0.002 s / 0.003 s | 0.007 s / 0.004 s |

The 24-page batch includes one upstream 503 recovered by the new retry path (individual worst latency 2.0 s); normal pooled misses are ~0.18–0.55 s and cache hits are ~1–2 ms.

## 4. Verification

- `blood check` OK; client **173/173**; server **94/94** (including new ticket round-trip test); egress **9/9**; Android core **57/57**.
- Full offline + Android gate: `REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 bash scripts/verify-m2.sh` **PASS=26 FAIL=0** in **116 s** (live contract 78, sync 86, ingest 120, acquire 33, TLS 21, backup 33, Calibre 3, Web real smoke OK, Android APK build OK, agent docs OK).
- Tracked local artifact (built before the commit): `packages/android/artifacts/redspine-android-debug.apk` **0.2.224** (versionCode **1224**) SHA-256 `7947c2032a284ad36a255748867c13da36d16b052d32e8e8cc1db17ef69d1634`; `surface.wasm` unchanged (4,646,049 bytes).
- Committed and pushed as `096d9de`; the `edge` release published **0.2.225** (versionCode **1225**) APK SHA-256 `fd896c54efbabc8d76ddd49624283482c671b8a8a017a74467dc2f0fbf0d8960` (`update.json` confirmed, CI/preview/package smoke passed).
