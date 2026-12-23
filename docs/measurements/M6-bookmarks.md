# M6 — Android EPUB/PDF page bookmarks

**Date:** 2026-12-23  
**Scope:** Reader bookmarks for EPUB and PDF (page-anchored synced annotations: add, list, jump, delete).  
**Status:** verified on the Android 15 (API 35) emulator against the real Blood server.

## Commands and results

```sh
cd packages/android
./run-tests.sh
# ok listed=0 picked=29 executed=13 passed=29 failed=0 skipped=0 refused=0 cached=16
python3 scripts/reader_runtime_test.py
# SUMMARY: 82/82 checks passed, 0 failed
python3 scripts/pdf_runtime_test.py
# SUMMARY: 37/37 checks passed, 0 failed
```

## Verified behavior

- Header **Bookmark** adds one `kind=bookmark` annotation at the current page
  (anchor `page:2`, range 302-303, quote label, chapter `ch2.xhtml`) and syncs via
  the outbox; duplicate page bookmarks are refused with an error.
- Marks panel lists bookmarks with page/label/anchor; **Jump** navigates (`position.update
  reason=jump` page 2 offset 302) and closes the panel; **Delete bookmark** removes locally,
  emits `annotation.delete` and leaves a server tombstone.
- Reloading from `GET /api/v1/works/{id}/reading` separates bookmarks from highlights
  (bookmarks=1, highlights=0).
- PDF reader still passes all 37 fixed-pages checks with the shared bookmark header UI.

## Evidence

- `packages/android/evidence/reader/reader-runtime-test.txt`, `reading-after-bookmark*.json`,
  `status-bookmark-*.txt`, screenshots 20–22 in `evidence/reader/shots/`.
- APK 5,595,636 bytes SHA-256 `161e39a92c7bccefceefc3b0e68e6b1c957002ba4a4fc005af5774a0e512bf2d`.

## Limits

- Page-level bookmark only (no custom bookmark label editing yet).
- Cross-page selection and annotation note editing remain open; PDF TOC/zoom/text search remain
  deferred for the PDF MVP.
