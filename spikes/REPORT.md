# Sanguine M1 integration report

**Date:** 2026-12-22  
**Compiler:** Blood v0.0.19 (`/tmp/opencode/blood-bin/v0.0.19/blood`, `#5e13f0cd`)  
**Workspace:** `/home/luis/Projects/sanguine` (Linux x86-64, headless; PDFium at `/tmp/opencode/pdfium-test/linux-x64/lib/libpdfium.so`)  
**Scope:** M1 all-spikes integration: one headless end-to-end scenario linking S1/S2, D1, S6, S3, A1 (and fixed-page PDF asset), plus `spikes/run-all.sh` covering every spike's evidence. No spike logic was changed; only the new `spike_integration` package, one workspace member entry, `run-all.sh`, and this report were added.

## Overall verdict

- **Integration scenario: PASS.** `spike_integration` compiles at workspace root and its 2 tests pass; the runnable entry prints `INTEGRATION_OK` with deterministic counts and a BLAKE3 sync state hash.
- **All-spikes verification: PASS.** `spikes/run-all.sh` completed with **PASS=20, FAIL=0, SKIP=1**; the single SKIP is Android on-device/emulator runtime (no device attached). Exit status 0.
- **Spike verdicts:** S1+S2 PASS (with scope limits), D1 PASS, S6 PASS, S3 PASS on Linux x86-64 PDFium FFI (Android ABIs not built/run), A1 PASS for loopback mock/plaintext only, N1 PASS on loopback HTTP behind no live proxy, S4 build/package PASS; runtime later verified on an Android 15 API 35 emulator (x86_64 Play Store image + ARM64 translation: launch/render/touch/scroll/rotation PASS, IME/Back gaps confirmed; see `spikes/s4-android/RESULTS.md` and `artifacts/runtime/`), S5 wasm/fallback PASS with browser smoke on Canvas 2D.

## Spike results

### S1 + S2 — Reader text model, layout, tracking, selection

| Field | Result |
|---|---|
| Verdict | **PASS** for the spike scope (headless EPUB 3 text/layout/tracking/selection); limitations carried forward. |
| Key numbers | 31/31 tests pass; fixture `mini.epub` 3,076 B, 4 spine items, 704 canonical code points, weights 302/235/1/166, text model hash `sha256:3fc23fae6ca794eb415834862c402ebab12c84b1dabbb6b72f366518c087b859`; layouts on ch1 give 1 / 5 / 2 pages (small glyphs 301); jump-to-end adds 0 evidence before dwell, then only destination; 6 layouts reflow the same passage identically; selection/highlight tested across lines/pages, repeated phrases, CJK/emoji/combining marks. Results timings: release tests 1.106 s, CLI run 1 ms, binary 488,968 B. |
| Evidence paths | `spikes/s1-s2-reader/RESULTS.md`, `spikes/s1-s2-reader/src/*_tests.blood`, `spikes/s1-s2-reader/fixtures/mini.epub`, `spikes/s1-s2-reader/tools/gen_fixture.py` |
| Gaps | No NFC normalization (NFC deferred; decomposed/composed remain distinct); CSS subset only; malformed XHTML/OPF metadata/TOC gaps; greedy half-em layout with no fonts/shaping/bidi; in-memory integer-key controller, no persistence/outbox/real HLC; manifest verification not auto-wired into controller; grapheme-aligned selection only; 3 KB fixture, not the 10-book/50+ corpus; device performance unmeasured. |

### D1 — Store on bsqlite/sql.sqlite

| Field | Result |
|---|---|
| Verdict | **PASS** for schema/FTS/WAL/migration/backup questions. |
| Key numbers | 11/11 tests pass; schema v6 (6 forward migrations); pragmas WAL, `synchronous=2`, `foreign_keys=1`, `busy_timeout=5000`, `page_size=4096`; benchmark 5,000 works / 10,000 copies / 51,299 rows in 3,746 ms = 1,334.8 works/s, 13,694 rows/s; FTS+ranking p50 12.04 ms, p95 22.41 ms, p99 30.79 ms (FTS-only p50 1.686 ms); WAL snapshot readers see 5,000 while writer sees 5,001; backup restore equal, DB SHA-256 `60c56516…`, logical checksum `3d42aec8…`; tamper detected. |
| Evidence paths | `spikes/d1-store/RESULTS.md`, `spikes/d1-store/src/{schema,store,search,backup,bench}.blood`, `spikes/d1-store/src/{store,search}_tests.blood`, benchmark DB `/tmp/opencode/d1-store/run/sanguine.db` |
| Gaps | One optional external-oracle check blocked by the installed SQLite version; `blood lint` advisory warnings in dependency and spike helpers; benchmark on one host; `seed_dataset`/store not yet wired to N1 HTTP or S6 sync persistence. |

