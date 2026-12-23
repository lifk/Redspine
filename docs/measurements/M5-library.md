# M5 — Metadata cache/claims/jobs + Web admin metadata & Jobs

**Date:** 2026-12-23  
**Scope:** server metadata cache, claims/locks/review, durable `metadata.enrich` job queue; Web admin work-detail Metadata sources panel and Jobs screen.  
**Status:** verified on synthetic/fixture data and live offline gate; public provider smoke not rerun in this pass.

## What changed

- **Server migration 9:** `metadata_cache`, `metadata_claim`, `metadata_lock`, `job`.
- **Server routes:** cached `GET /api/v1/metadata/lookup` (`X-Redspine-Metadata-Cache/Outcome/Cache-Key`), `GET/POST /api/v1/works/{id}/metadata[/enrich|accept|lock]`, `GET /api/v1/jobs`, `POST /api/v1/jobs/run`, `POST /api/v1/jobs/{id}/cancel|retry`.
- **Enrichment rules:** provider claims stored with source/ref/confidence; only empty unlocked fields auto-filled (`first_published` from fixture year); accept applies + locks; lock toggle; user/import initial claims recorded for provenance.
- **Offline fixture provider:** `REDSPINE_METADATA_FIXTURE=1` deterministic candidates + explicit no-match (`isbn=9780000000002`, `q=zzzz-no-match`) for cache/tests without network.
- **Web admin:** work detail Metadata sources panel (claims/provenance, lock/unlock, accept, re-enrich with optional ISBN) and Jobs nav screen (list/run/cancel/retry).

## Commands and results

```sh
# from repo root with Blood v0.0.19 on PATH
blood check
# ok: check
blood test packages/server
# ok listed=0 picked=15 executed=9 passed=15 failed=0 skipped=0 refused=0 cached=6
blood test packages/web/src/model_tests.blood --engine vm
# ok listed=0 picked=30 executed=30 passed=30 failed=0 skipped=0 refused=0
REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 REDSPINE_SKIP_ANDROID=1 bash scripts/verify-m2.sh
# M2_CHECKS PASS=17 FAIL=0
```

Live checks inside the gate: egress TLS 21/21, server live contract 78/78, sync 63/63, ingest 62/62, Web real Firefox smoke OK (metadata lock/unlock, fixture re-enrich claims, Jobs screen, imports/delete/devices).

## Evidence

- Server: `packages/server/RESULTS.md` metadata section; tests `packages/server/src/api_tests.blood`.
- Web: `packages/web/RESULTS.md` metadata/jobs extension; screenshots `packages/web/evidence/real-metadata-sources.png`, `real-jobs.png`; wasm 1,318,728 B SHA-256 `14f7e7f1f47a2ef849bc18067131759c182bc3acd5678ca416177125e804f70d`.

## Known gaps

- Only OpenLibrary + test fixture providers; no Google Books/Hardcover yet.
- Jobs run inline on enrich request or `/api/v1/jobs/run`; no daemon/ticker scheduler loop yet.
- No ingest/cover/auto-approve jobs yet; no cases/series/tags metadata; cache sweeper beyond lazy expiry; Jobs UI has no pagination/filter or auto-poll.
