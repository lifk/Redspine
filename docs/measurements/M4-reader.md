# M4 — Reading views, book detail and Android EPUB reader (Blood v0.0.19)

**Date:** 2026-12-23 · **Android package:** `packages/android` (`redspine_android_core` + `redspine_android`) · **Server:** `packages/server`.

## Server additions

- `GET /api/v1/works/{id}` now returns the full aggregate (`WorkDetail`): work fields + `editions` → `copies` → `assets` metadata (`id, sha256, byte_size, format, media_type, original_filename, state, coord_space, coord_total, coord_version`). `POST /api/v1/works` still returns `WorkView`; list/search unchanged.
- `GET /api/v1/works/{id}/reading`: derived per-user view from the durable sync log — per ready asset `coord_total/version`, `covered_units`, canonical `ranges`, frontier/furthest/max-visited, `suggested_finish`, per-device `positions` (`kind,page,global_offset,progression_milli,reason,seq`); `reading_states`; current `annotations` (including conflict copies). Never accepts writes.
- `GET /api/v1/annotations?work_id=&asset_id=&kind=`: caller's current (non-deleted) annotations and conflict copies, filterable.
- `GET /api/v1/reading/overview`: derived dashboard — counts (`unread`, `reading`, `finished`, `with_progress`) and one entry per work (latest ready asset) with title/authors, status/rating, covered units, annotation count, and resume position (latest `seq`).
- `GET/HEAD /api/v1/assets/{id}/file`: original bytes with `ETag` + `If-None-Match` → 304, `Accept-Ranges: bytes`, single `Range` (`bytes=a-b`, `bytes=a-`, `bytes=-n`) → 206 `Content-Range`, invalid → 416, `If-Range` honored; HEAD returns headers/Content-Length with no body.
- `DELETE /api/v1/works/{id}`: cookie+CSRF or Bearer; soft-deletes work/editions/copies/assets in one transaction and appends a catalog `delete` event so `/sync/catalog` reports `data:null`; asset download then 404.

## Android reader + progress sync

Implemented in `packages/android` (existing pairing/catalog/status flows retained):

- Copied the pure Blood reader library into `core/` (`epub.blood`, `dom.blood`, `text.blood`, `flow.blood`, `layout.blood`, `ranges.blood`; `xml`/`zip` deps); added `core/reader.blood` with flat page list (flow/page index, canonical global ranges via `page_ranges_global`, progression, line text), resume-page lookup, UUIDv7/HLC and `position.update` / `read.evidence` op builders + outbox codec.
- Catalog books now have a **Read** action: fetch work detail → pick first ready EPUB asset → download `/assets/{id}/file` into app-private cache `files/books/<asset>.epub` → parse/layout with the Blood reader → Reader screen (title, `Page N of M`, `% read`, covered units, page lines as text boxes, Prev/Next, Back).
- Resume: fetches `/works/{id}/reading`, picks the asset's position with highest `seq`, opens the page containing/serving that `global_offset`.
- **Dwell-gated sync:** records page visibility time from host events; on Prev/Next/leave, if dwell ≥ 2 s enqueues `read.evidence` for the previous page's canonical ranges, always enqueues `position.update` for the new page (`page_turn`/`jump`); pushes to `POST /api/v1/sync/ops` with Bearer, device_id, log_epoch from `/sync/status`, retrying once on 409. Pending ops persist in `files/outbox.txt` and retry on next startup/refresh/open; accepted/duplicates clear the outbox, rejected are logged/dropped; status line shows `Sync seq N`/offline pending count. No token in logs/status/evidence.
- `files/status.txt` extended with reader/book fields for runtime assertions.

## Verification