### S6 — Sync ops, snapshots, compaction, log epochs

| Field | Result |
|---|---|
| Verdict | **PASS** for pure in-memory convergence rules. |
| Key numbers | 21/21 tests pass (15 golden, 4 extra, 2 randomized); 8-seed simulation: 5 devices, 180–270 valid ops + injected invalid ops per seed, 61–77 pushes, 24–54 pulls, 17–22 snapshots, 4 compactions, 1 epoch reset, 1–12 final conflict copies; every seed ends `conv=1 hashes=1 ref=1 basesuffix=1 seqcontig=1 validok=1 copiesok=1 replayok=1`; e.g. seed 0 final seq 183, covered 398, hash `e8f72f9357b5eaad4d17aaa16577fb5b53155aeca68050a83ca98569e29a7ca6`. |
| Evidence paths | `spikes/s6-sync/RESULTS.md`, `spikes/s6-sync/src/*.blood`, `spikes/s6-sync/tests/{golden,extra,sim}_tests.blood` |
| Gaps | No network/JSON wire encoding/SQLite persistence yet; snapshot endpoint semantics under compaction (latest vs base) still a choice to confirm; conflict copies are modeled as synthetic server `annotation.create` ops consuming an extra seq; must be persisted consistently by the HTTP/bsqlite layer. |

### S3 — PDF rasterization

| Field | Result |
|---|---|
| Verdict | **GO with PDFium via Blood FFI** on Linux x86-64; Android ABI build/run remains unverified. |
| Key numbers | 9/9 tests pass; `pkg/pdf` parses/counts probes but cannot rasterize/decrypt/decode many fonts; PDFium `chromium/8218 (161.0.8218.0)`, `libpdfium.so` 8,365,128 B SHA-256 `b65f72ac…`; real W3C PDF 595×842, 480,000 RGBA bytes for 2-page fixture, nonblank 1,055 / 29,977 / 50,252; RGBA SHA-256: real dummy `ea272727…4005f`, page 0 `31e00b8e…b644c`, page 1 `7b2464dd…0fef`, rotated 90° 300×400 `76c8f4ff…ca1a`; warm open p50 ~0.0075 ms, render p50 ~0.325 ms (2 MB page); encrypted/corrupt/truncated rejected with typed errors. |
| Evidence paths | `spikes/s3-pdf/RESULTS.md`, `spikes/s3-pdf/rasterizer.blood`, `spikes/s3-pdf/pdfium_{ffi,backend,shim.c}`, `spikes/s3-pdf/fixtures/`, `/tmp/opencode/pdfium-test/bench.txt`, `/tmp/opencode/pdfium-test/lib/libpdfium.so` |
| Gaps | Linux x86-64 only; Android `.so` sizes are release metadata, not built/run; 3 valid PDFs + 3 negative fixtures only; no password entry, TOC/outline, annotations rendering test, concurrent-render test; shim copies whole PDF per open; `pkg/pdf` text extraction is ASCII-only and fails on the real fixture's encoded font; 100 MB+/500-page corpus and device OOM/performance unverified. |

### A1 — Acquisition helper (IRC/DCC + safe extraction)

| Field | Result |
|---|---|
| Verdict | **PASS** for plaintext helper logic and loopback mock E2E. |
| Key numbers | 23/23 tests pass; mock E2E parses 2 valid result lines + 1 rejected unsupported extension, downloads results 176 B SHA-256 `db8a7824…`, selects/echoes `Dune.epub`, downloads 201 B SHA-256 `17f903d4…`, extracts 89 B `book.epub` SHA-256 `0e7d50a4…`; default DCC policy rejects loopback offer `IpNotPublic { Loopback, 127.0.0.1 }`; loopback-test mode only allows 127/8, still rejects private/link-local/CGNAT/multicast/reserved; extraction limits reject traversal/symlink/zip bomb/unsupported types. |
| Evidence paths | `spikes/a1-acquire/RESULTS.md`, `spikes/a1-acquire/{protocol,policy,extract,client}.blood`, `spikes/a1-acquire/scripts/run_e2e.sh`, `spikes/a1-acquire/mock/mock_server.py`, `spikes/a1-acquire/fixtures/` |
| Gaps | No live IRC/channel verification; plain TCP loopback only, TLS egress (G-ACQ-TLS) not implemented; IPv4 only; ZIP only; no results-zip unwrapping; no content sniff/DRM/EPUB validation in helper (downstream ingest must do it); single-flow spike lacking queue/IPC/cancel/retry/crash recovery; SHA-256 uses unaudited `std.crypto`. |

