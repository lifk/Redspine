# M12 — Manual work metadata editing in the Web admin

**Date:** 2026-12-23  
**Scope:** edit title, subtitle and authors on the work-detail screen using the existing `PATCH /api/v1/works/{id}` contract, refresh the detail and metadata sources, and cover it in the real-browser smoke.  
**Status:** verified offline with real server, headless Firefox and 33 Web VM tests.

## Commands and results

```sh
blood check
# ok: check
cd packages/web && blood test src/model_tests.blood --engine vm
# ok listed=0 picked=33 executed=33 passed=33 failed=0 skipped=0 refused=0
REDSPINE_SERVER_BIN=<server> REDSPINE_SKIP_PUBLIC=1 python3 packages/web/scripts/web_real_smoke.py
# WEB REAL SMOKE OK
REDSPINE_PREVIEW_STATE=/tmp/redspine-preview-test bash scripts/preview.sh --smoke
# PREVIEW_SMOKE_OK
REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 REDSPINE_SKIP_ANDROID=1 bash scripts/verify-m2.sh
# M2_CHECKS PASS=17 FAIL=0
```

## Verified behavior

- **Model:** `work_patch_body(title, authors_raw, subtitle)` always sends `title`, `authors` (trimmed, comma-split) and `subtitle` (so the subtitle can be cleared); `Model.save_work_edit` validates via `validate_add`, queues `PATCH /api/v1/works/{id}` with CSRF as `Await.SaveWork`, shows busy/error/notice (`Work metadata saved`), updates the stored `WorkDetail`, refills edit fields from the response, and refreshes `GET /api/v1/works/{id}/metadata` so user claims/locks reflect the edit. Editing fields are populated from the loaded `WorkDetail` and cleared when opening another work.
- **UI:** new **Edit work metadata** card on work detail (after the reading progress panel) with **Work title**, **Work subtitle**, **Work authors** fields and **Save work metadata**; inline validation/server errors and success notice. Help text notes authors are comma-separated and saving records user claims.
- **Server:** reuses `handle_work_patch` (already covered by live ingest checks): trims/validates title 1..200, authors 1..50 × 1..100, subtitle ≤300, description ≤10000, updates work_search/contributions, revises the work, appends a catalog log upsert and records user claims for changed fields.
- **Tests:** Web VM test opens a work (populates edit fields), rejects blank title, sends PATCH with updated title/authors/subtitle and asserts the JSON body/CSRF/kind, applies the response (notice, fields, work detail), triggers metadata refresh, and surfaces a 422 validation error. Real-browser smoke edits Work subtitle to `River Edition`, saves, waits for `Work metadata saved`, verifies the notice/detail fields and captures `evidence/real-work-metadata-edit.png`; the rest of the work-detail reading/cover/metadata checks and end-of-run SQLite assertions still pass.
- **Preview:** `scripts/preview_seed.py` now polls `GET /api/v1/imports/{id}` until background analysis leaves `awaiting_analysis` before PATCHing authors and approving, so the downloaded preview bundle seeds correctly with the async ingest pipeline.

## Evidence

- Web: `packages/web/src/model.blood`, `web.blood`, `model_tests.blood`, `scripts/web_real_smoke.py`, `evidence/real-work-metadata-edit.png`, `evidence/web-real-smoke.txt`; wasm **1,415,523 B** SHA-256 `db1c9669c63049911d4a515add657c83b002aed11b714ca722719cde0cd0c1ff`.
- Scripts: `scripts/preview_seed.py`.
- Docs: `packages/web/RESULTS.md`, `README.md`, `docs/measurements/README.md`.

## Limits

- Description editing is not exposed in this form (only title/subtitle/authors); editions/copies/assets remain read-only in Web admin.
- Saving always sends title/authors/subtitle (no partial diff or optimistic conflict check against revision); no undo/history beyond metadata claims.
- Work-detail refresh remains explicit; reading progress/annotations are not re-fetched after saving metadata.