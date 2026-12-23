# M15 — Borrower tracking on copies (`lent_to`)

**Date:** 2026-12-23  
**Scope:** expose the existing `copies.lent_to` column through WorkDetail, copy add/patch APIs and the Web copy edit form, with automatic borrower clearing when ownership leaves `lent`.  
**Status:** verified offline: server tests **17/17**, live ingest **90/90**, Web VM **34/34**, real-browser smoke OK, offline gate **18/18**.

## Commands and results

```sh
BLOOD_NO_VERDICT_CACHE=1 blood test packages/server
# ok listed=0 picked=17 executed=17 passed=17 failed=0 skipped=0 refused=0
cd packages/web && blood test src/model_tests.blood --engine vm
# ok listed=0 picked=34 executed=34 passed=34 failed=0 skipped=0 refused=0
python3 packages/server/live_ingest_test.py --binary <server> --port 18089
# INGEST_LIVE_TESTS passed=90 failed=0
REDSPINE_SERVER_BIN=<server> REDSPINE_SKIP_PUBLIC=1 python3 packages/web/scripts/web_real_smoke.py
# WEB REAL SMOKE OK
REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 REDSPINE_SKIP_ANDROID=1 bash scripts/verify-m2.sh
# M2_CHECKS PASS=18 FAIL=0
```

## Verified behavior

- **WorkDetail / parser:** `CopyDetail` includes `lent_to` (nullable, empty string in Web parser); server selects `COALESCE(lent_to,'')`.
- **Add copy:** `POST /api/v1/works/{id}/copies` accepts optional `lent_to` (trimmed, ≤100 chars) and inserts it into the copy row.
- **Patch copy:** `PATCH /api/v1/copies/{id}` accepts optional `lent_to` (≤100 chars; empty clears to null). If `ownership_status` is changed to anything other than `lent` and `lent_to` is not supplied, `lent_to` is cleared automatically (so returning/marking a copy owned/lost does not leave a stale borrower). At least one of ownership_status/condition/location/notes/lent_to is required.
- **Web admin:** work copy line appends `· lent to <name>` when present; the inline copy edit form adds **Copy lent to** and sends it in the PATCH body; selecting a copy prefills the borrower, cancel/open reset clears it, and the smoke verifies `Copy: physical · lent · condition fair · Shelf C · lent to Sam` and `Copy notes: Borrowed by Sam` after save.
- **Tests:** server VM test asserts `lent_to` is set to `Sam` on the fetch/notes patch and cleared when a follow-up PATCH sets ownership `owned` + location `Desk`; live ingest adds the same plus a check that ownership away from lent clears `lent_to`; Web VM copy test asserts `lent_to` in the PATCH body, parses it back in the response and resets on cancel; real-browser smoke edits/scans it on the copy.

## Evidence

- Server: `packages/server/src/detail.blood`, `api_tests.blood`, `live_ingest_test.py`, `evidence/ingest-live.log`.
- Web: `packages/web/src/model.blood`, `web.blood`, `model_tests.blood`, `scripts/web_real_smoke.py`, `evidence/real-work-copy-edited.png`, `evidence/web-real-smoke.txt`; wasm **1,437,812 B** SHA-256 `1c8a10f08ea4365fafa5e2575d1c405a27384beaf08f946e89bed9f15ef77547`.
- Docs: `README.md`, `docs/measurements/README.md`, `packages/server/RESULTS.md`, `packages/web/RESULTS.md`.

## Limits

- Only a free-text borrower name is stored; no due date, lending history, borrower contact list or notifications (`lent_at` remains unused).
- Lending is edited in Web admin only; Android/device clients receive `lent_to` via work detail metadata only if they call it.