### N1 — HTTP API/auth slice

| Field | Result |
|---|---|
| Verdict | **FEASIBLE / PASS** for loopback HTTP contract; reverse-proxy TLS and audited native KDF wiring still production work. |
| Key numbers | 9/9 tests pass; live contract test **28/28** checks pass; release binary 987,808 B (run-all rebuilt 1,002,992 B); login Argon2id (dev params 4096 KiB t=2 p=1) mean ~1.56 ms; load test 1,000 sequential keep-alive requests 18,294 req/s p99 0.174 ms; 1,000 concurrent x32 8,030 req/s p99 12.36 ms (client/Python-bound; prior 4.4k–8.0k), 0 HTTP errors; server single-threaded ~7.3 MB RSS after live+load; headers/CSP/problem+json/cookie `HttpOnly SameSite=Strict Max-Age=43200`, `Secure` behind proxy mode, CSRF via `X-CSRF-Token`. |
| Evidence paths | `spikes/n1-http/RESULTS.md`, `spikes/n1-http/{api,model,store,native,main}.blood`, `spikes/n1-http/live_test.py`, `spikes/n1-http/load_test.py`, binary `/tmp/opencode/n1-http/spike_http_server` |
| Gaps | Caddy not installed and no live HTTPS reverse-proxy test (loopback HTTP + sample Caddyfile only); default login uses `std.crypto.Argon2` (unaudited) rather than the tested libsodium FFI boundary; sessions in memory and lost on restart; works are an in-memory catalog, not D1 bsqlite; no sync endpoints yet. |

### S5 — Web admin (wasm + fallback)

| Field | Result |
|---|---|
| Verdict | **WORKS** for wasm `pkg/ui` browser app (Canvas 2D headless Firefox) and `pkg/http` server-rendered fallback. |
| Key numbers | wasm tests 3/3 (`--engine vm`), fallback tests 5/5; bundle 900,660 B total (`surface.wasm` 743,110 B SHA-256 `3b5bc759…fd6f`, 6 JS files 121,839 B, `index.html` 1,501 B SHA-256 `d40ded63…777f`, `ui.wgsl` 34,210 B); fallback binary 905,104 B SHA-256 `9e126c15…3da`; wasm has zero imports; browser smoke (Firefox 161.0 headless) verified login form → pointer Sign in → catalog → Sign out → login with Username preserved; fallback smoke verified 200/303/401/403, CSRF, session rotation, logout, CSP/security headers, static assets. |
| Evidence paths | `spikes/s5-web/RESULTS.md`, `spikes/s5-web/src/web.blood`, `spikes/s5-web/fallback/main.blood`, `spikes/s5-web/web/`, `spikes/s5-web/scripts/{web,fallback}_smoke.py`, `spikes/s5-web/evidence/` |
| Gaps | WebGPU renderer not exercised (headless Firefox fell back to Canvas 2D); static text lives in canvas (no ARIA text audit); no keyboard/IME matrix; wasm app uses hardcoded demo login and has no API/cookie wiring; fallback password is plaintext demo constant, sessions memory-only, CSRF form-field only; bundle not served by server yet (static `python -m http.server` smoke); native `pkg/ui` Linux tests/build blocked by GNU inline asm/linker issuer on this toolchain. |

### S4 — Android host + platform bridges

