# M3 — Upload and ingest-to-asset pipeline (Blood v0.0.19)

**Date:** 2026-12-23 · **Compiler:** Blood v0.0.19 (`#5e13f0cd`) · **Verification:** `bash scripts/verify-m2.sh` → **M2_CHECKS PASS=20 FAIL=0**; ingest suite **47/47**; sync suite now uses a real uploaded EPUB (**59/59**).

## What was added

Server migration 8 (`upload_session`, `staged_import`) and `packages/server/src/uploads.blood` implement the upload → analysis → review → approval → asset flow with content-addressed blobs under `<SANGUINE_BLOB_DIR or db-dir>/blobs/sha256/<ab>/<cd>/<sha256>`.

| Endpoint | Auth | Behavior |
|---|---|---|
| `POST /api/v1/uploads` | cookie+CSRF or device Bearer | Body `{filename, byte_size?, sha256?}` (strict JSON, 8 KiB cap); sanitizes filename; size 1 B..32 MiB; optional expected SHA-256; returns `201 {upload_id, chunk_size: 524288, expires_at, existing_asset}` (existing ready asset when sha matches). |
| `PUT /api/v1/uploads/{id}` | cookie+CSRF or Bearer | Raw bytes with `Content-Range: bytes start-end/total`; contiguous offsets enforced; wrong offset → `409 upload_offset_mismatch` with `next_offset`; returns `{received_bytes, next_offset}`; 512 KiB chunks fit under pkg/http's 1 MiB body cap. |
| `DELETE /api/v1/uploads/{id}` | cookie+CSRF or Bearer | Cancels session, removes partial temp file, `204`; later PUT/complete → `409 upload_closed`. |
| `POST /api/v1/uploads/{id}/complete` | cookie+CSRF or Bearer | Verifies received size and optional expected SHA-256 (`422 checksum_mismatch`), sniffs format, analyzes synchronously, writes blob + staged import, removes temp, closes session. Returns `201 {staged_import_id, state: "needs_review"|"duplicate"|"failed", duplicate_asset, error_code}` (truthful state; the design's async `awaiting_analysis` job stage is not built yet). |
| `GET /api/v1/imports?state=&limit=` | cookie or Bearer | Lists the caller's staged imports with proposed metadata/analysis fields. |
| `GET /api/v1/imports/{id}` | cookie or Bearer | Flat detail: state/error, filename, media type/format, size, sha256, proposed title/authors/language/publisher/identifiers, coord space/total/version, spine/page counts, text model hash, ids (work/edition/copy/asset/duplicate). |
| `PATCH /api/v1/imports/{id}` | cookie+CSRF or Bearer | Correct `title`/`authors`/`language`/`publisher` while `needs_review`; validates 1..200 title, 1..50 authors (1..100 chars); after approval → `409 import_not_editable`. |
| `POST /api/v1/imports/{id}/approve` | cookie+CSRF or Bearer | Body `{mode: "new"|"existing", work_id?, lock_fields?}`; atomically inserts work (new) or bumps revision+/catalog_log (existing), edition (`binding='ebook'`), digital copy (`acquisition_source='upload'`), ready asset row, and marks the import approved; returns `{work_id, edition_id, copy_id, asset_id}`. |
| `POST /api/v1/imports/{id}/reject` | cookie+CSRF or Bearer | Marks rejected (`204`) and deletes the blob if unreferenced. |
| `GET /api/v1/assets/{id}/file` | cookie or Bearer | Returns original bytes with content type, `ETag: "<sha256>"`, inline filename; `404` if not ready/deleted. No Range/HEAD handling yet. |

### Analysis

- **EPUB** (`spike_reader.epub.open_epub` on `pkg/zip` + `pkg/xml`): validates container/OPF/spine/XHTML, rejects fixed-layout (`unsupported_fixed_layout`), extracts OPF `dc:title`, `dc:creator`, `dc:language`, `dc:publisher`, `dc:identifier`; proposal carries `coord_space=epub_text`, `coord_total=model.total` (mini.epub: **704**), `coord_version=epub_text_v1`, `spine_count=4`, `text_model_hash=sha256:3fc23…b859`; Adobe/rights/encryption markers rejected `drm_protected` (font obfuscation allowed).
- **PDF** (`pkg/pdf` parse/check/collect_pages): `coord_space=fixed_pages`, `coord_total=page_count`, `coord_version=fixed_pages`, title from filename stem; encrypted/unsupported → `drm_protected`, corrupt/truncated → `pdf_unreadable`, limits → `too_large`.
- Other bytes → `unsupported_format`; failed analysis creates a `failed` staged import with `error_code` and no blob/asset.

## Verification

`python3 packages/server/live_ingest_test.py --binary /tmp/opencode/sanguine-server --port 18089` → **INGEST_LIVE_TESTS passed=47 failed=0** (transcript `packages/server/evidence/ingest-live.log`).

Covered: unauthenticated 401 / missing CSRF 403; Bearer-authorized upload creation; 3-chunk EPUB upload with wrong-offset 409 (`next_offset`); complete → `needs_review`; analysis detail (mini.epub title "The Quiet River", 704 code points, 4 spine, `epub_text_v1`, text-model hash, language `en`, identifier); import list; PATCH authors (+ empty-author 422, after-approval 409); approve new → work/edition/copy/asset; catalog work visible; asset file download matches bytes via cookie and Bearer with ETag; catalog sync includes the work; duplicate upload (existing_asset + duplicate state); second generated EPUB approved into an existing work (revision bumped to 2); PDF 1-page analysis + reject + reject-again-409; cancel upload + closed PUT; PDF 2-page analysis + PATCH title/author + approve new + PDF asset download; encrypted/corrupt/unsupported failure states; checksum mismatch 422 + cancel cleanup; full server restart preserving asset bytes and approved staged import; disk checks (content-addressed blob present, upload temp files cleaned); server log secret scan.

Sync test `packages/server/live_sync_test.py` now uploads `mini.epub`, patches the author, approves a new work+asset and runs all sync checks against that real asset (59/59, including snapshot asset `coord_total=704`), removing the former direct-SQLite asset fixture.

## Limits / next

- Analysis runs synchronously inside `complete` (blocks the connection worker for large files); no durable job queue/worker state `awaiting_analysis`, no auto-approve rules or provider metadata enrichment in staging.
- Upload max 32 MiB, chunk size 512 KiB due to pkg/http's 1 MiB global parser body limit; no 8 MiB chunks/spooling yet; no expiry sweeper for stale sessions/temp files; no parallel chunks.
- Approval creates only work/edition(`ebook`)/digital copy/asset; no physical copy fields, cover extraction, identifiers/genres/claims rows, edition overrides, or merge handling; `lock_fields` accepted but ignored.
- EPUB metadata is limited to basic OPF fields (no series/Calibre meta/subtitle/description/date); PDF title is the filename stem (no XMP/DocInfo extraction); archive hardening relies on spike_reader/zip defaults (no configurable caps yet).
- Asset download is full-body only (no Range/HEAD/If-Range yet); Android reader/app does not yet consume asset files or upload.