```text
packages/android/run-tests.sh:
  ok: check
  ok listed=0 picked=20 executed=8 passed=20 failed=0 skipped=0 refused=0 cached=12
  ok: check
packages/android/build-apk.sh:
  artifacts/redspine-android-debug.apk = 1,864,108 bytes
  SHA-256 1e17a8d6421a7405b82c9bca7b7fe2806586b5bde9e7df7572a59e0861ab34e8
  v3 signed, 16 KiB aligned, arm64-v8a, no classes.dex
python3 packages/android/scripts/reader_runtime_test.py   (independently re-run by parent)
  SUMMARY: 47/47 checks passed, 0 failed
python3 packages/android/scripts/runtime_test.py
  SUMMARY: 56/56 checks passed, 0 failed
```

Reader runtime evidence (`packages/android/evidence/reader/`): real server upload/approve of `mini.epub`; catalog shows "The Quiet River"; 4-page pagination; `screen=reader`; page 1 read after ≥2 s dwell + Next records evidence `[0,302)` and position `page=2 global_offset=302 progression=428`; short-dwell Prev (<2 s) adds only a position; relaunch resumes page 2 (`reason=jump`, `covered 302/704`); offline outbox survives and retries to `covered=537 ranges=[0,537)` at page 3; no crashes, no token in logs/status/evidence/server log. Screenshots: `evidence/reader/shots/01..07*.png` (catalog, reader pages 1/2, prev, catalog back, resumed page 2, offline page 3).

Server live checks after additions: `live_ingest_test.py` **57/57**, `live_sync_test.py` **63/63** (includes work detail, Range/HEAD/304, work reading view, annotations, overview, delete + catalog delete event).

## Limitations / next

- **EPUB reader only.** Android PDF assets show an unsupported message; PDF page rendering on Android (PDFium ABI or platform bridge + bitmap display) still to do.
- Reader paginates with the pure layout engine's abstract pixel units and renders lines as text boxes (no real Vulkan glyph shaping/metrics, images, CSS layout, RTL, tables); selection/highlight UI and annotation sync not implemented yet.
- Dwell is evaluated on navigation/leave events (no timer-only flush/background accounting); outbox/conflict handling is basic (no full pull-based annotation merging).
- Android still has no TLS, Keystore-encrypted token storage, soft-keyboard IME, or physical-device validation (emulator ARM64 translation).
- Server reading overview picks the latest ready asset per work; annotation list ignores pagination cursor; Range is single-range only; no `If-Range` date/ETag weak forms.
## Addendum — annotations, synced web progress, work editing (2026-12-23)

- **Server:** `PATCH /api/v1/works/{id}` edits title/subtitle/description/authors, rewrites FTS/work_search + contributions, bumps revision and catalog log; `GET /api/v1/works/{id}/reading`, `/annotations`, `/reading/overview` (above) wired; ingest live suite **62/62**, sync **63/63**.
- **Android:** line-based canonical selection in the reader (`ReaderLine` ranges), highlight mode with optional note field, highlight markers + list, `annotation.create`/`annotation.delete` in the persistent outbox, pull/display from `/works/{id}/reading`, tombstone filtering; 4 new core tests (**24/24**), **65/65** reader runtime checks (highlight range `539..552` "Chapter Three" with note, reload persists, delete tombstone synced, no token leaks), base runtime **56/56**; APK **1,933,740 B** SHA-256 `909f383d…e0137`.
- **Web:** Work detail fetches `/works/{id}/reading` and shows progress (`302 / 704 units · 43%`), ranges, state/rating/notes, latest position, annotations (incl. conflict labels); Catalog shows Continue-reading overview; two-step Delete book (`DELETE` + CSRF) returns to catalog with notice. VM tests **25/25**, wasm **1,106,097 B** zero imports, stub + real-server Firefox smoke OK (browser fetch log + SQLite soft-delete/catalog assertions).
- Remaining gaps unchanged: Android PDF viewer, cross-page selection/note edit UI, TLS/Keystore/soft IME on Android, metadata claims/cache/jobs, acquisition worker, sync compaction, physical device testing.

## Addendum — Android PDF fixed-pages reader (2026-12-23)