| Field | Result |
|---|---|
| Verdict | **BUILD/PACKAGE PASS**; Android runtime launch/rendering/input **NOT VERIFIED**. |
| Key numbers | core tests 4/4 + root `blood check` pass; arm64 cdylib ~989,736 B with 16 KiB ELF alignment and required `blood_android_*` exports; APK `artifacts/sanguine-spike-debug.apk` 1,016,227 B SHA-256 `95eae125fe169b9293ac8e5a7b813f6c3932be4cae71f1678ef920f43d8d096d`, v3-signed (cert SHA-256 `9e005ec1…5d26`), `apksigner verify` Verifies, `zipalign -c -P 16 -v 4` passes, `aapt2` package `dev.luis.sanguine.spike`, minSdk 28 / targetSdk 35, launchable `android.app.NativeActivity`, `native-code: arm64-v8a`, 6 ZIP entries, no `classes.dex`. |
| Evidence paths | `spikes/s4-android/RESULTS.md`, `spikes/s4-android/PLATFORM-BRIDGES.md`, `spikes/s4-android/artifacts/`, `spikes/s4-android/build-apk.sh`, `spikes/s4-android/run-tests.sh`, `spikes/s4-android/tools/clang-gnu` |
| Gaps | No emulator/device attached: rendering, Vulkan swapchain, touch, lifecycle/rotation, IME, text shaping and performance untested; stock host has no printable-key/IME `InputConnection`, clipboard bridge, or a11y tree; no JNI/Java shims for Keystore/SAF/share/camera/background scheduler; arm64-v8a only (no x86_64 target in v0.0.19); NDK r29 required because Blood emits scalar `fshl` intrinsic workaround; host clang wrapper needed for `pkg/ui` inline asm. |

## Combined headless scenario

**Package:** `spikes/integration/` (`spike_integration`, entry `spike_integration.main`; files `package.blood`, `src/main.blood`, `src/scenario.blood`, `tests/integration_tests.blood`). Added to root `workspace.blood` members. No new workspace grants were needed (existing `sql.sqlite -> bsqlite/sql` grants suffice). The integration manifest declares the six PDFium C symbols it needs via `ffi: Ffi` so the root entry can wire `spike_pdf.PdfiumLib/PdfiumRasterizer` under v0.0.19's dependency-FFI rules; no spike source or public wrapper was changed.

The scenario genuinely chains all stages in one run (and is deterministic across fresh runs; 2/2 tests pass, including a two-run equality test):

1. **Reader S1/S2:** loads `spikes/s1-s2-reader/fixtures/mini.epub` via cwd/env-robust path resolution, opens/lays out ch1 with the small layout (3 pages, 301 glyphs, 302 units). Drives `TrackingController`: Open page 0 + 1,000 ms dwell → evidence; Jump to end after 50 ms and flush at 999 ms → still 0 new evidence/coverage; dwell completes at 1,050 ms → destination evidence only; middle page gap stays uncovered; progress yields covered 119, 394‰, frontier 72, gap 183. A second controller opens the last page with dwell. Selection across lines/pages via hit-test points returns canonical `[58,169)` (2 pages, 6 highlight rects, 111-code-point quote `Nothing here is hurried … clocks`).
2. **PDF S3:** reads `spikes/s3-pdf/fixtures/simple_2page.pdf`, asserts FakeRasterizer page count 2, 400×300 RGBA (480,000 B), deterministic nonblank pages, rotation; when `SPIKE_PDFIUM_LIB` or the default `/tmp/opencode/pdfium-test/linux-x64/lib/libpdfium.so` exists, also asserts PdfiumRasterizer produces the S3-pinned SHA-256 hashes (otherwise reports `pdfium={skipped:…}`). PDF is represented in D1 and S6 as a fixed-page asset (`asset-quiet-pdf`, coord_total 2).
3. **A1 acquisition:** parses a DCC/SEND line from the mock grammar, builds a NAMES tracker with elevated `bookserver`, runs default `DccPolicy.check` and asserts `IpNotPublic { Loopback }`; parses `result_list.txt` (2 valid, 2 allowed, 1 unsupported extension rejected) and extracts `book.zip` through `process_download` to `/tmp/opencode/spike-integration-a1/req-001/book.epub` (89 B, SHA-256 `0e7d50a4…`). The parsed `Dune` result is inserted as a D1 work.
4. **Store D1:** opens `sql.sqlite.Memory`, runs `configure_store()` + all 6 `apply_migrations`, seeds 64 works via `seed_dataset(64)`, inserts `w-quiet-river` + assets for both EPUB and PDF + copies/edition + `w-dune`, then queries `search_works`: "quiet river" hits only `w-quiet-river` top, "Dune" hits `w-dune`, and a first-word search over the seeded dataset finds `w-000000` through FTS triggers.
5. **Sync S6:** two simulated clients/devices (A/B) map reader outputs to sync ops against a server with EPUB asset (coord_total 704, `epub_text_v1`) and fixed-page PDF asset (2, `pdf_pages_v1`): A pushes open + page-0 evidence + jump position first (server shows jump position with 0 extra evidence and gap still uncovered), then destination evidence + highlight `annotation.create` carrying canonical selection range/quote; B reads the last page with its own dwell and opens the PDF page. Sync asserts evidence union = 3 entries, covered 119, frontier 72, furthest end 302, gap overlap 0, PDF asset 0 covered / visited≥1. Concurrent same-field note patches on the highlight resolve by HLC LWW (`B note` wins) with loser `A note` in history; delete-vs-edit on a second note creates a server conflict copy `conflict-ann-note-2-13` and leaves the original tombstoned; all clients/server converge. Compaction at seq 14 returns 410 for old cursor 0; a pending B outbox op is pushed into a post-backup server (simulated lost response), server is restored from backup under `epoch-2`, B gets 409 `epoch_mismatch`, resyncs via snapshot, keeps/re-pushes its outbox (accepted at seq 15), A resyncs; a fresh snapshot client matches. Final: state hashes equal, highlight survives with range/quote/note `B note`/style `blue`, conflict copy survives, original note deleted, jump gap overlap still 0, read ranges = 2 matching the reader controller.

