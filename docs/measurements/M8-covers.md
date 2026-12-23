# M8 — Cover image pipeline + Web cover rendering

**Date:** 2026-12-23  
**Scope:** fetch/store/serve provider cover images; render real covers in Web admin Library + Dashboard.  
**Status:** verified offline with fixture provider, real server and headless Firefox.

## Commands and results

```sh
# from repo root with Blood v0.0.19 on PATH
blood check
# ok: check
blood test packages/server
# ok listed=0 picked=15 executed=9 passed=15 failed=0 skipped=0 refused=0 cached=6
cd packages/web && blood test src/model_tests.blood --engine vm
# ok listed=0 picked=30 executed=30 passed=30 failed=0 skipped=0 refused=0
REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 REDSPINE_SKIP_ANDROID=1 bash scripts/verify-m2.sh
# M2_CHECKS PASS=17 FAIL=0
```

## Verified behavior

- Migration adds `image` + `works.cover_image_id`. Fixture metadata enrichment stores an 886-byte PNG cover under `<blob_dir>/covers/<sha>`; work list/detail return `cover_image_id` and `cover_url`.
- `GET /api/v1/images/{id}/cover` returns 200 `image/png` with ETag/`private, max-age=86400`, 304 on matching `If-None-Match`, 401 unauthenticated, 404 unknown. Non-allowlisted cover hosts are rejected.
- Real Firefox smoke: Library and Home/Dashboard each load an image from `/api/v1/images/<id>/cover` (natural size 180×260) inside `#covers`; screenshots `real-library-cover.png` and `real-dashboard.png`. Cards without covers retain colored placeholder initials.

## Evidence

- Server: `packages/server/src/covers.blood`, `packages/server/src/api_tests.blood` metadata/cover assertions, `packages/server/RESULTS.md`.
- Web: `packages/web/web/{host.js,window.js,admin.css}`, `packages/web/src/web.blood`, `packages/web/RESULTS.md`.
- Wasm 1,383,938 B SHA-256 `c3a28c90182d98a0755accfa0c75b501e36dc0899be4223c88531fb01697e923`.

## Limits at M8 (partly superseded by M9)

- First successful provider cover was kept at M8 time; replace/remove, embedded EPUB/PDF extraction and bounded retry jobs are covered in [M9-cover-management.md](M9-cover-management.md).
- Still open: user-uploaded cover files, resizing/size variants, Android cover display.
