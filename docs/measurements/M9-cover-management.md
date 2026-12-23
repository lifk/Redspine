# M9 — Cover management, embedded cover extraction and retry jobs

**Date:** 2026-12-23  
**Scope:** user replace/remove/provider fetch on work detail; embedded EPUB/PDF covers on import; bounded cover.fetch retry/backoff jobs.  
**Status:** verified offline with real server, headless Firefox and the 70-check ingest suite.

## Commands and results

```sh
# from repo root with Blood v0.0.19 on PATH
blood check
# ok: check
BLOOD_NO_VERDICT_CACHE=1 blood test packages/server
# ok listed=0 picked=16 executed=16 passed=16 failed=0 skipped=0 refused=0
cd packages/web && blood test src/model_tests.blood --engine vm
# ok listed=0 picked=31 executed=31 passed=31 failed=0 skipped=0 refused=0
python3 packages/server/live_ingest_test.py --binary <server> --port 18089
# INGEST_LIVE_TESTS passed=70 failed=0
REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 REDSPINE_SKIP_ANDROID=1 bash scripts/verify-m2.sh
# M2_CHECKS PASS=17 FAIL=0
```

## Verified behavior

- **Management:** `POST/DELETE /api/v1/works/{id}/cover` provider fetch, forced allowlisted URL replace, remove, 422 invalid host, CSRF 403; updated WorkDetail cover fields. Web panel renders preview and actions; smoke checks remove/replace/provider-fetch and saves `real-work-cover-replaced.png`.
- **Embedded covers:** upload of EPUB with `properties="cover-image"` attaches the 886-byte PNG on approval; upload of a PDF with a DCTDecode JPEG XObject attaches the 741-byte JPEG on approval; both served byte-exact through `/api/v1/images/{id}/cover`.
- **Retry/backoff:** `cover.fetch` retries transient failures at 1 s and 4 s delays, reaches `failed` after 3 attempts, does not re-run before `run_after`, and a later successful job stores the cover.

## Evidence

- Server: `packages/server/src/covers.blood`, `uploads.blood`, `jobs.blood`, `api_tests.blood` cover management test, `live_ingest_test.py` embedded cover checks, `spikes/s1-s2-reader/src/epub.blood`.
- Web: `packages/web/src/model.blood`/`web.blood` cover panel, `web_real_smoke.py` cover management checks; wasm 1,396,037 B SHA-256 `9c928ca854748011c6dd07dee691d512f64391283cf97a0b0b9de56e5af09ec6`.
- Docs: `packages/server/RESULTS.md`, `packages/web/RESULTS.md`.

## Limits

- PDF embedded extraction supports JPEG/DCTDecode XObject images on the first four pages; no Flate/JPX conversion or cover rendering.
- No local cover file upload/crop/resize/variants yet; allowlisted OpenLibrary URL + fixture mode only.
- No retroactive embedded-cover extraction for already-imported works; no cover removal retention policy (image rows/blobs remain content-addressed).
