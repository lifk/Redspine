# S3 — PDF rasterization bake-off (Blood v0.0.19)

**Date:** 2026-12-22 · **Spike:** S3 (M1) · **Package:** `spike_pdf`  
**Verdict:** **go for PDFium via Blood FFI** (isolated behind the `PageRasterizer` seam). FFI was verified end-to-end on Linux x86-64; it rendered a real PDF and a generated 2-page PDF to RGBA with deterministic hashes, handled encrypted/corrupt PDFs, and measured latency and library sizes. Android ABIs were sized from the same release but **were not built or run on Android** (no NDK/device work in this spike).

---

## 1. Environment and versions

- Compiler: `/tmp/opencode/blood-bin/v0.0.19/blood` — `blood 0.0.19 (#5e13f0cd, store vintage #c0ae8ad1)`
- Host: Linux x86-64, Clang 23.1.5, glibc 2.44
- `pkg/pdf` dependency: locked from `https://github.com/anomalyco/blood.git` tag `v0.0.19`, commit `2d107f137191b2c89b36998034017627a48fbf34`, path `pkg/pdf`, hash `blake3:ed32babf7bb72b1c714c8b66d61e59a2675117ad2ae3aa9251f5fce1826861ee` (see `package.lock`)
- PDFium prebuilt: `bblanchon/pdfium-binaries` release **chromium/8218** (published 2026-12-20T16:00:46Z), PDFium **161.0.8218.0**
- Direct-link path was also exercised before switching to runtime loading; the shipped package loads `libpdfium.so` with `dlopen` from the C shim (see §4.2).

---

## 2. Deliverables

```
s3-pdf/
  package.blood          package spike_pdf, entry spike_pdf.main, pdf .Blood dep, Ffi manifest
  package.lock           pinned pdf dep (v0.0.19)
  rasterizer.blood       RasterError, Rotation, RgbaBitmap, PageRasterizer service, FakeRasterizer layer
  pdf_probe.blood        pkg/pdf probe + error classification
  pdfium_ffi.blood       extern service PdfiumLib (C shim symbols) + build-info helper
  pdfium_backend.blood   PdfiumRasterizer layer implementing PageRasterizer
  pdfium_shim.c          C ABI shim: open/close/page_count/page_size/render_page/build_info
  include/fpdfview.h     vendored PDFium public header (65,785 B) + PDFIUM_LICENSE.txt
  main.blood             benchmark/probe binary (spike_pdf.main)
  rasterizer_tests.blood 3 tests (fake backend, errors, determinism)
  pdf_probe_tests.blood  3 tests (simple, real, encrypted/corrupt handling)
  pdfium_tests.blood     3 tests (real render, 2-page/rotation/scale, error handling)
  fixtures/              six PDFs + fixtures/README.md (origin + SHA-256)
  RESULTS.md             this file
```

Only regular files inside this directory are used by the package. `libpdfium.so` stays under `/tmp/opencode/pdfium-test/` as instructed (not shipped in the spike tree).

---

## 3. Task 1 — what Blood `pkg/pdf` gives us

### What it does (verified)

