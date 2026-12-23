# M20 — PDF outline/TOC, text search, zoom and pan on Android

**Date:** 2026-12-23  
**Scope:** PDFium shim outline/text/zoom-pan view rendering, Blood PDF reader TOC/search/zoom/pan state, Android PDF reader controls and runtime coverage with an outline fixture.  
**Status:** verified: Android core **32/32**, Android PDF emulator suite **47/47** (was 37/37; new outline fixture + TOC/search/zoom/pan checks), screenshot orientation checked visually.

## Commands and results

```sh
cd packages/android && BLOOD_NO_VERDICT_CACHE=1 ./run-tests.sh
# ok listed=0 picked=32 executed=32 passed=32 failed=0 skipped=0 refused=0
cc -fsyntax-only -Wall -Wextra packages/android/pdfium_shim.c
# (clean)
python3 packages/android/scripts/pdf_runtime_test.py
# SUMMARY: 47/47 checks passed, 0 failed
```

## Verified behavior

- **PDFium shim (`packages/android/pdfium_shim.c`):** dynamically resolves bookmark/text/render-matrix symbols from `libpdfium.so`.
  - `redspine_pdfium_toc(handle, out, out_len)` walks bookmark siblings/children (depth ≤ 8, ≤ 500 entries), resolves direct destinations and GoTo actions, and emits binary `RTOC` v1 bytes: `{page u32, depth u32, title_len u32, title UTF-8}` entries (two-call size/fill; 1 MiB cap). Titles are decoded from UTF-16LE with surrogate-pair handling.
  - `redspine_pdfium_page_text(handle, page, out, out_len)` extracts page Unicode text (≤ 400k chars/page), normalizes CR/LF/tabs, encodes UTF-8 and returns bytes (two-call size/fill).
  - `redspine_pdfium_render_view(handle, page, zoom_permille, pan_x, pan_y, width, height, out, out_len)` renders a cropped page window using `FPDF_RenderPageBitmapWithMatrix` with top-left page-space mapping (upright orientation verified from screenshots), zoom 100–400%, pan 0–1000 permille, and the same 8M-pixel RGBA limit/BGRA→RGBA conversion.
- **Blood core (`core/reader.blood`):**
  - `decode_pdf_toc(bytes, page_count)` validates magic/version/count/bounds, skips out-of-range/empty entries, and returns `ReaderTocEntry`.
  - `pdf_page_lines(text)` splits/trims PDF text into searchable lines (≤ 400 caps safety); `apply_pdf_content(pages, toc, page_lines)` attaches lines to fixed pages without changing canonical ranges.
  - Existing `search_pages` now searches PDF page text as well as EPUB (reusing results/hit navigation).
- **Android state/UI (`core/app.blood`):**
  - New messages `PdfContentLoaded(toc, page_lines)`, `PdfZoomIn`, `PdfZoomOut`, `PdfZoomReset`, `PdfPanLeft`, `PdfPanRight`, `PdfPanUp`, `PdfPanDown`.
  - State adds `pdf_zoom_percent` (100–400, 25% steps), `pdf_pan_x`/`pdf_pan_y` (0–1000, center 500, 100 step), `pdf_has_text`, `pdf_content_loaded`; reset on PDF open/back/reader failure; zoom 100 recenters pan.
  - PDF branch adds a **Contents (N)** / **Search** row, **Zoom - / Zoom + / percent** row, and **Left / Right / Up / Down** pan row shown when zoomed. Reuses the TOC and search panels (including hit buttons, no-text-layer message, and jump-to-page with `reason: jump`). Page excerpt keeps `PDF page N` for compatibility.
  - Status adds `pdf_zoom_percent`, `pdf_pan_x`, `pdf_pan_y`, `pdf_has_text`, `pdf_content_loaded` while retaining `epub_toc_*` / `epub_search_*` fields used by both readers.
- **Host (`abi.blood`):** extends the FFI with `render_view`, `toc`, `page_text`; extracts outline and per-page text once when a PDF opens (`PdfContentLoaded`), including after page-count mismatch recovery; renders via `render_view` (max dim 1024 at 100%, 2048 above 100%; passes zoom percent × 10 as permille).
- **Tests/fixtures:**
  - New fixture `packages/android/core/fixtures/pdf_outline_2page.pdf` (1,700 bytes) mirrors the two-page text fixture and adds `/Outlines` with `Introduction` (page 1), `Chapter Two` (page 2), nested `Details` (page 2).
  - Core **32/32** adds reader test for binary outline decode/validation/line attachment/search and app test for PDF content loaded, search hit/jump, zoom/pan/reset and status summary.
  - PDF emulator runtime **47/47**: existing open/raster/page-turn/evidence/resume flow now also verifies text/outline extraction, Contents panel entries and jump to page 1, Search `second page` finds and jumps to page 2, 125%/150% re-renders (2048×1536), pan state and raster change, Zoom - returns to centered 1024×768, and 100% reset; upload polling fixed for async ingest. Screenshots saved under `evidence/pdf/shots/07-pdf-toc-open.png` … `12-pdf-panned.png`.

## Evidence

- Code: `packages/android/pdfium_shim.c`, `packages/android/abi.blood`, `packages/android/core/reader.blood`, `core/app.blood`, `core/reader_tests.blood`, `core/app_tests.blood`, `core/fixtures/pdf_outline_2page.pdf`.
- Tests/evidence: `packages/android/scripts/pdf_runtime_test.py`, `packages/android/evidence/pdf/pdf-runtime-test.txt`, `evidence/pdf/shots/01-catalog.png` … `12-pdf-panned.png`, `evidence/pdf/status-*.txt`.
- Artifacts: APK **5,620,212 bytes**, SHA-256 `4850a7247688727b4950749476a08fb5feb34a0f78969f12803d2b9b167a4483` (updated after final build).

## Limits

- Zoom uses presets (100–400% in 25% steps) and pan uses discrete directional controls; no pinch-to-zoom, drag pan, or animated zoom.
- Above 100% the whole visible window renders at max 1024/2048 pixels; no tiled/4K rendering for very large screens or extreme zoom.
- Text search is ASCII case-insensitive (inherited `search_pages`), page-level first match per page, one hit per page; PDF text layers only (scanned PDFs without OCR show the no-text-layer message).
- PDF rotation, PDF highlight/note selection, and thumbnail navigation are not implemented; TOC is flat depth-indented, no collapsible tree.
- Bookmark/annotation creation remains page-mark only for PDFs (kind=bookmark); existing PDF evidence remains page-level `fixed_pages`.