- **Android PDF reader:** PDF assets now open on-device in the v1 `fixed_pages` space (page `p` ↔ `[p, p+1)`). Pinned PDFium `chromium/8218` (`libpdfium.so`, fetched/verified by `packages/android/tools/fetch-pdfium.sh`, packaged in the APK) rasterizes pages via `pdfium_shim.c`; a new Vulkan sampled-image pass in the Android host (`vulkan_image_android.c`, `shaders/image.*`, `blood_ui_image`) displays page images with Prev/Next navigation. PDFium page count is validated against server `coord_total`; a mismatch disables evidence/position sync with a `page_count_mismatch` diagnostic. Dwell-gated evidence uses `ranges:[[p,p+1]]` and `layout_fingerprint:"pdf_pages_v1"`; positions use `locator.kind:"fixed_pages"`; resume/jump works across relaunch.
- **Verified:** `packages/android/run-tests.sh` **26/26** native tests (2 new PDF tests); `scripts/pdf_runtime_test.py` **37/37** checks (upload→catalog→PDF open→1024×768 raster→page turn evidence/position→short-dwell Prev→relaunch resume→jump); `scripts/reader_runtime_test.py` **65/65** EPUB/highlight regression; APK **5,509,620 B** SHA-256 `16b69f99…7474f` with `libpdfium.so`. Evidence: `packages/android/evidence/pdf/`, `packages/android/RESULTS.md`.
- **Remaining gaps:** PDF zoom/pan/rotation, PDF TOC/bookmarks, PDF text search/highlights (not v1), cross-page selection/note edit UI, Android soft-keyboard IME polish, metadata claims/cache/jobs, acquisition worker, sync compaction, hosted emulator runtime, physical-device testing.

## Addendum — Android HTTPS/TLS + Keystore token storage (2026-12-23)

- **Android HTTPS + Keystore:** `server_url` accepts `http://host:port` and `https://host[:port]`; HTTPS uses platform `HttpsURLConnection` on a worker thread with platform certificate-chain + hostname verification and optional explicit `ca_file` trust anchors (verification never disabled; no plaintext fallback). Bearer tokens are persisted only as AndroidKeyStore AES-256-GCM ciphertext `token_enc=v1:<iv>:<ct>`; legacy plaintext config migrates on bootstrap; Forget/401 delete the key.
- **Verified:** core **26/26**; `scripts/tls_runtime_test.py` **41/41** (real server behind TLS proxy: HTTPS pair/catalog/status/EPUB download/reading/sync-ops POST, relaunch Keystore decrypt, rogue-CA and wrong-hostname rejection before any request, Forget key deletion + stale-ciphertext rejection, recovery key regeneration); base **57/57**, EPUB/highlights **65/65**, PDF **37/37**; APK **5,546,484 B** SHA-256 `8f31f1e8…af404`. Evidence: `packages/android/evidence/tls/`, `packages/android/RESULTS.md`.
- **Preview for feedback:** `bash scripts/preview.sh` runs the real server + Web admin with seeded EPUB/PDF/catalog-only work and prints login + pairing code; `.github/workflows/preview.yml` builds, smoke-tests and uploads `redspine-preview-bundle` (extract + `./scripts/preview.sh`).

## Addendum — EPUB contents/search + Web Devices & pairing (2026-12-23)

- **EPUB reader:** table of contents from EPUB3 nav / EPUB2 NCX with heading fallback; Contents panel jumps chapters with synced `jump` positions; in-book search over laid-out pages with Find, Prev/Next hit and clickable hit list. PDF stays MVP (fixed pages only). Core **27/27**; EPUB runtime **72/72**; base **57/57**, PDF **37/37**, TLS **41/41**; APK **5,571,060 B** SHA-256 `b69aa1a5…172e`.
- **Web admin:** new **Devices** tab creates pairing codes (code/expiry/QR payload) and lists/revokes paired devices via the existing API; VM tests **26/26**; real Firefox smoke creates a pairing code and revokes the seeded device (`WEB REAL SMOKE OK`); wasm **1,127,128 B**. Evidence: `packages/web/evidence/real-devices.png`, `real-pairing-code.png`, `real-device-revoked.png`.
