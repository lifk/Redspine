# M2 — Product wiring results (Blood v0.0.19)

**Date:** 2026-12-23 · **Compiler:** Blood v0.0.19 (`#5e13f0cd`), Linux x86-64 · **Verification:** `bash scripts/verify-m2.sh` → **M2_CHECKS PASS=13 FAIL=0**.

M2 wired the M1 spikes into product packages in the root Blood workspace: a file-backed bsqlite server with libsodium KDF auth, durable personal sync + snapshots, the wired Blood wasm admin, and audited-native TLS egress. The Android spike APK was additionally launched and exercised on an Android 15 API 35 emulator.

## Packages

| Package | Role | Record | Verified result |
|---|---|---|---|
| `packages/server` (`sanguine_server`) | `pkg/http` server: setup/login/sessions/CSRF, Argon2id via libsodium FFI, persistent catalog+FTS5, pairing/Bearer devices, `/admin` static hosting, sync routes | [RESULTS.md](../../packages/server/RESULTS.md) | 14/14 Blood tests; 78/78 live contract checks; **54/54 live sync checks** including conflict copy + restart |
| `packages/sync-store` (`sanguine_sync_store`) | Strict JSON codec for all 11 ops, transactional bsqlite persistence, replay loader, pull pages, personal snapshot JSON | [RESULTS.md](../../packages/sync-store/RESULTS.md) | 10/10 Blood tests (all op roundtrips, conflict copies, 410/epoch, file-backed reopen, snapshot JSON); lint 0 findings |
| `packages/web` (`sanguine_web`) | Blood `pkg/ui`+`ui.web` wasm admin wired to `/api/v1` via export-driven JS bridge; strict CSP bundle served at `/admin` | [RESULTS.md](../../packages/web/RESULTS.md) | wasm **887,632 B**, zero imports; 12/12 VM model tests; stub browser smoke; **real-server browser smoke OK** + persisted SQLite state |
| `packages/egress` (`sanguine_egress`) | OpenSSL FFI HTTPS client + raw TLS stream, no skip-verify/plaintext fallback | [RESULTS.md](../../packages/egress/RESULTS.md) | 3/3 Blood tests; 26/26 live TLS checks (local mock + public endpoints) |
| `spikes/s4-android` (platform check) | Stock `ui.android` host packaged as signed arm64 NativeActivity APK; runtime verified on emulator | [RESULTS.md](../../spikes/s4-android/RESULTS.md) | APK install/launch/render/touch/scroll/offline/rotation PASS under ARM64 translation; IME/Back gaps confirmed |

## Integration surface implemented

- **Server persistence:** `SANGUINE_DB` file bsqlite (WAL, `synchronous=FULL`, FK ON, migrations 1–7), explicit Blood timestamps; data survives real process restarts (sessions, devices, works, FTS5, sync ops, snapshots).
- **Auth:** one-time setup; web-cookie sessions (`HttpOnly`, `SameSite=Strict`, CSRF `X-CSRF-Token`), 12 h TTL, revocable; device pairing codes and `sng_` Bearer tokens (hash stored); libsodium `crypto_pwhash_str`/`_verify` Argon2id.
- **Catalog:** persistent works + FTS5 + Blood ranking; `catalog_log` appended on work creation.
- **Sync:** `POST/GET /api/v1/sync/ops`, `GET /api/v1/sync/snapshot`, `/sync/catalog`, `/sync/status`. Push requires device Bearer and matching body `device_id`; reads accept Bearer or web cookie. Durable dedupe/rejections, concurrent edit-vs-delete conflict copies, epoch 409, cursor 410, ETag/304 snapshots, restart replay.
- **Web admin:** setup → automatic login → catalog/search/add/refresh/sign-out/error/reload/re-login against the real server binary; CSRF in wasm memory only, no localStorage/sessionStorage; browser cannot read cookie.
- **TLS egress:** OpenSSL 4.1 system library via C shim; HTTPS request framing and streaming TLS; verification failures distinguished (`Certificate`, `Hostname`), response limits/timeouts enforced.

## Verified run (`scripts/verify-m2.sh`)

