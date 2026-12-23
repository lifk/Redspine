# M18 — Server-side cover resize variants (thumbnail and large)

**Date:** 2026-12-23  
**Scope:** on-demand server-side cover resizing with `pkg/image`, content-addressed variant caching, API URL fields, variant serving/ETag/304, and Web admin usage (thumbnail on cards, large on work detail).  
**Status:** verified offline: server tests **20/20**, Web VM tests **37/37**, real-browser smoke OK (thumb + large URLs), offline gate **PASS=19 FAIL=0**.

## Commands and results

```sh
BLOOD_NO_VERDICT_CACHE=1 blood test packages/server
# ok listed=0 picked=20 executed=20 passed=20 failed=0 skipped=0 refused=0
cd packages/web && blood test src/model_tests.blood --engine vm
# ok listed=0 picked=37 executed=37 passed=37 failed=0 skipped=0 refused=0
REDSPINE_SERVER_BIN=<server> REDSPINE_SKIP_PUBLIC=1 python3 packages/web/scripts/web_real_smoke.py
# WEB REAL SMOKE OK
REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 REDSPINE_SKIP_ANDROID=1 bash scripts/verify-m2.sh
# M2_CHECKS PASS=19 FAIL=0
```

## Verified behavior

- **Resizing:** `pkg/image` added as a server dependency. `cover_generate_variant` decodes the stored original (PNG/JPEG/WebP etc. supported by `pkg/image`), preserves aspect ratio, downscales only (never upscales), flattens onto white and encodes JPEG quality 82:
  - `thumb`: max 180×270
  - `large`: max 720×1080
- **Caching/storage:** variants compute deterministic paths `<blob_dir>/cover_variants/<variant>/<sha>.jpg`; missing variants are generated on first request and written atomically, then reused. Original cover blob is unchanged.
- **Serving:** `GET /api/v1/images/{id}/cover?variant=thumb|large` requires the same authentication as the original, returns JPEG bytes, variant ETag (`"sha256:<sha>-<variant>"`), `If-None-Match` → 304, `Cache-Control: private, max-age=86400`, `X-Redspine-Image-Variant`, and actual `X-Redspine-Image-Size`. Unknown variant → 400 `validation_failed`; base `/cover` keeps original bytes/content type/ETag.
- **Work API/Web:** `WorkView` and `WorkDetail` add `cover_thumb_url` and `cover_large_url`; existing `cover_url` is unchanged for compatibility. Web cards/dashboard request thumbnails via `api_covers`; work detail preview requests the large variant, with fallback to `cover_url` for older responses. When grids reuse the 200-entry `api_covers` map, no extra JS changes were needed.
- **Tests:**
  - New server test **20/20** builds an 800×1200 PNG via `image.png_encode`, stores it as a cover, verifies API fields, fetches `thumb` (JPEG 180×270), verifies caching (second fetch same bytes) and 304, fetches `large` (JPEG 720×1080), rejects unknown variant 400, preserves original PNG bytes, and checks 401 unauthenticated.
  - Web VM tests **37/37** verify parsing of `cover_thumb_url`/`cover_large_url` on work lists and work details, including legacy responses without the fields.
  - Real-browser smoke verifies Work detail uses `?variant=large` through provider fetch and local cover upload, Library and Dashboard cards load `?variant=thumb` images with non-zero natural dimensions, and saves refreshed screenshots.

## Evidence

- Server: `packages/server/package.blood`, `package.lock`, `src/covers.blood`, `src/catalog.blood`, `src/detail.blood`, `src/model.blood`, `src/api_tests.blood`, `RESULTS.md`.
- Web: `packages/web/src/model.blood`, `src/model_tests.blood`, `src/web.blood`, `scripts/web_real_smoke.py`, `evidence/real-library-cover.png`, `evidence/real-dashboard.png`, `evidence/real-work-cover-replaced.png`, `evidence/web-real-smoke.txt`; wasm **1,464,746 B** SHA-256 `78ee663dacf336d38b4fb8855c044240146e1a9016a8536b35acd2f32d798a9e`.
- Docs: `README.md`, `docs/DEVELOPMENT.md`, `docs/measurements/README.md`, `packages/server/RESULTS.md`, `packages/web/RESULTS.md`.

## Limits

- Only two sizes (`thumb`, `large`) and JPEG output; no additional variants, WebP/AVIF output or client-side crop/zoom.
- Variants are generated lazily on first request (first request pays resize cost); no background pre-generation and no eviction policy.
- Animated images/alpha transparency are flattened to the first frame/white; no `srcset` negotiation (URLs are explicit).
- Variant cache files live under the blob directory and are copied by backups; they can be deleted safely and regenerated.