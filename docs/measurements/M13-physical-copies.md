# M13 — Physical copies: add and edit copy metadata

**Date:** 2026-12-23  
**Scope:** add physical editions/copies to a work and edit copy ownership, condition, location and notes through the server API, Web admin work detail, tests and real-browser smoke.  
**Status:** verified offline with real server, headless Firefox, 34 Web VM tests and 89 live ingest checks.

## Commands and results

```sh
blood check
# ok: check
BLOOD_NO_VERDICT_CACHE=1 blood test packages/server
# ok listed=0 picked=17 executed=17 passed=17 failed=0 skipped=0 refused=0
cd packages/web && blood test src/model_tests.blood --engine vm
# ok listed=0 picked=34 executed=34 passed=34 failed=0 skipped=0 refused=0
python3 packages/server/live_ingest_test.py --binary <server> --port 18089
# INGEST_LIVE_TESTS passed=89 failed=0
REDSPINE_SERVER_BIN=<server> REDSPINE_SKIP_PUBLIC=1 python3 packages/web/scripts/web_real_smoke.py
# WEB REAL SMOKE OK
REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 REDSPINE_SKIP_ANDROID=1 bash scripts/verify-m2.sh
# M2_CHECKS PASS=17 FAIL=0
```

## Verified behavior

- **Add physical copy API:** `POST /api/v1/works/{id}/copies` (write auth + CSRF) accepts optional `edition_id`, `binding` (hardcover/paperback/mass_market/board_book/other/unknown, default hardcover), `location` (≤200), `ownership_status` (owned/lent/borrowed/sold/lost, default owned), `condition` (new/like_new/very_good/good/fair/poor/unknown, default unknown) and `notes` (≤2000). Without `edition_id` it creates a new physical edition for the work plus a physical copy (`acquisition_source='other'`); with an edition id it adds a copy to that edition after verifying ownership. It bumps the work revision and appends a catalog upsert, returning `201` with updated `WorkDetail`.
- **Edit copy API:** `PATCH /api/v1/copies/{id}` (write auth + CSRF) accepts any of `ownership_status`, `condition`, `location`, `notes` (validated against the schema allowlists/length caps; empty location/notes clears to null), updates the copy revision, bumps the parent work revision + catalog log and returns the updated `WorkDetail`. Empty patch → 422; invalid enum → 422; unknown copy → 404; missing CSRF → 403.
- **Work detail JSON:** `CopyDetail` now includes `notes` (and existing `location`/ownership/condition/assets).
- **Web admin:** work detail shows copy notes, an **Add physical copy** action (hardcover default), and for physical copies an **Edit copy** button opening inline **Copy location**, **Copy ownership**, **Copy condition** and **Copy notes** fields with **Save copy** / **Cancel copy edit**; responses refresh the work detail and show `Physical copy added` / `Copy updated` notices plus inline errors.
- **Tests:** server VM test extends cover/work test with add physical copy (201, paperback edition, physical copy fields, revision bump), PATCH copy (ownership/condition/clear location/notes, revision+1), invalid ownership 422, empty patch 422, CSRF 403, unknown copy 404 and invalid binding 422. Live ingest adds the same API checks (89/89). Web VM test covers notes parsing, path/body builders, select/copy edit fields, PATCH body/CSRF/kind, add-copy POST body/kind, detail updates/notices, validation error and cancel (**34/34**). Real-browser smoke adds a physical copy, edits it to `lent`/`fair`/`Shelf C`/`Borrowed by Sam`, verifies the rendered copy line and notes and saves `evidence/real-work-copy-edited.png`; `WEB REAL SMOKE OK`.
- **Android CI fix:** `build-apk.sh` now compiles with the NDK clang when present (`BLOOD_CC` = NDK clang) and resolves `ANDROID_BUILD_TOOLS` as either a version or path, fixing the fresh-runner compile and `aapt2` lookup; local APK build keeps the same SHA-256 `161e39a92c7bccefceefc3b0e68e6b1c957002ba4a4fc005af5774a0e512bf2d`.

## Evidence

- Server: `packages/server/src/detail.blood` (`handle_work_copy_add`, `handle_copy_patch`), `api.blood`, `api_tests.blood`, `live_ingest_test.py`, `evidence/ingest-live.log`.
- Web: `packages/web/src/model.blood`, `web.blood`, `model_tests.blood`, `scripts/web_real_smoke.py`, `evidence/real-work-copy-edited.png`, `evidence/web-real-smoke.txt`; wasm **1,434,573 B** SHA-256 `44356110fc768ed3525884b3e2083497159bdbd51cc010f8426f08df06a89b4a`.
- Build: `packages/android/build-apk.sh`, `.github/workflows/ci.yml`.

## Limits

- New physical copies default to a new hardcover edition; binding/edition choice is not exposed in the Web form yet (API accepts `binding`/`edition_id`), and edition/copy deletion or copy prices/acquired-at/lent-to fields are not editable.
- Copy edit form edits physical copies only in the Web UI (digital copies remain read-only in the UI though the API supports them).
- `lent_to`/`lent_at` were unused at M13 time; borrower tracking (`lent_to`) was added in M15, `lent_at` remains unused.