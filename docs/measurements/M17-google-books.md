# M17 — Google Books metadata provider and multi-provider pipeline

**Date:** 2026-12-23  
**Scope:** Google Books provider adapter (search/ISBN paths, JSON parsing, cover URL normalization, optional API key), combined OpenLibrary + Google Books lookup with per-provider fallback, offline Google fixture in the server cache/claims pipeline, and Web metadata evidence.  
**Status:** verified offline: metadata tests **4/4**, server tests **19/19**, Web VM tests **36/36**, live metadata **11/11**, real-browser smoke OK (`provider:googlebooks` claims visible), offline gate **19/19**.

## Commands and results

```sh
cd packages/metadata && BLOOD_NO_VERDICT_CACHE=1 blood test .
# ok listed=0 picked=4 executed=4 passed=4 failed=0 skipped=0 refused=0
BLOOD_NO_VERDICT_CACHE=1 blood test packages/server
# ok listed=0 picked=19 executed=19 passed=19 failed=0 skipped=0 refused=0
cd packages/web && blood test src/model_tests.blood --engine vm
# ok listed=0 picked=36 executed=36 passed=36 failed=0 skipped=0 refused=0
python3 packages/server/live_metadata_test.py --binary <server> --port 18084
# METADATA_LIVE_TESTS passed=11 failed=0
REDSPINE_SERVER_BIN=<server> REDSPINE_SKIP_PUBLIC=1 python3 packages/web/scripts/web_real_smoke.py
# WEB REAL SMOKE OK
REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 REDSPINE_SKIP_ANDROID=1 bash scripts/verify-m2.sh
# M2_CHECKS PASS=19 FAIL=0
```

## Verified behavior

- **Google Books adapter (`packages/metadata/src/lib.blood`):**
  - Deterministic paths: `gb_isbn_path` (`/books/v1/volumes?q=isbn%3A<isbn>&maxResults=5`), `gb_search_path` (`intitle:`/`inauthor:` combinations, limit capped at 20, empty query rejected).
  - `parse_googlebooks` handles `items[].volumeInfo` (`title/subtitle/authors/publisher/publishedDate/industryIdentifiers/imageLinks`), skips blank titles/missing volumeInfo, trims/caps authors (8), normalizes ISBN-10/ISBN-13 via `normalize_isbn` preferring ISBN_13, parses year from `publishedDate`, stamps `source="googlebooks"` and `source_ref="gb:<volumeId>"`.
  - Cover URLs normalized from Google `http://books.google.com/books/content?...` to `https://books.google.com/books/content?...`; non-Google URLs discarded. Server cover allowlist now accepts this exact prefix with strict `id=`/character validation and stores fetched covers with source `googlebooks`.
  - Optional API key from `GOOGLE_BOOKS_API_KEY` (or `REDSPINE_GOOGLEBOOKS_KEY`) appended as `&key=`; without a key quota failures (e.g. HTTP 429) are tolerated.
  - `lookup_isbn_all` / `lookup_search_all` query OpenLibrary and Google Books; if one provider fails the other's candidates are returned, if both fail the primary error is returned; results concatenate OpenLibrary then Google Books.
- **Server cached lookup/claims:** `metadata_lookup_cached` uses `lookup_isbn_all`/`lookup_search_all` in production. Offline fixtures support `REDSPINE_GOOGLEBOOKS_FIXTURE=1` (alone or with `REDSPINE_METADATA_FIXTURE=1`), returning deterministic Google Books candidates. `metadata_enrich_work` records claims across up to 6 candidates so top candidates from both providers get provenance claims; enrichment can auto-fill empty unlocked fields and accept a Google Books claim explicitly.
- **Tests:**
  - Metadata Blood tests **4/4** add path/encoding, year/cover URL normalization, fixture parsing (search Dune + ISBN Left Hand), empty/malformed responses; fixtures saved at `packages/metadata/fixtures/googlebooks_search_dune.json` and `googlebooks_isbn_left_hand.json`.
  - Server new test **19/19**: with both fixture flags, ISBN lookup misses then hits cache with 2 candidates (`fixture` + `googlebooks` `gb:fixture:9780441013593`, Dune / Deluxe Edition / Frank Herbert / Chilton Books / 1965), enrichment reports 2 candidates, cache hit, 7 claims, applies subtitle `Deluxe Edition` and `first_published` 1965, metadata review title/subtitle/authors claims include `provider:googlebooks`, and accepting the Google Books title claim updates the work to `Dune`.
  - Web VM tests **36/36** include parsing Google Books candidates (`source`, `source_ref`, subtitle, publisher, ISBN, cover URL). Real-browser smoke sets `REDSPINE_GOOGLEBOOKS_FIXTURE=1` offline, re-enriches the work, waits for `provider:googlebooks` alongside `provider:fixture`, verifies the `Deluxe Edition` claim and saves `evidence/real-metadata-sources.png`.
  - Live metadata check still **11/11**: combined lookup falls back to OpenLibrary when Google Books returns quota/rate-limit errors, so existing online lookup behavior stays reliable.

## Evidence

- Metadata: `packages/metadata/src/lib.blood`, `src/main.blood` (CLI uses combined lookups), `src/tests.blood`, `fixtures/googlebooks_*.json`, `RESULTS.md`.
- Server: `packages/server/src/metadata_store.blood`, `metadata_api.blood`, `covers.blood`, `api_tests.blood`, `live_metadata_test.py`, `evidence/metadata-live.log`.
- Web: `packages/web/src/model_tests.blood`, `scripts/web_real_smoke.py`, `evidence/real-metadata-sources.png`, `evidence/web-real-smoke.txt`; wasm unchanged **1,463,274 B** SHA-256 `33928ab58e860ebfea6c4f477e53fd2ed0211bbf18c2eb50c66a4061dc7eb999`.
- Config: README table + `.env.example` / Docker Compose pass `GOOGLE_BOOKS_API_KEY`, `REDSPINE_GOOGLEBOOKS_FIXTURE`.

## Limits

- Google Books shares an unauthenticated public quota and returns HTTP 429 on some IPs; set `GOOGLE_BOOKS_API_KEY` for reliable volume. No Hardcover, Internet Archive or ISBNdb adapters yet.
- Enrichment caps at the first 6 combined candidates and claims are not provider-priority weighted beyond existing confidence values (ISBN 0.9 / search 0.7).
- Google Books covers work only for `https://books.google.com/books/content?id=...` URLs; other domains are rejected. No resized cover variants yet.