**Exact output** (`/tmp/opencode/spike_integration`, run from repo root and re-run from `spikes/integration` with identical output):

```text
INTEGRATION_OK book_total=704 book_hash=sha256:3fc23fae6ca794eb415834862c402ebab12c84b1dabbb6b72f366518c087b859 epub_sha=d8e7bb5f65af5015c17fe1244c341de56c19f1ae68bd58b29da30e997073f4ea store_works=66 seeded=64 store_hits=1 store_top=w-quiet-river seeded_found=true dune_found=true reader_pages=3 reader_glyphs=301 reader_ev=2 reader_covered=119 reader_permille=394 reader_frontier=72 reader_gap=183 sel=[58,169) sel_pages=2 sel_rects=6 quote_len=111 prev_covered=72 b_ev=1 gap_after_jump=0 sync_seq=15 sync_epoch=epoch-2 sync_evidence=3 sync_covered=119 sync_frontier=72 sync_gap_overlap=0 sync_ranges=2 sync_max_visited=303 sync_a_seq=15 sync_b_seq=15 clients_equal=true snapshot_equal=true sync_ann_note=B note sync_ann_style=blue sync_ann_quote_len=111 conflict_copy=conflict-ann-note-2-13 orig_deleted=true compact_seq=14 compact_archived=14 compact_min_retain=15 expired410=true epoch409=true outbox_repushed=1 pdf_fake={pages=2 p0=400x300 bytes=480000 sha256=620d8fd40e8d4a20b3c3e2c7c60eb09dab1cfe66f76ee2cae2d5ce355a8cb635 p1_sha256=197b793edcf0122155c67ab8c39a813a3f12a97f2e3db469207ab65bc3b45f3f rot90=300x400} pdfium={pages=2 p0=400x300 sha256=31e00b8e792cac2f1ef8f1b6d5b754c381a617d709095ae018d348530b1b644c p1_sha256=7b2464dde4768bec1a272391034b15431325e7d423428fa1804ddaa637ca0fef build=chromium/8218 (PDFium 161.0.8218.0)} pdf_sha=a9013179c6d78f7786b60a40ba911c4a4dc2daec67020677489ed2a1afc935a3 pdf_asset_covered=0 a1_parsed=2 a1_allowed=2 a1_first=Dune a1_reject=IpNotPublic:Loopback a1_extract=book.epub:89:0e7d50a4fe645e24336298d5f1b0ae1463e39a3c96bea5759f7a5ba6848f211d state_hash=ed823e2622f63d1e8295fd99d5cbff6e6bdfbeb8b45a97efe11af97fb9630211
```

Note: the sync asset is the EPUB asset `asset-quiet-epub` with full-book coord_total 704; the reader scenario operates on ch1 canonical offsets `[0,302)`, so the far end `[302,704)` is also uncovered in sync (the asserted gap is the ch1 middle page; overlap 0). The scenario does not exercise HTTP, file-backed SQLite/WAL/backup, live IRC/TLS, Android, or Web runtime paths — those remain covered only by their own spike evidence.

