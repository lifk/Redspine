# M26 — Personal libraries/shelves, automatic classification facets and persisted score filters

**Date:** 2026-12-24  
**Compiler:** Blood v0.0.21  
**Scope:** add personal-only libraries and shelves/collections, automatic author/series/genre classification facets, persisted provider metadata scores and Web/Android catalog filters, without breaking existing sync/metadata/ingest behavior.

## Implemented

- **Migration 15** (`packages/server/src/db.blood`): `personal_collection` (per-user `kind` = `library` or `collection`, soft delete, unique active name per user/kind), `personal_collection_item` (work membership ordered by position/added_at), and `work_metadata_score` (`work_id`, `source`, `source_ref`, `rating`, `rating_count`, `fetched_at`).
- **Default personal library:** setup creates the owner's default library from the setup library name (falling back to `My Library`); listing libraries also ensures one exists for older databases. The last library cannot be deleted; shelves can be deleted freely.
- **Server API** (`packages/server/src/organize.blood` and `api.blood`): personal CRUD for `/api/v1/libraries` and `/api/v1/collections` (create/patch/soft-delete, `POST /items` with `{work_id, present}`), plus `GET /api/v1/catalog/facets`. All are scoped to the authenticated user (Web session or paired device); writes require CSRF for Web sessions. Collection names are case-insensitively unique per kind.
- **Catalog filters:** `GET /api/v1/works` accepts `library`/`library_id`, `collection`/`collection_id`, `author`, `series`, `genre` (matches direct or one-level parent), `min_rating` (0–5) and `sort` (`recent|title|author|rating`), and returns `facets` (authors/series/genres plus the caller's libraries/shelves) on every catalog page. `WorkView`/`WorkDetail` now expose `series_name`, `genres`, persisted best-provider `rating` and `rating_count` (provider with the highest rating count wins).
- **Persisted scores:** metadata enrichment persists each provider candidate's rating/count (`metadata_score_upsert`); fixture providers now emit scores for tests. Ratings are evidence for sorting/filtering, not reading-state truth.
- **Web UI** (`packages/web/src/{model,web}.blood`): catalog `Filters & shelves` panel with library/shelf creation and deletion, library/shelf filters, clickable genre/author/series facets, 4.0+/4.5+ rating filters and recent/title/author/rating sorts, active-filter summary and clear-all; work detail shows toggle membership buttons for each library/shelf; cards/list show persisted ratings. Catalog page parsing reads embedded facets without extra requests.
- **Android UI** (`packages/android/core/app.blood`): parses enriched book fields and facets; catalog `Filters & shelves` panel filters loaded books by library, shelf, genre, series, author and minimum rating (4.0+/4.5+), with active-filter count/clear and rating on cards.
- **Docs:** README/DEVELOPMENT and design docs (02/06/07) updated to reflect personal libraries/shelves, facets and persisted scores.

## Verification

- `blood test packages/server`: **22/22** (new end-to-end test covers default library, library/shelf CRUD/conflicts, work membership, combined filters, score persistence selection, facets, deletes, CSRF/401 and validation; existing metadata fixture test asserts persisted rating).
- `blood test packages/web/src/model_tests.blood --engine vm`: **44/44** (new test covers filtered request paths, facet/work parsing, filter toggles, collection create/delete/item actions and error handling).
- Android `run-tests.sh`: **34/34** core tests (new test covers enriched book/facet parsing, library/shelf membership and rating/classification filters); signed debug APK rebuilt at **6,013,428 B**.
- `REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 bash scripts/verify-m2.sh`: **PASS=22 FAIL=0** (offline gate, Android core + APK build included; live contract **78/78**, live sync **84/84**, ingest **90/90**, acquire **31/31**, real-browser smoke OK).
- Emulator runtime suites (base/EPUB/PDF) were not rerun for this UI/model change; previous M25 PDF runtime remains **47/47**.