- Parses PDF 1.4–1.7 headers/objects, classic xref tables and xref streams, `/Prev` chains, object streams.
- `pdf.quick_page_count`, `pdf.collect_pages` (with inherited MediaBox/CropBox/Resources/Rotate and cycle guard), `pdf.check_doc` (version, pages, in-use objects, streams, compressed objects; strict `/Count` and `/Contents` checks), `pdf.extract_all_text` (BT/ET, Tj/TJ/'" with ASCII single-byte text; `\n` line breaks and `\x0c` page terminators), `pdf.parse_page_spec`, page split/merge writer.
- Stream filters: `FlateDecode` (+ PNG/TIFF predictors), `ASCIIHexDecode`; up to 8 filter chain steps. The real W3C fixture (FlateDecode) parses and checks correctly.

### Probe results (`blood build spike_pdf.main` + run; see §7 raw output)

| Fixture | Parse/check | Pages (quick / collected) | Structure | Text |
|---|---|---|---|---|
| `real_dummy.pdf` (13,264 B) | ok, v1.4, ~117 µs | 1 / 1 | 15 objects, 3 streams, 0 compressed | `text_len=21`, 1 form-feed; **not readable** — raw control/single-byte codes, `"Dummy PDF file"` is NOT recovered |
| `simple_1page.pdf` (1,412 B) | ok, v1.4, ~7.7 µs | 1 / 1 | 20 objects, 1 stream | 53 bytes, readable, text "Sanguine S3 - page one" + "Blood pkg/pdf + PDFium spike", 1 form-feed |
| `simple_2page.pdf` (1,771 B) | ok, v1.4, ~6.1 µs | 2 / 2 | 20 objects, 2 streams | 94 bytes, both pages readable, 2 form-feeds |
| `encrypted_rc4.pdf` (1,725 B) | `Error.Unsupported { what: "encrypted PDF" }` | — | — | — |
| `corrupt.pdf` (39 B) | `Error.MissingStartXref` (classified `MissingXrefOrTrailer`) | — | — | — |
| `truncated.pdf` (47 B) | `Error.MissingStartXref` | — | — | — |
| junk bytes / empty | `Error.InvalidHeader` | — | — | — |

Tests assert page count agreement (`quick_page_count == collect_pages.len`), structure counts, simple text extraction, encrypted rejection (`Error.Unsupported`), corrupt/truncated failure kinds, and non-PDF rejection.

### What `pkg/pdf` does NOT provide

- **No rasterization/rendering** (no graphics-state interpreter, vector rasterizer, image output). This is the gap S3 fills.
- **No encryption/password support:** any `/Encrypt` fails `Unsupported`; no owner/user password or permissions handling. (Fails gracefully at parse, so the app can reject DRM cleanly.)
- **No full text encoding:** no `ToUnicode`, CMap, CIDFont, custom glyph encoding or subset-font translation. The real W3C PDF demonstrates this: structure and page count are right, but its text is 21 undecoded bytes rather than "Dummy PDF file". README also notes bytes `>= 0x80` pass through untranslated and Form XObject (`Do`) text is not extracted.
- **No DCT/JPEG, LZW, ASCII85, RunLength, CCITT, JBIG2, JPX, Crypt filters.**
- **No forms/annotations editing, signatures, incremental update writing, streaming I/O (whole buffer in memory, up to 512 MiB default cap), PDF/A validation.**
- **No TOC/outline extraction API** in the published surface inspected (reader PDF TOC is not covered by `pkg/pdf`).
- Built-in safety limits are generous: 512 MiB file, 128 MiB stream decode, 256 MiB cumulative text decode/output, 1,000,000 pages, depth 64, xref chain 128.

So for Sanguine: `pkg/pdf` is sufficient for fast page count / structural validation / simple ASCII raw text (and future split/merge), but the reader needs a native rasterizer, and server text extraction of arbitrary PDFs must not rely on its text output.

---

## 4. Task 2 — `PageRasterizer` abstraction and fake backend

### Design (Blood idiom)

Blood **traits are strictly pure** and an `impl` cannot add `needs` (the compiler rejects `impl method ... cannot declare needs; traits are strictly pure`). Since PDFium/FFI is a capability, the backend seam is a Blood **service with swappable layers** (matching Blood's `provide { FakeRasterizer(...) }` test-double model):

```blood
pub service PageRasterizer {
    fn open(data: [u8]) -> RasterDocument fails { RasterError };
    fn page_count(doc: RasterDocument) -> u32 fails { RasterError };
    fn render_page(doc: RasterDocument, page: u32, scale: f64, rotation: Rotation) -> RgbaBitmap fails { RasterError };
    fn close(doc: RasterDocument);
}
```

- `Rotation`: `None | Cw90 | Cw180 | Cw270` with `degrees()`, `from_degrees()` (invalid degrees → `InvalidRotation`), `swaps_axes()`.
- `RgbaBitmap`: `pixels: Vec<u8>` (RGBA8, row-major, `width*height*4`), `width: u32`, `height: u32`; helpers `is_well_formed`, `pixel`, `distinct_from_first` (non-blank evidence), `fnv1a64`, `sha256_hex`.
- `RasterError`: `InvalidPage { page }`, `InvalidScale`, `InvalidRotation`, `BitmapTooLarge { width, height }`, `DocumentEncrypted`, `CorruptDocument`, `DocumentOpenFailed { code }`, `RenderFailed { code }`, `InvalidRequest`, `BackendUnavailable`.
- `page` is 0-based; `scale` is pixels per PDF point (valid: `0 < scale <= 64`, finite); output limited to 16,384 px per side and 64,000,000 pixels (256 MiB RGBA).
- `FakeRasterizer(pages, width_pt, height_pt)` is a deterministic synthetic layer: full RGBA gradient with a 4×4 yellow corner marker, rotation swaps axes, all alpha 255. It does not inspect input bytes, so UI/tests can call it with `[]`.
- Production wiring: `provide { PdfiumLib, PdfiumRasterizer }`; tests: `provide { FakeRasterizer(3u32, 40u32, 20u32) }`.

### Fake verification

Test `fake rasterizer is deterministic, RGBA, non-blank and readable through the seam` asserts (and passes):
- page 1 at 40×20, scale 1.0 → 3,200 bytes, well-formed, non-blank, all alpha 255, pixel (0,1) = (255,255,0,255);
- two renders identical, SHA-256 = `381fdd53c5670eef25287eabca53ea1edef504bd5ad28dcd61d70e361635e3de`, FNV-1a = `6366795888279157153`;
- scale 2.0 → 80×40; rotation 90/270 → 40×80 (different hashes from each other and from unrotated); 180 → 80×40;
- invalid page 3 → `InvalidPage`; scales 0.0, NaN, -1.0 → `InvalidScale`; 20,000 px wide page → `BitmapTooLarge`; 45° → `InvalidRotation`; zero-page config fails `open`.

---

## 5. Task 3 — PDFium FFI bake-off (Linux x86-64)

### 5.1 Obtaining prebuilt PDFium

```sh
curl -fsSL -o pdfium-linux-x64.tgz \
  https://github.com/bblanchon/pdfium-binaries/releases/download/chromium/8218/pdfium-linux-x64.tgz
# tar xzf into /tmp/opencode/pdfium-test/linux-x64
```

| Artifact | Size | SHA-256 |
|---|---:|---|
| `pdfium-linux-x64.tgz` | 4,086,832 B (3.90 MiB) | `56a043d7a70a28d990a6dad6a72c84f7587d41c5ed763c830da58e06e3fcbc3b` |
| `linux-x64/lib/libpdfium.so` | **8,365,128 B (7.98 MiB)** | `b65f72ac27330bd778f737aa7f2db92d1749c67cda8e19a179d1328464e98aaa` |

`libpdfium.so` needs only libc/libm/libpthread/libgcc_s (no libstdc++). Its VERSION file is `MAJOR=161 MINOR=0 BUILD=8218 PATCH=0`; the shim reports `chromium/8218 (PDFium 161.0.8218.0)`.

### 5.2 C shim and Blood binding

`pdfium_shim.c` (10,192 B) exposes:

```c
void *s3_pdfium_open(const uint8_t *data, size_t len, int32_t *out_err);
void  s3_pdfium_close(void *doc);
int32_t s3_pdfium_page_count(void *doc, int32_t *out_pages, int32_t *out_err);
int32_t s3_pdfium_page_size(void *doc, int32_t page_index, double scale,
                            int32_t rotation_deg, int32_t *out_w, int32_t *out_h, int32_t *out_err);
int32_t s3_pdfium_render_page(void *doc, int32_t page_index, double scale, int32_t rotation_deg,
                              uint8_t *out_rgba, size_t out_cap,
                              int32_t *out_w, int32_t *out_h, int32_t *out_err);
const char *s3_pdfium_build_info(void);
```

- Blood binding: `pub shareable extern service PdfiumLib { ... } = "s3_pdfium_..."` in `pdfium_ffi.blood`. `package.blood` declares `ffi: Ffi { symbols: [...], linux: Link { c_sources: ["pdfium_shim.c"], include_dirs: ["include"], c_flags: ["-std=c11", "-Wall", "-Wextra", "-O2", ...] } }`. Blood compiles the shim with Clang. (A downstream Sanguine package consuming `spike_pdf` would add `Dep { name: "spike_pdf", allow_ffi: true }`; this root package declares the `Ffi` block directly.)
- Rendering details: `FPDFBitmap_CreateEx(w, h, FPDFBitmap_BGRA, out_rgba, w*4)` uses the caller's RGBA buffer as an external BGRA scan buffer, fills white `0xFFFFFFFF`, calls `FPDF_RenderPageBitmap(bitmap, page, 0, 0, w, h, rotate_steps, 0)`, then swaps B↔R in place and forces A=255. Output is opaque RGBA, row-major, top-left origin.
- Rotation uses the `rotate` argument of `FPDF_RenderPageBitmap` (0–3), **not** `FPDFPage_SetRotation`; the latter mutates the loaded page and leaked rotation into later renders during development.
- The shim **copies the input PDF bytes** into its handle: `FPDF_LoadMemDocument64` requires the buffer to remain valid for the document's lifetime, while a Blood slice passed to `open` cannot be retained across calls. Without the copy, lazy parsing at render time read freed/reused memory and produced an all-white page (observed and fixed).
- The shim loads `libpdfium.so` via `dlopen` at runtime (path order: `$SPIKE_PDFIUM_LIB`, `/tmp/opencode/pdfium-test/linux-x64/lib/libpdfium.so`, `lib/libpdfium.so`, `libpdfium.so`). Reasons:
  1. Blood v0.0.19 rejects `include_dirs`/`lib_dirs` outside the package, rejects `-L`/`-Wl,-rpath` path flags, and rejects symbolic links inside the package (`lib/libpdfium.so: is a symbolic link`). Vendoring `fpdfview.h` in `include/` and loading the .so at runtime keeps the package self-contained without copying an 8 MiB binary into the spike tree.
  2. A direct-link build with a copied `lib/libpdfium.so` and `ld_flags: ["-Wl,-rpath,lib"]` did run the benchmark from the package directory, but Blood's test runner clears `LD_LIBRARY_PATH` for pure tests (they got `error while loading shared libraries: libpdfium.so`). `dlopen` removes the load-time dependency, so fake tests stay pure and `blood test` needs no environment variables.
- `s3_ensure_lib` uses an atomic flag + one-time `FPDF_InitLibrary()`; each document handle is an allocated wrapper { doc, copied bytes }. Maximum render target is 16,384 px per side / 64M pixels; scale allowed 0 < s <= 64.

### 5.3 Render verification (Linux x86-64)

Command: `blood build spike_pdf.main -o /tmp/opencode/pdfium-test/spike_bench && /tmp/opencode/pdfium-test/spike_bench`

| Fixture / request | Result | RGBA bytes | Non-blank pixels | SHA-256 of RGBA |
|---|---|---:|---:|---|
| `real_dummy.pdf` page 0, scale 1.0, rot 0 | **595×842**, well-formed, alpha 255, top-left white | 2,003,960 | 1,055 | `ea27272796d13a02896b3a9470d61eb24ef40462d8cff471c7c7a94ce154005f` |
| `simple_2page.pdf` page 0, scale 1.0, rot 0 | 400×300 | 480,000 | 29,977 | `31e00b8e792cac2f1ef8f1b6d5b754c381a617d709095ae018d348530b1b644c` |
| `simple_2page.pdf` page 1, scale 1.0, rot 0 | 400×300 | 480,000 | 50,252 | `7b2464dde4768bec1a272391034b15431325e7d423428fa1804ddaa637ca0fef` |
| `simple_2page.pdf` page 0, scale 1.0, rot 90° | **300×400** (axes swapped) | 480,000 | 29,855 | `76c8f4ff1185811dfde6beea638cf10eea6f1ffb6bbe8ca371cb07fc423fca1a` |

- FNV-1a of real_dummy RGBA: `4137918309218393204`.
- The raw RGBA was written to `/tmp/opencode/pdfium-test/real_dummy_595x842.rgba` and `simple_2page_p0_400x300.rgba`. Independent `sha256sum` matches the Blood-computed hash for both files.
- Tests also assert: second render equals first; page 0 ≠ page 1; rotated ≠ unrotated; scale 0.5 → 200×150; invalid page 2 → `InvalidPage`; scale 0 → `InvalidScale`; scale 40 → `BitmapTooLarge`; encrypted → `DocumentEncrypted`; corrupt/truncated/junk → `CorruptDocument` (or `DocumentOpenFailed`).
- `page_count`: real_dummy 1, simple_2page 2, encrypted/corrupt/truncated fail at open. Encrypted fails at `FPDF_LoadMemDocument64` with PDFium error 4 mapped to `RasterError.DocumentEncrypted`; corrupt/truncated map PDFium error 3 to `RasterError.CorruptDocument` — no password prompt support yet, by design (v1 rejects encrypted PDFs gracefully).

### 5.4 Latency (final 20-iteration run, warm process, page ~2 MB output)

| Operation | Min | Median (p50) |
|---|---:|---:|
| First `open` (includes lazy `dlopen` + `FPDF_InitLibrary`) | 416,162 ns (~0.42 ms) | — |
| Warm `open` (copies 13,264 B PDF) | 6,513 ns | 7,494 ns (~0.0075 ms) |
| `page_count` on open doc | 20 ns | 20 ns |
| `render_page` page 0, scale 1.0, 595×842 (alloc + render + BGRA→RGBA) | 301,106 ns (~0.30 ms) | 324,791 ns (~0.32 ms) |

A prior run measured warm open min 9,297 ns / p50 10,149 ns and render min 429,587 ns / p50 439,326 ns, so expect roughly 0.30–0.44 ms per 595×842 page on this machine. Open for the 2-page fixture warm: ~7.2 µs; first open of real_dummy in a process is ~0.4 ms (library load). `render_page` includes a page-size query (one extra `FPDF_LoadPage`/`ClosePage`), buffer zero-allocation, rendering, and the pixel swap loop. Memory for one page = width×height×4 (2.0 MB for 595×842); the 256 MiB pixel cap is the current ceiling.

### 5.5 Android ABI assets (from release metadata; not built here)

Release `chromium/8218` assets:

| Asset | ABI / target | Asset size | `lib/libpdfium.so` inside | Notes |
|---|---|---:|---:|---|
| `pdfium-android-arm64.tgz` | Android arm64-v8a | 3,654,850 B (3.49 MiB) | 6,778,064 B (6.46 MiB) | Primary phone ABI |
| `pdfium-android-x64.tgz` | Android x86_64 | 3,858,558 B (3.68 MiB) | 7,127,392 B (6.80 MiB) | Emulator / x86_64 devices |
| `pdfium-android-arm.tgz` | Android armeabi-v7a | 3,064,883 B | not extracted | 32-bit ARM (not required for v1) |
| `pdfium-android-x86.tgz` | Android x86 | 3,609,445 B | not extracted | 32-bit x86 (not required) |
| `pdfium-v8-android-arm64.tgz` / `-x64.tgz` | Android with V8 (JS) | 11,971,113 B / 12,842,171 B | not extracted | unnecessary (JS disabled in reader) |

Downloaded SHA-256: arm64 `a6c7d074a41e049d61b6ca748fa87baed9da92db2e70f66e84cfd371db425aa3`; x64 `938d8a941e280c494900a64c81e9b3bb184a71774c02db9973d0040ac38c03b2`.  
**APK impact:** per bundled ABI the .so is ~6.5–6.8 MB uncompressed (plus small C shim; ~3.5–3.7 MB compressed asset). Shipping arm64-v8a + x86_64 costs ~13.9 MB of native library uncompressed before APK compression; split APKs / ABI splits are preferable.

---

## 6. Blocker status / attempts

**No remaining blocker for PDFium FFI on Linux x86-64.** Issues encountered and resolved:

1. Blood manifest path rules: external `include_dirs`, `lib_dirs`, `-isystem/-L/-Wl,-rpath` paths, and in-package symlinks are rejected. Fixed by vendoring `include/fpdfview.h` and `dlopen`-ing `libpdfium.so` at runtime.
2. Blood test runner gives pure tests a hermetic environment, so a linked `libpdfium.so` failed to load for tests that only touch the fake backend. Runtime `dlopen` removed the load-time dependency.
3. `FPDF_LoadMemDocument64` keeps a pointer to the input PDF bytes; Blood's input Vec could be dropped/reused while the document stayed open, yielding an all-white render. Fixed by copying bytes into the shim's document handle (verified: 1,055 non-blank pixels / matching hash).
4. `FPDFPage_SetRotation` mutated the loaded page so later renders of the same page inherited rotation. Fixed by using `FPDF_RenderPageBitmap`'s `rotate` argument.
5. The W3C `dummy.pdf` is A4 (595×842 pt), not Letter (612×792); tests and hashes now pin 595×842.
6. `pkg/pdf` cannot decode the real dummy PDF's font encoding (raw 21-byte text), documented rather than worked around.

---

## 7. Recommendation

**Choose PDFium via Blood FFI** behind the `PageRasterizer` service, packaged per Android ABI (arm64-v8a primary, x86_64 for emulator; 64-bit only, no V8). Reasons:
- Verified real rasterization on Linux x86-64 for a real-world PDF and a generated 2-page PDF, with dimensions, rotation, scale, alpha, non-blank pixel checks, deterministic SHA-256, and independent hash confirmation.
- Graceful typed errors for encrypted, corrupt, truncated and non-PDF input; clean page-count/pages mismatch path for app-level rejection.
- C ABI is small (six functions), easily isolated in `packages/ffi`/reader; Blood manifest / extern service binding works without `std.Unsafe` in Blood code.
- Performance on this host is comfortably interactive for page turns (warm page render ~0.3–0.4 ms for 2 MB RGBA; page count ~20 ns; doc open ~7–10 µs after one-time ~0.4 ms library init).
- Android ABIs are available from the same release; arm64-v8a .so is 6.46 MiB (3.49 MiB tgz), x86_64 6.80 MiB (3.68 MiB tgz).

**Platform `PdfRenderer` via JNI** is the fallback, not the primary pick: it would avoid bundling 6.5–6.8 MB per ABI and uses Android's framework, but it is Android-only (no desktop tests or Linux bake-off), needs a Java/JNI shim, has less control over rendering (e.g. no annotation/form parity, Android-version-dependent behavior), and was not verified here. Keep the `PageRasterizer` layer boundary so it can still be swapped if Android packaging/size later blocks PDFium.

**S3 gate:** passes the Linux rasterization, encrypted-rejection and basic latency/size checks; full S3 acceptance (20+ real PDF corpus incl. 100 MB+/500+ pages, CJK/RTL/scanned, device OOM, APK size, rotation/zoom/pinch UX, page-count parity against server `coord_total`) still needs Android/NDK/device work and a larger corpus.

---

## 8. Limitations (honest scope)

- Verified **only on Linux x86-64**; no Android NDK build, .so loading, APK packaging, 16 KB page-size alignment, or device/emulator run was done. Android sizes come from release metadata/archive listing only.
- Small corpus (3 valid PDFs + 3 negative fixtures): no 100 MB+/500-page document, scanned/image-only PDF, CJK/RTL, or memory-pressure/OOM testing.
- `pkg/pdf` text extraction is ASCII-only; real PDF with non-embedded font gave raw bytes. Full text/ToUnicode/CID is a known gap (not needed for v1 PDF display).
- PDFium shim has no password entry (encrypted PDFs are rejected), no TOC/outline extraction, no annotations rendering flag (`FPDF_ANNOT`) tested, and no concurrent-render thread-safety test. The shim copies the whole PDF per `open`; a production reader should keep one open document and cache it, with explicit linear/closed-handle enforcement instead of a `Copy` handle wrapper.
- `FPDF_RenderPageBitmap` runs on the caller's thread; Sanguine must still render off the UI thread and add the bounded page cache (current ±1 + thumbnails).
- License/notices: PDFium is BSD-3-Clause with third-party licenses (see extracted `licenses/` and `include/PDFIUM_LICENSE.txt`); ship notices with the app and pin the release/commit.
- Lint is advisory-only here: `blood check` is clean; `blood test` 9/9; `blood lint` reports benchmark catch-all warnings/unwired test-only exports, not failures.

---

## 9. Commands and output (final state)

```sh
cd /home/luis/Projects/sanguine/spikes/s3-pdf
export PATH=/tmp/opencode/blood-bin/v0.0.19:$PATH

blood pkg lock
# pkg: 1 verified dependencies

blood check
# ok: check

blood test
# ok listed=0 picked=9 executed=9 passed=9 failed=0 skipped=0 refused=0
#   (3 rasterizer, 3 pkg/pdf probe, 3 PDFium FFI tests)

blood build spike_pdf.main -o /tmp/opencode/pdfium-test/spike_bench
# ok: built spike_pdf.main -> /tmp/opencode/pdfium-test/spike_bench

/tmp/opencode/pdfium-test/spike_bench
```

Benchmark output (final run; `spike_bench` output saved at `/tmp/opencode/pdfium-test/bench.txt`):

```text
== pkg/pdf probe (blood v0.0.19) ==
pkg/pdf fixture=real_dummy.pdf bytes=13264 pages=1 quick=1 agree=true v=1.4 objects=15 streams=3 compressed=0 text_len=21 ff=1 text="<raw control bytes>" probe_ns=116719
pkg/pdf fixture=simple_1page.pdf bytes=1412 pages=1 quick=1 agree=true v=1.4 objects=20 streams=1 compressed=0 text_len=53 ff=1 text="Sanguine S3 - page one|Blood pkg/pdf + PDFium spike|" probe_ns=7685
pkg/pdf fixture=simple_2page.pdf bytes=1771 pages=2 quick=2 agree=true v=1.4 objects=20 streams=2 compressed=0 text_len=94 ff=2 text="Sanguine S3 - page one|Blood pkg/pdf + PDFium spike|Sanguine S3 - page two|second page text|" probe_ns=6091
encrypted_rc4.pdf kind=PdfFailureKind.EncryptedOrUnsupported detail=unsupported PDF feature: encrypted PDF probe_ns=3136
corrupt.pdf kind=PdfFailureKind.MissingXrefOrTrailer detail=missing or invalid startxref/EOF marker probe_ns=721
truncated.pdf kind=PdfFailureKind.MissingXrefOrTrailer detail=missing or invalid startxref/EOF marker probe_ns=231
== PDFium FFI (Linux x86-64) ==
pdfium_build=chromium/8218 (PDFium 161.0.8218.0)
pdfium fixture=real_dummy.pdf open=ok open_ns=416162 pages=1 count_ns=110
pdfium fixture=simple_2page.pdf open=ok open_ns=7233 pages=2 count_ns=50
pdfium fixture=encrypted_rc4.pdf open=error error=RasterError.DocumentEncrypted open_ns=19757
pdfium fixture=corrupt.pdf open=error error=RasterError.CorruptDocument open_ns=2064
pdfium fixture=truncated.pdf open=error error=RasterError.CorruptDocument open_ns=2925
pdfium real_dummy pages=1 page=0 scale=1.0 dims=595x842 bytes=2003960 nonblank=1055 sha256=ea27272796d13a02896b3a9470d61eb24ef40462d8cff471c7c7a94ce154005f fnv64=4137918309218393204 well_formed=true
pdfium real_dummy corner_pixels tl=Option.Some { value: (255, 255, 255, 255) } center=Option.Some { value: (255, 255, 255, 255) }
latency real_dummy iters=20 open_ms_min=0 open_ms_p50=0 count_ns_min=20 count_ns_p50=20 render_ms_min=0 render_ms_p50=0 render_ms_max=0
latency_ns open_min=6513 open_p50=7494 count_min=20 render_min=301106 render_p50=324791
pdfium simple_2page pages=2 p0=400x300 nonblank=29977 sha256=31e00b8e792cac2f1ef8f1b6d5b754c381a617d709095ae018d348530b1b644c
pdfium simple_2page p1=400x300 nonblank=50252 sha256=7b2464dde4768bec1a272391034b15431325e7d423428fa1804ddaa637ca0fef
pdfium simple_2page p0_rot90=300x400 nonblank=29855 sha256=76c8f4ff1185811dfde6beea638cf10eea6f1ffb6bbe8ca371cb07fc423fca1a
pdfium simple_2page p0_vs_p1_equal=false p0_vs_rot_equal=false
```

(The bench escapes `\x0c` page terminators as raw terminal control chars; the real_dummy text line above is represented as `<raw control bytes>` because it is not valid readable text.)

Note for reproducing: `libpdfium.so` is expected at `/tmp/opencode/pdfium-test/linux-x64/lib/libpdfium.so` or set `SPIKE_PDFIUM_LIB=/path/to/libpdfium.so`. Fake and `pkg/pdf` tests run without PDFium loaded; `blood build`/tests need the PDFium tarball extracted at that path.

---

## 10. Next steps toward Sanguine v1

1. Move the shim + `PdfiumLib` extern service into Sanguine's `packages/ffi` (only FFI package), with root `allow_ffi` grants; keep `PageRasterizer` in `reader` and add the bounded page cache + worker rendering.
2. Cross-compile/package PDFium Android arm64-v8a and x86_64 `.so` into split APKs with 16 KB alignment, license notices, and verify `dlopen` path / `System.loadLibrary` strategy on device (confirm JNI/NDK host linkage in S4).
3. Expand the PDF corpus (20+ real PDFs incl. scanned, CJK/RTL, 100 MB+/500+ pages), test OOM/memory ceiling, render off UI thread, and validate page count against `coord_total`.
4. Decide password policy (likely reject encrypted PDFs in v1, wire `FPDF_LoadMemDocument64` password if later allowed) and optionally add PDFium outline/TOC extraction.