## `run-all.sh` verification

Command: `/home/luis/Projects/sanguine/spikes/run-all.sh` (run from repo root, exit 0). Logs were written to `/tmp/opencode/sanguine-run-all/20261222-232102-3022327`. Check functions run in subshells with `set -eo pipefail`; the script continues after failures and exits nonzero if any required check fails.

| Status | Check | Key evidence |
|---|---|---|
| PASS | root `blood check` | `ok: check` |
| PASS | N1 native blood test | 9/9 |
| PASS | A1 native blood test | 23/23 |
| PASS | S6 native blood test | 21/21 (8-seed convergence pass) |
| PASS | D1 native blood test | 11/11 incl. benchmark |
| PASS | S1+S2 reader native blood test | 31/31 (package cwd; fixture relative paths) |
| PASS | integration package blood test | 2/2 |
| PASS | S3 native blood test | 9/9 (package cwd; PDFium `/tmp/opencode/pdfium-test/linux-x64/lib/libpdfium.so`) |
| PASS | S3 benchmark/evidence | `pdfium_build=chromium/8218`; real_dummy 595×842 SHA `ea2727…`; simple_2page 400×300 SHA `31e00b…` / `7b2464…`; encrypted rejected |
| PASS | S4 `run-tests.sh` | core 4/4 + root `ok: check` |
| PASS | S4 APK existence + SHA-256 | 1,016,227 B; matches `95eae125…096d` and `SHA256SUMS` |
| PASS | S4 APK apksigner/zipalign/aapt2 verify | v3 Verifies (cert `CN=Sanguine Spike`), 16 KiB aligned, NativeActivity, arm64-v8a, no `classes.dex` |
| SKIP | S4 Android runtime on device/emulator | no device/emulator attached (`adb devices` empty) |
| PASS | S5 wasm bundle + fallback artifacts | SHA-256s 3b5bc7…/d40ded…/9e126c…; wasm magic 0061736d; 6 JS + `ui.wgsl`; index CSP `wasm-unsafe-eval`; fallback executable |
| PASS | S5 fallback HTTP smoke | `FALLBACK SMOKE OK` |
| PASS | S5 web smoke (headless Firefox) | Firefox 161.0, Canvas 2D; `WEB SMOKE OK` |
| PASS | N1 build release server | `ok: built spike_http.main`, 1,002,992 B |
| PASS | N1 live server + live_test.py | 28 passed, 0 failed |
| PASS | N1 load_test.py (optional) | 300 sequential + 300 concurrent x16, errors=0 both (~16.4k seq / concurrent client-bound) |
| PASS | A1 mock E2E | `E2E_OK`, `MOCK MOCK_OK`, `DENY_OK` negative policy |
| PASS | integration binary end-to-end | `INTEGRATION_OK`; identical output from repo root and package cwd |

**Summary: PASS=20 FAIL=0 SKIP=1, RUN-ALL: PASS.**

## Remaining unverified / blocked

