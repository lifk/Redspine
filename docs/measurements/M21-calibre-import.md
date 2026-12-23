# M21 — Read-only Calibre library migration importer

**Date:** 2026-12-23  
**Scope:** `scripts/calibre_import.py` migrates a Calibre library through the public Redspine HTTP API without writing to the Calibre directory; integration test `scripts/calibre_test.py` wired into the offline/full verification gate.  
**Status:** verified: Calibre integration test **18/18 checks**, offline gate **20/20**, full gate **23/23**.

## Commands and results

```sh
python3 scripts/calibre_test.py --binary <server> --port 18096
# CALIBRE_TEST_OK works=3 assets=3 covers=2 catalog_only=1
REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 REDSPINE_SKIP_ANDROID=1 bash scripts/verify-m2.sh
# M2_CHECKS PASS=20 FAIL=0
bash scripts/verify-m2.sh
# M2_CHECKS PASS=23 FAIL=0
```

## Verified behavior

- **Read-only source:** opens `<library>/metadata.db` with SQLite URI `mode=ro` + `PRAGMA query_only=ON`; never writes files in the Calibre folder and refuses a journal path inside the library. Test snapshots the full library tree digest before/after import and rerun (unchanged).
- **Metadata:** reads Calibre `books`, ordered authors via `books_authors_link`, first publisher, first language (ISO-639-2→common 2-letter mapping when known), comments (HTML converted to safe plain text, NBSP normalized, capped 10,000 chars), identifiers (read for future use), and format rows (`data`) with path fallback resolution.
- **Ebook import:** for each Calibre book finds supported `EPUB`/`PDF` files (EPUB first, then PDF) and runs the normal Redspine pipeline through the API: create upload with SHA-256 → chunked PUT with `Content-Range` → complete with `auto_approve: false` → poll import until analysis leaves `awaiting_analysis` → PATCH title/authors/language/publisher → approve `mode:new` for the first format or `mode:existing` with the work id for additional formats. Works with multiple supported formats get multiple digital assets under one work.
- **Catalog-only fallback:** books with only unsupported formats (e.g. MOBI/AZW3) or no readable file become catalog-only works (`POST /api/v1/works`) with title/authors/description so the migration preserves the catalogue; unsupported/skipped formats are listed in the JSON summary (`skipped`).
- **Covers and descriptions:** uploads `<book.path>/cover.jpg` via `POST /works/{id}/cover/upload` (magic-sniffed PNG/JPEG/WebP, ≤2 MB) after approval/creation; patches Calibre description onto the work only when empty so later reruns do not overwrite edits. `--skip-covers`, `--no-description`, `--no-catalog-only` tune behavior.
- **Idempotency and CLI:** journal JSON (default `~/.local/state/redspine/calibre-import.json`, overridable) stores per-Calibre-book `work_id` and imported format SHA-256s; rerun with the same journal imports nothing new (tested: works stay 3, assets stay 3, covers stay 2). Supports `--dry-run` (reads library, prints plan, performs no network/JOURNAL writes), `--book-id`, `--limit`, `--force`, `--timeout`; JSON summary on stdout, progress/errors on stderr; per-book errors are collected and cause exit 1 after processing remaining books.
- **HTTP/auth:** standard library only; logs in through `/api/v1/auth/web-login` (cookie + CSRF) so all operations use the same owner session and CSRF header; no external dependencies.

## Tests

`scripts/calibre_test.py` starts a real server and builds a three-book Calibre fixture (multi-format EPUB+PDF with cover/metadata/comments, PDF-only, MOBI-only catalog record with cover), then checks:

1. server setup for import
2. dry run needs no network and writes no journal
3. journal path inside the Calibre library is rejected
4. first import succeeds with no errors
5. summary counts (`books_seen=3`, `works_created=3`, `assets_imported=3`, `covers_uploaded=2`, `catalog_only_created=1`)
6. unsupported MOBI reported in `skipped`
7. Calibre tree digest unchanged
8. all three works searchable in Redspine
9. multi-format book has EPUB(704)+PDF(2) assets
10. title/authors/sanitized description imported from Calibre
11. cover URL present
12. uploaded cover bytes match `cover.jpg` byte-for-byte (886 B)
13. PDF-only book has its 2-page asset
14. catalog-only book has description + cover and no assets
15. second import with same journal is a no-op
16. journal records all Calibre ids and format hashes
17. tree digest still unchanged after rerun
18. server log contains no password/token

## Evidence

- Implementation: `scripts/calibre_import.py`.
- Test: `scripts/calibre_test.py`, wired into `scripts/verify-m2.sh` as `calibre_import`.
- Docs: `README.md` (Calibre import section + limits), `docs/DEVELOPMENT.md` (open question 8 marked implemented; scripts summary; gate counts), `docs/gap-register.md` (SVR-15 progress), `docs/measurements/README.md`.

## Limits

- No Calibre custom columns, tags/series assignment, ratings, read state, or identifier mapping to editions (only title/authors/description/cover/publisher/language hints and files); comments import is plain text.
- Only `cover.jpg`; formats other than EPUB/PDF become catalog-only records (no conversion, no MOBI/AZW3/CBZ reading).
- Journal is required for guaranteed idempotency across separate runs; a lost journal can create duplicate catalog-only works (identical ebook bytes are still caught as duplicate assets).
- Sequential per-book HTTP migration (no parallel uploads/resume/retry UI); no server-side filesystem scan endpoint — requires a running Redspine server and network reachability.
- The Calibre database is read with `mode=ro`; close Calibre while importing for consistent reads (WAL/shared-memory considerations).