```text
PASS root_check                       ok: check
PASS sync_store_tests                 ok listed=0 picked=10 executed=5 passed=10 failed=0 skipped=0 refused=0 cached=5
PASS server_tests                     ok listed=0 picked=14 executed=8 passed=14 failed=0 skipped=0 refused=0 cached=6
PASS egress_check                     ok: check
PASS egress_tests                     ok listed=0 picked=3 executed=3 passed=3 failed=0 skipped=0 refused=0
PASS build_server                     ok: built sanguine_server.main -> /tmp/opencode/sanguine-server
PASS build_web_wasm                   ok: built sanguine_web.web -> packages/web/web/surface.wasm
PASS web_model_tests                  ok listed=0 picked=12 executed=12 passed=12 failed=0 skipped=0 refused=0
PASS build_egress_cli                 ok: built sanguine_egress.main -> /tmp/opencode/sanguine-egress
PASS egress_live_tls                  TLS_LIVE_TESTS passed=26 failed=0
PASS server_live_contract             SUMMARY: 78 passed, 0 failed
PASS server_live_sync                 SUMMARY: 54 passed, 0 failed
PASS web_real_smoke                   WEB REAL SMOKE OK
M2_CHECKS PASS=13 FAIL=0
```

Evidence transcripts: `packages/server/evidence/sync-live.log`, `packages/egress/evidence/tls-live.log`, `packages/web/evidence/web-real-smoke.txt` (+ screenshots `real-*.png`), and per-package `RESULTS.md`.

## Sync live test coverage (54 checks)

Setup/login/work/pairing of two devices; registering a ready asset fixture (ingest APIs arrive in M3); 8-op device-1 batch (position, evidence, unread mask, annotation, collection+item, reading state, session); duplicate replay returns same seqs; same op_id with different body → `op_id_conflict`; device-2 evidence; annotation create/delete then concurrent patch → conflict copy stored at its own seq and returned in `conflict_copies`; 6-page pull pagination contiguity; empty pull; beyond-seq 410 `cursor_expired`; `types` filter; snapshot envelope (catalog works + assets + personal) with read state (`covered_units=25`, ranges `[[0,5],[10,30]]`, frontier 5, furthest 30, mask) + both device positions + deleted original/conflict copy + collection/reading/session/daily stats; ETag and 304; catalog changes; epoch mismatch 409 without seq advance then re-push; invalid range/unknown asset rejected not clamped; malformed 400 / unknown field 422 / wrong CT 415 / body-device mismatch 403 / no auth 401 / 501 ops 413; device revocation 401; real process restart preserving token, seq, epoch, snapshot ETag/personal state, dedupe and next-seq push; server log contains no password/tokens/notes.

## Still open / not claimed

- **Android production app** is still the S4 spike UI with mock catalog; it is not yet wired to server pairing/auth/catalog/sync/reader.
- **Assets/ingest** (EPUB/PDF upload/import, editions/copies/assets APIs, blobs) are not implemented; sync validates against `assets` rows, so the sync test seeds one directly. Catalog books can be added but have no assets/readable files yet.
- **Compaction** is metadata-only in `sync-store`; raw log is fully retained (`min_retained_seq` stays 1 unless DB metadata is updated); no archive tables/snapshot state_json materialization/gzip.
- **Replay cost:** server calls `load_server_catalog` per sync request (O(N) ops); no per-user cache yet. `server_hlc` time aligned to wall clock on each load.
- **Snapshot/catalog shapes:** snapshot `catalog.works` uses the current WorkView summary (not full WorkDetail); `catalog_log` records work creation only; catalog/genres revisions are minimal.
- **Web:** wasm path tested in headless Firefox Canvas 2D only (no WebGPU/headed browser matrix); static canvas text a11y is partial; library/server names fall back after reload; web UI does not yet submit reading ops.
- **TLS egress:** Linux x86-64 only, HTTP/1.1, no redirect following/proxy/gzip; not yet called by a metadata provider or IRC worker; Android ABI TLS pending.
- **Android runtime:** emulator x86_64 Play Store image + ARM64 translation, not physical hardware; stock host IME/Back/a11y/clipboard/insets/Keystore/SAF/share/camera shims remain open.

## Recommended next steps

1. M3 ingest/assets: upload/chunked import, EPUB/PDF analysis via S1/S2/S3, edition/copy/asset creation API, then connect Android library/reader and web work detail to real assets.
2. Wire the Android app to real pairing/Bearer catalog + sync (and TLS via Android platform bridge or OpenSSL ABI build); replace mock catalog with server/sync client and S1/S2 reader.
3. Metadata providers (`packages/metadata`) on `sanguine_egress` (OpenLibrary first, Google Books keyed), job queue and cover fetch.
4. Sync compaction/archive job, cached Server per user, full WorkDetail snapshot, derived reading/annotations read endpoints.
5. Acquisition worker: port A1 IRC/DCC loop onto `sanguine_egress` TLS stream with queue/cancel/RPC; test against mock TLS IRC.