- **Android runtime:** no device or emulator; APK launch, Vulkan render, touch/scroll, lifecycle/rotation snapshot, soft keyboard/IME, accessibility, clipboard, JNI bridges (Keystore/SAF/share/camera/scheduler), performance, and 16 KiB page behavior on device are unverified. Only arm64-v8a artifact exists; no x86_64 target in Blood v0.0.19.
- **Web platform:** WebGPU path and headed browser matrix unverified (only headless Firefox Canvas 2D); static text in canvas lacks ARIA/accessibility audit; keyboard/IME matrix not automated; wasm bundle is served by a static Python server in smoke, not yet by the Blood server with CSP headers; no API/cookie client in wasm. Native `pkg/ui` tests/build on Linux still blocked by the toolchain's `-fno-gnu-inline-asm` handling.
- **Network/TLS/auth:** No live HTTPS reverse proxy test (Caddy absent), no TLS egress for IRC acquisition (G-ACQ-TLS design only), no live IRC channel run; N1 default KDF uses unaudited `std.crypto` unless the tested libsodium FFI boundary is wired; N1 sessions/catalog are in memory, not D1 bsqlite; no sync HTTP endpoints exist yet.
- **Store/sync production gaps:** D1's optional external oracle was blocked by installed SQLite version; S6 is pure in-memory with no JSON/HTTP/SQLite persistence; snapshot endpoint semantics under compaction and synthetic conflict-copy persistence are spec choices still to confirm; integration uses `sql.sqlite.Memory`, not file-backed WAL/checkpoint/backup, and exercises a subset of sync rules (though full S6 tests run separately).
- **Reader/PDF corpora:** Reader lacks NFC normalization, full CSS cascade, general malformed-XHTML recovery, OPF metadata/TOC extraction, real fonts/shaping/bidi, real-device frame timings, and a 10-book/50+ EPUB parity corpus. PDF verification is Linux x86-64 only with 3 valid + 3 negative fixtures; Android PDFium ABI packaging/loading, encrypted/password policy, large/500-page/OOM, concurrent rendering, TOC/outline and general text extraction (font/ToUnicode) are unverified; `pkg/pdf` text extraction cannot decode the real dummy fixture's font.
- **Integration scenario limits:** PDFium-unavailable branch was not exercised in this environment (library present); path resolution was checked from repo root and package cwd, not arbitrary installs outside the known candidates (env overrides `SANGUINE_ROOT`/`SANGUINE_SPIKES_DIR` are supported). Conflict scenario covers same-field LWW + delete-vs-edit copy, not every S6 failure mode in one run.

## Concrete next steps for M2

1. **HTTP + store + sync wiring:** Replace N1 in-memory `AuthStore`/catalog/sessions with D1 bsqlite migrations; persist S6 `sync_op`/`processed_op`/`sync_snapshot` and materialize user state through N1 JSON endpoints. Decide snapshot endpoint semantics (latest vs compacted base) and persist synthetic conflict-copy ops; add HTTP contract + epoch-410 integration tests through the reverse proxy boundary.
2. **Audited crypto/TLS boundary:** Wire the libsodium (or equivalent audited OpenSSL) KDF FFI from N1 `native.blood` into the default login path with production Argon2 params and measure; implement audited TLS egress for A1 (feature-gated, certificate validation, no plaintext fallback) and then run a small live IRC smoke in a safe channel.
3. **Reader to sync path:** Wire reader controller/outbox to S6 with real HLC keys and D1 outbox tables; add NFC normalization (or shared std normalization) and re-pin manifest version/hash; wire manifest verification into open/reject flow; expand EPUB corpus and CSS/OPF/TOC coverage; connect selection highlight annotations to S6 annotation create/patch/delete; add page cache and off-main-thread layout with device timing targets.
4. **PDF on Android and server:** Build/package `libpdfium.so` for arm64-v8a (and x86_64 for emulator) with 16 KiB alignment in `packages/ffi`, keep one open document + bounded page cache, render off UI thread, add password/DRM policy and TOC/outline plan, and add server-side PDF structural validation/ingest job using `pkg/pdf` where sufficient. Expand fixtures to large/scanned/CJK/RTL PDFs.
5. **Android runtime + platform bridges:** Attach/emulate arm64 device and run the signed APK; capture logcat for Vulkan renderer, touch scroll, rotation/state restore; add minimal JNI IME/InputConnection and clipboard shim first, then accessibility View/provider shim, Keystore/SAF/share/camera/background scheduler bridges per `PLATFORM-BRIDGES.md`; report upstream compiler issues (scalar rotate intrinsic, Linux `pkg/ui` asm/deplibs, dependency FFI wiring ergonomics).
6. **Web production path:** Serve the content-hashed wasm bundle from the Blood HTTP server with CSP response headers; add wasm API/CSRF client; run WebGPU + headed browser matrix and keyboard/IME/a11y audit; decide whether to maintain the fallback login as a hardened low-end path (bcrypt/Argon2 + persistent sessions) or retire demo credentials.
7. **Acquisition pipeline:** Add A1 queue/IPC/cancel/retry/reconnect, results-zip handling, content sniff/DRM/EPUB validation handoff into D1 ingest/jobs, quarantine retention policy, IPv6 policy; connect extracted `book.epub` to S1 opening/validation in an end-to-end ingest job.
8. **Verification/CI:** Keep `spikes/run-all.sh` as the M1 gate baseline; add integration tests for HTTP+SQLite file-backed WAL/backup and on-device smoke when hardware is available; record fresh evidence timestamps/hashes and remove temporary PDFium/workspace caches from release artifacts.
