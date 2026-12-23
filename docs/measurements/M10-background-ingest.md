# M10 — Background ingest analysis and auto-approve

**Date:** 2026-12-23  
**Scope:** asynchronous upload completion, durable `ingest.analyze` queue with background worker ticker, conservative EPUB auto-approve, and Web admin job/auto-approve UI.  
**Status:** verified offline with real server, headless Firefox and the 78-check ingest suite.

## Commands and results

```sh
# from repo root with Blood v0.0.19 on PATH
blood check
# ok: check
BLOOD_NO_VERDICT_CACHE=1 blood test packages/server
# ok listed=0 picked=17 executed=17 passed=17 failed=0 skipped=0 refused=0
cd packages/web && blood test src/model_tests.blood --engine vm
# ok listed=0 picked=32 executed=32 passed=32 failed=0 skipped=0 refused=0
python3 packages/server/live_ingest_test.py --binary <server> --port 18089
# INGEST_LIVE_TESTS passed=78 failed=0
REDSPINE_SERVER_BIN=<server> REDSPINE_SKIP_PUBLIC=1 python3 packages/web/scripts/web_real_smoke.py
# WEB REAL SMOKE OK
REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 REDSPINE_SKIP_ANDROID=1 bash scripts/verify-m2.sh
# M2_CHECKS PASS=17 FAIL=0
```

## Verified behavior

- **Async upload completion:** `POST /api/v1/uploads/{id}/complete` accepts a JSON body `{"auto_approve":true|false}` (defaults to `REDSPINE_INGEST_AUTO_APPROVE`, off when unset), creates an `ingest_stage` row in `awaiting_analysis`, enqueues a durable `ingest.analyze` job (max 3 attempts) and returns `201 {staged_import_id, state:"awaiting_analysis", job_id, ...}`. Route buffering was changed from `discard` to `work_buf` so the body is readable; previously the endpoint returned 413 for JSON bodies.
- **Background worker:** `main.blood` installs `BackgroundJobsTicker`, a 500 ms http ticker running up to 4 queued jobs per tick via `job_run_all`. `ingest.analyze` decodes `IngestAnalyzePayload`, calls `ingest_process_staged` and maps extraction failures to retry/backoff (missing stage or missing blob retry up to 3 attempts with the standard job backoff; invalid analysis marks the stage `failed` and the job `succeeded` with the resulting stage state).
- **Import detail jobs:** `GET /api/v1/imports/{id}` and list items include `job_id/job_state/job_error/job_progress` from the latest `ingest.analyze` job for the stage.
- **Conservative auto-approve:** after analysis, a stage with `auto_approve=1` is approved automatically only when the file format is EPUB, the EPUB embedded metadata has both non-empty title and authors, and no existing active work shares the same normalized title + author set. Otherwise it lands in `needs_review` for human review. Auto-approval creates work/edition/copy/asset through the same approval path (revision, catalog log, embedded cover attach).
- **Web admin:** upload panel now has an `Auto-approve: off/on` toggle sent in the complete body; `host.js` posts the JSON body, and when completion returns `awaiting_analysis` polls `GET /api/v1/imports/{id}` (up to ~20 s) before delivering the final state to wasm. Import list/detail show `Analysis job: <state> · <progress>%` with error/id detail; awaiting-analysis note; `handle_complete` notices for `awaiting_analysis` and `approved` (`Uploaded — auto-approved`).
- **Tests:** server VM test covers `ingest.analyze` missing-stage retry/backoff (attempts 1→2→3, `run_after` gating, terminal `failed`), cancel and retry reset. Web VM test covers auto-approve toggle request body, awaiting_analysis response handling and polling requests, import job field parsing and auto-approved notice. Live ingest adds async complete, import job visibility, `/jobs/run` processing, background ticker auto-approval with embedded cover served byte-exact (886 B PNG), jobs list containing the succeeded `ingest.analyze` job, and duplicate title/author staying `needs_review`. Real-browser smoke exercises the auto-approve toggle, watcher polling to detail, and Jobs screen showing `ingest.analyze`.
- **CI:** workflow fixed (job-level `runner.temp` context removed), fresh runners fetch Blood package receipts, clang-20 installed for `getelementptr nuw` wasm codegen, Android setup-android no longer requests removed `tools` package, and TLS fixture generation uses `openssl ca` for compatibility with OpenSSL 3.0.

## Evidence

- Server: `packages/server/src/uploads.blood`, `jobs.blood`, `main.blood`, `db.blood` (migration 11), `api_tests.blood`; `packages/server/live_ingest_test.py`; `packages/server/evidence/ingest-live.log`.
- Web: `packages/web/src/model.blood`, `web.blood`, `model_tests.blood`, `web/host.js`, `scripts/web_real_smoke.py`; wasm **1,405,464 B** SHA-256 `1e9994fbb139fc71de5bdbcc59205e65463afbd3fda588844d1142919c1d2245`.
- Docs: `packages/server/RESULTS.md`, `packages/web/RESULTS.md`.

## Limits

- Auto-approve is intentionally conservative (EPUB with embedded title+authors and no same title/author work); PDFs, missing authors, metadata conflicts and duplicates still go to review.
- Web watcher polling is bounded (~20 s) and then shows `awaiting_analysis`; user can Refresh to see final state. No push/SSE progress.
- Jobs are processed in-process by one 500 ms ticker (up to 4 per tick); no multi-worker leasing across processes.
- No automatic retry UI for failed analysis beyond the Jobs screen retry control; no rate limit or upload quotas yet.