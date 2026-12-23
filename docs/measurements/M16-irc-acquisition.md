# M16 — IRC acquisition worker, inbox-to-import and Web Imports/Jobs UI

**Date:** 2026-12-23  
**Scope:** durable acquisition requests, TLS IRC search + DCC result/book download with policy checks and safe extraction, staging into the Imports inbox, Web admin acquisition UI, and mock TLS tests.  
**Status:** verified offline: server tests **18/18**, live acquire **22/22**, Web VM **35/35**, real-browser smoke OK, offline gate **19/19**.

## Commands and results

```sh
BLOOD_NO_VERDICT_CACHE=1 blood test packages/server
# ok listed=0 picked=18 executed=18 passed=18 failed=0 skipped=0 refused=0
python3 packages/server/live_acquire_test.py --binary <server> --port 18098
# ACQUIRE_LIVE_TESTS passed=22 failed=0
cd packages/web && blood test src/model_tests.blood --engine vm
# ok listed=0 picked=35 executed=35 passed=35 failed=0 skipped=0 refused=0
REDSPINE_SERVER_BIN=<server> REDSPINE_SKIP_PUBLIC=1 python3 packages/web/scripts/web_real_smoke.py
# WEB REAL SMOKE OK
REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 REDSPINE_SKIP_ANDROID=1 bash scripts/verify-m2.sh
# M2_CHECKS PASS=19 FAIL=0
```

## Verified behavior

- **Migration 12 (`acquisition_request`):** durable request rows (state `queued/searching/downloading/import_queued/failed/canceled`, query/author, configured channel/server/searchbot, selected result JSON, result JSON, error, job_id, staged_import_id, timestamps).
- **Configuration:** env-only server config `REDSPINE_IRC_HOST`, `REDSPINE_IRC_PORT`, `REDSPINE_IRC_CHANNEL`, `REDSPINE_IRC_BOT`, `REDSPINE_IRC_NICK`, `REDSPINE_IRC_CA_FILE`, `REDSPINE_IRC_TIMEOUT_MS`, `REDSPINE_IRC_ALLOW_LOOPBACK` (mock-test only). Missing config returns `503 acquisition_not_configured` on create.
- **Acquisition API:** `POST /api/v1/acquisition/requests` (write auth + CSRF; query 1..512 single-line, optional author ≤100) queues an `acquire.irc` durable job (max 3 attempts); `GET /api/v1/acquisition/requests` lists the caller's requests; `GET /api/v1/acquisition/requests/{id}`; `POST .../{id}/cancel` cancels queued/active requests (409 otherwise); `POST .../{id}/retry` re-queues failed/canceled requests (409 otherwise) and resets result fields.
- **Worker (`acquire.irc`):** connects with verified TLS (`redspine_egress.connect`, optional CA file), registers NICK/USER, handles PING and CTCP VERSION, JOINs and tracks NAMES, sends the `@search` query, downloads the results file via DCC (policy-checked), parses `!Server [%hash%] Author - Title.ext ::INFO:: size` lines, picks the first allowed EPUB/PDF/CBZ result, echoes the exact result line, downloads the offered book via DCC, extracts safely, writes a content-addressed blob, creates an `ingest_stage` (`awaiting_analysis`, auto_approve off), enqueues `ingest.analyze`, and records `import_queued` + result metadata. Retryable network/timeout errors back off; config/TLS/policy/extraction/no-results errors fail fast.
- **DCC safety:** sender must be in channel and elevated (ops/voice prefixes), port ≥1024, size >0 and ≤33 MB, filename sanitized for metadata only, loopback rejected unless `REDSPINE_IRC_ALLOW_LOOPBACK=1`, public-IP classification rejects private/link-local/CGNAT/multicast/etc., bounded connect/idle/total receive timeouts. Offered ebook files (EPUB/CBZ are ZIP containers) are accepted directly; ZIP archives with a single allowed ebook entry are extracted safely (path traversal/symlink/ratio/entry/size bounds); multi-file archives are rejected as non-importable.
- **Inbox-to-import:** the acquired EPUB appears in Imports as `needs_review` with filename from the selected result, 704 text units and `Analysis job: succeeded`; approving creates the work/asset and serves the exact acquired bytes (3076-byte `mini.epub` in the live test). Web smoke opens the acquired import from the acquisition card.
- **Web admin:** Imports screen adds a "Request a book via IRC" panel (Search query, Author optional, Request acquisition, Refresh acquisition requests), notice/errors, and a request list showing state, configured host/channel, selected result metadata, filename/size, import id, errors, **View import**, **Cancel request** and **Retry request**. Jobs screen lists `acquire.irc` jobs with state/result via the existing Jobs UI.
- **Tests:** server pure protocol/policy test (PING/pong, CTCP VERSION, NAMES tracking, search-result parsing, strict echo, DCC parse, loopback/private size/sender policy, filename sanitization) + API config/auth checks; live test starts `mock_irc_tls.py` (loopback TLS IRC with PING/VERSION/search/echo and plain loopback DCC senders) and asserts 22 checks including `MOCK_OK`, byte-exact asset download, job list entries and validation errors. Web VM test covers acquisition paths/body parsing, queue/list/cancel/retry flows, 503 config error and session reset; real-browser smoke queues a request, refreshes to `import_queued`, opens the staged import and checks the Jobs screen, with the mock server asserting `MOCK_OK`.

## Evidence

- Server: `packages/server/src/acquire.blood`, `acquire_protocol.blood`, `acquire_extract.blood`, `jobs.blood`, `api.blood`, `db.blood`, `api_tests.blood`, `mock_irc_tls.py`, `live_acquire_test.py`, `evidence/acquire-live.log`.
- Web: `packages/web/src/model.blood`, `web.blood`, `model_tests.blood`, `scripts/web_real_smoke.py`, `evidence/real-acquisition.png`, `evidence/real-jobs-acquire.png`, `evidence/web-real-smoke.txt`; wasm **1,463,274 B** SHA-256 `33928ab58e860ebfea6c4f477e53fd2ed0211bbf18c2eb50c66a4061dc7eb999`.
- Gate: `scripts/verify-m2.sh` includes `server_live_acquire` (port 18098).

## Limits

- No result picker: the worker takes the first allowed EPUB/PDF/CBZ result in the results file.
- No IRC SASL/identify/auth, server password, proxy or IPv6 support; tested against the local mock TLS server only, not a public IRC network.
- Acquisition runs in the single in-process job ticker (blocks the ticker for the short IRC/DCC exchange); no resume/range or multi-file archive import; auto-approve is not used for acquired imports (always staged for manual review).
- DCC is plaintext TCP per protocol; sender trust relies on channel membership + elevated prefix (no per-nick allowlist configuration yet).