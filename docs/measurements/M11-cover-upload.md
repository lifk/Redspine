# M11 — Local cover image upload

**Date:** 2026-12-23  
**Scope:** upload raw PNG/JPEG/WebP cover bytes from the Web admin work-detail Cover panel and replace the work cover.  
**Status:** verified offline with real server, headless Firefox, 83-check ingest suite and 63-check sync suite.

## Commands and results

```sh
blood check
# ok: check
BLOOD_NO_VERDICT_CACHE=1 blood test packages/server
# ok listed=0 picked=17 executed=17 passed=17 failed=0 skipped=0 refused=0
cd packages/web && blood test src/model_tests.blood --engine vm
# ok listed=0 picked=32 executed=32 passed=32 failed=0 skipped=0 refused=0
python3 packages/server/live_ingest_test.py --binary <server> --port 18089
# INGEST_LIVE_TESTS passed=83 failed=0
python3 packages/server/live_sync_test.py --binary <server> --port 18083
# SUMMARY: 63 passed, 0 failed
REDSPINE_SERVER_BIN=<server> REDSPINE_SKIP_PUBLIC=1 python3 packages/web/scripts/web_real_smoke.py
# WEB REAL SMOKE OK
REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 REDSPINE_SKIP_ANDROID=1 bash scripts/verify-m2.sh
# M2_CHECKS PASS=17 FAIL=0
```

## Verified behavior

- **API:** `POST /api/v1/works/{id}/cover/upload` requires web write auth + CSRF, reads raw request bytes (route uses buffered body; server-wide `max_body` raised to 4 MiB, handler cap `COVER_MAX_BYTES` 2 MB), validates image magic (PNG/JPEG/WebP) and work existence, stores the content-addressed blob/`image` row with source `upload`, forces the work cover selection (revision bump + catalog log) and returns the updated `WorkDetail`. Empty body → 422 `validation_failed`; non-image → 422 `cover_invalid_image`; missing CSRF → 403; unknown work → 404.
- **Web admin:** the top bar has a **Cover image** file picker (PNG/JPEG/WebP); work-detail Cover panel has **Upload cover file** (available alongside Replace URL, Fetch from providers, Remove). Model enqueues `COVER_UPLOAD` for `/api/v1/works/{id}/cover/upload`; `host.js` sends the selected file bytes with CSRF and Content-Type, delivers `WorkDetail`, and the preview refreshes with notice `Cover uploaded` (error states shown inline).
- **Tests:** server VM cover test asserts CSRF 403, successful PNG upload (200, new `WorkDetail` url, served 886-byte PNG), invalid bytes 422 and empty body 422. Web VM cover test asserts `COVER_UPLOAD` request path/csrf/kind, success notice/updated detail and invalid-image error. Live ingest adds JPEG replacement (old cover id changes, served bytes byte-exact), invalid bytes 422, missing CSRF 403 and unknown work 404. Real-browser smoke selects a 1×1 PNG in the Cover image picker, uploads it, waits for `Cover uploaded`, verifies the preview `src` changes to the newly stored `/api/v1/images/<id>/cover` and saves `evidence/real-work-cover-uploaded.png`.
- **CI:** core wasm build moves to clang-22 + `libclang-rt-22-dev-wasm32` and scopes compiler env vars to the core job (Android keeps NDK clang 21); TLS fixtures generate the expired cert portably with `openssl ca`; Android `setup-android` no longer requests the removed `tools` package; the public-network smoke opens the Library add panel before typing the metadata lookup title.

## Evidence

- Server: `packages/server/src/covers.blood` (`handle_work_cover_upload`), `api.blood`, `main.blood`, `api_tests.blood`, `live_ingest_test.py`, `live_sync_test.py`.
- Web: `packages/web/src/model.blood`, `web.blood`, `model_tests.blood`, `web/host.js`, `web/index.html`, `scripts/web_real_smoke.py`, `evidence/real-work-cover-uploaded.png`; wasm **1,406,659 B** SHA-256 `4163df92174e8186f074b3448b2331ca57fb13348cb8269cf7614905c52164ce`.
- Docs: `packages/server/RESULTS.md`, `packages/web/RESULTS.md`.

## Limits

- No client-side resizing, cropping or multi-size variants; uploads are capped at 2 MB raw and limited to PNG/JPEG/WebP magic; JPEG/WebP width/height metadata stays 0 (only PNG dimensions parsed).
- The cover file picker is a separate top-bar input rather than a native file dialog opened from the panel button.
- Replacing a cover does not delete previously stored content-addressed image rows/blobs.