# M1 — Spike results and integration (Blood v0.0.19)

**Date:** 2026-12-22  
**Compiler:** Blood v0.0.19 (`#5e13f0cd`), Linux x86-64 (AMD Ryzen AI MAX+ 395, 32 threads), glibc 2.44, clang 23.1.5  
**Consolidated report:** [`spikes/REPORT.md`](../../spikes/REPORT.md)  
**Runner:** `bash spikes/run-all.sh` → **PASS=20, FAIL=0, SKIP=1**, exit 0 (re-run and verified after integration).  
**Combined scenario:** `spikes/integration` (`spike_integration.main`) → **`INTEGRATION_OK`**, 2/2 tests pass.

All eight M1 spikes were implemented in parallel as separate Blood packages and then combined into one root workspace (`workspace.blood`, root `package.lock` with 18 pinned Blood dependencies) plus a headless integration package that links the store, reader/tracking/selection, sync, PDF and acquisition logic.

---

## Verdict table

| Spike | Verdict | Key evidence (measured here) | Main gaps / follow-ups |
|---|---|---|---|
| **S1+S2** Reader text model, layout, tracking, selection | **PASS** (headless scope) | 31/31 tests; `mini.epub` 3,076 B, 4 spine items, 704 canonical code points, weights 302/235/1/166, hash `sha256:3fc23fae…b859`; jump-to-end adds 0 evidence until dwell; same passage identical across 6 layouts; 301/301 glyph hit-tests; selection across lines/pages; release tests 1.106 s; binary 488,968 B. | No NFC in Blood v0.0.19 std (decomposed sequence counts 5 scalars); external CSS/OPF metadata/TOC not handled; layout is abstract greedy geometry, not `pkg/ui` shaping/fonts/bidi; strict XML scanner; one 3 KB fixture; in-memory integer-key tracking, no outbox/sessions yet. |
| **S3** PDF rasterization | **GO: PDFium via Blood FFI** (Linux x86-64 verified) | 9/9 tests; PDFium chromium/8218 (161.0.8218.0), `libpdfium.so` 8,365,128 B; real W3C PDF → 595×842 RGBA (2,003,960 B, 1,055 nonblank), SHA-256 `ea272727…4005f`; 2-page fixture pages 400×300, rotated 300×400, deterministic hashes; warm open p50 ~7.5 µs, render p50 ~0.32 ms; encrypted/corrupt/truncated rejected with typed errors. | Linux only; Android `libpdfium.so` assets were sized (arm64 6.78 MB, x64 7.13 MB) but not built/loaded in an APK; `pkg/pdf` has no renderer/decryption/full font decoding (real PDF text extracted as 21 raw bytes); only 6 fixtures, no large corpus/100 MB+ PDFs/TOC/annotations test. |
| **S4** Android host + APK | **PASS on emulator (launch/render/touch/scroll/rotation), IME/Back gaps confirmed** | 4/4 Blood core tests; arm64 cdylib 989,736 B, 16 KiB ELF alignment; APK `sanguine-spike-debug.apk` **1,016,227 B**, SHA-256 `95eae125…096d`; `apksigner` v3 verifies; `zipalign -c -P 16` passes; `aapt2`: `dev.luis.sanguine.spike`, minSdk 28/target 35, NativeActivity, arm64-v8a, **no `classes.dex`**. Runtime (Android 15 API 35 x86_64 Google Play image with ARM64 translation, KVM+SwiftShader): install Success, cold launch 572 ms, UI rendered, touch Read -> 1 read, scroll, Offline switch, rotation layout reflow + state retained, no crash entries, 54 MB PSS. | No physical arm64 device/on-device GPU profile. Stock host: IME fails (`showSoftInput ... not served`) so search cannot receive text; Back goes to launcher; clipboard, insets, Keystore/SAF/share/camera/barcode/background shims and real a11y unbuilt. NDK r29 needed; host clang wrapper needed for pkg/ui inline asm. Evidence: `spikes/s4-android/artifacts/runtime/`. |
| **S5** Blood Web admin | **WORKS** (wasm primary + fallback) | `spike_web` wasm built in 2.0 s cold → **743,110 B** wasm, 900,660 B bundle; zero wasm imports; **Firefox 161 headless** (Canvas 2D fallback) screenshots + real login → catalog → sign-out via pointer; 3/3 pure tests (`--engine vm`). `pkg/http` fallback binary 905,104 B, 5/5 tests + 13-step HTTP smoke (CSRF, session rotation, logout, CSP) all pass. | No WebGPU render exercised (headless lacks it); static text is canvas-painted (accessibility mirror only covers inputs/buttons); wasm app uses demo credentials, no API/cookie wiring yet; fallback is demo-grade (plaintext password, in-memory sessions, form CSRF only); native `pkg/ui` test linking blocked by incompatible C host asm/linker on this toolchain (does not affect wasm). |
| **D1** bsqlite store | **PASS** | 11/11 tests; schema v6 / 6 migrations; WAL, `synchronous=FULL`, FK ON; **5,000 works / 10,000 copies / 51,299 rows in 3,746 ms** (1,335 works/s, 13,694 rows/s); DB 15.45 MiB; 69-query search **p50 12.04 ms / p95 22.41 ms / p99 30.79 ms** (FTS-only p95 2.27 ms) — under 50 ms p95 target; WAL concurrent readers see 5,000 while writer sees 5,001; checkpoint truncates 32 MB WAL; backup/restore equal, tamper detected, 234 ms. | External `oracle/acid.sh` skipped: host SQLite 3.54.1 vs harness pin 3.54.0; ranking lacks OR/NOT/NEAR/prefix and Unicode diacritic parity; benchmark single-host; store not yet wired to N1 HTTP or S6 persistence; blob-store backup not covered. |
| **N1** HTTP/auth slice | **PASS / feasible** (loopback) | 9/9 Blood tests + **28/28 live checks**; cookie `HttpOnly; SameSite=Strict; Path=/; Max-Age=43200` (+`Secure` in proxy mode), CSRF `X-CSRF-Token`, problem+json errors, 401/403/413/415/422, logout, security headers; 1000 sequential keep-alive requests **18,294 req/s** p99 0.174 ms; concurrent ×32 **8,030 req/s** p99 12.36 ms (Python-client bound, 4.4k–8.0k range); ~7.3 MB RSS; release binary ~1.0 MB; Blood Argon2id login ~1.56 ms at test params; libsodium FFI hash/verify test passes. | No Caddy/nginx installed → no live HTTPS proxy test (sample Caddyfile only); default login uses unaudited `std.crypto.Argon2`; libsodium FFI is a tested ABI sketch not wired into login; in-memory sessions/catalog (lost on restart); no device Bearer/pairing/setup/sync endpoints; parser-level 413 lacks JSON/security headers. |
| **A1** IRC/DCC helper | **PASS** (loopback mock, plaintext) | 23/23 tests; mock E2E: handshake, NAMES, PING/PONG, honest `Sanguine 0.0.19` CTCP VERSION, `@search dune`, 2 valid results + `.exe` skipped, results 176 B, chosen book zip 201 B → extracted `book.epub` 89 B SHA-256 `0e7d50a4…211d`; default policy rejects loopback offer (`IpNotPublic.Loopback`); test-only loopback override still rejects private/link-local/CGNAT/multicast/reserved; traversal/symlink/zip-bomb/unsupported-type extraction rejected. | TLS egress (G-ACQ-TLS) not implemented (no live IRC; plaintext loopback mock only); IPv4-only DCC; ZIP only; no zipped result-list unwrap; single-flow spike (no queue/RPC/cancel/retry/reconnect); no content sniff/DRM/EPUB validation in helper; SHA-256 via unaudited std.crypto (spike evidence). |
| **S6** Sync protocol | **PASS** (pure in-memory) | 21/21 tests (15 golden, 4 extra, 2 randomized); **8 seeds × 5 devices**, 180–270 valid ops + invalid ops, 61–77 pushes, 24–54 pulls, 4 compactions, 1 epoch reset per seed; all seeds converge: client/server/fresh snapshot hashes identical, base snapshot+suffix = full replay, seq contiguous, 30-op duplicate replay leaves state unchanged, conflict copies preserved. | No JSON wire/HTTP/SQLite persistence yet; in-memory per-user only; snapshot endpoint latest-vs-base choice to confirm; conflict copy modeled as synthetic annotation.create consuming an extra seq; raw evidence kept in state rather than compacted HLC segments; no client optimistic outbox materialization. |

---

## Combined integration scenario (`spikes/integration`)

`spike_integration` depends on `spike_reader`, `spike_store`, `spike_sync`, `spike_pdf` and `spike_acquire`. It compiles at the workspace root and prints `INTEGRATION_OK` with deterministic output (identical from repo root and package cwd):

```text
book_total=704 book_hash=sha256:3fc23fae…b859
store_works=66 store_hits=1 store_top=w-quiet-river
reader_pages=3 reader_covered=119 reader_frontier=72 reader_gap=183
sel=[58,169) pages=2 rects=6 quote=111 chars
sync_seq=15 sync_epoch=epoch-2 sync_evidence=3 sync_gap_overlap=0
clients_equal=true snapshot_equal=true compact_archived=14 expired410=true epoch409=true
outbox_repushed=1 conflict_copy=conflict-ann-note-2-13
pdf fake/PDFium: 2 pages 400×300; hashes 31e00b8e…b644c / 7b2464dd…0fef
a1: default policy rejected loopback (IpNotPublic:Loopback); extracted book.epub 89 B 0e7d50a4…211d
pdf_asset_covered=0 state_hash=ed823e2622f63d1e8295fd99d5cbff6e6bdfbeb8b45a97efe11af97fb9630211
```

Full output and per-spike tables: [`spikes/REPORT.md`](../../spikes/REPORT.md). Re-run everything with:

```sh
export PATH=/tmp/opencode/blood-bin/v0.0.19:$PATH
cd /home/luis/Projects/sanguine
bash spikes/run-all.sh
```

### Verified run-all result (re-run during finalization)

```text
PASS=20 FAIL=0 SKIP=1
SKIP: S4 Android runtime in run-all.sh (no device/emulator attached by default) — separately verified 2026-12-23 on an API 35 emulator, see spikes/s4-android/artifacts/runtime/SUMMARY.txt
RUN-ALL: PASS
```

The 20 PASS checks cover: root `blood check`; native tests for N1 (9), A1 (23), S6 (21), D1 (11 incl. bench), S1+S2 (31), integration (2), S3 (9); S3 PDFium hashes; S4 tests/APK hash/apksigner/zipalign/aapt2; S5 bundle/fallback artifact checks, fallback HTTP smoke, and headless-Firefox wasm smoke; N1 release build, live API test (28), loopback load test; A1 mock E2E; integration binary `INTEGRATION_OK`.

---

## What the spikes prove — and what they do not

**Proven in Blood v0.0.19 (on this machine):**
- A real Blood server slice runs HTTP/1.1, cookie sessions, CSRF, Argon2id login and JSON catalog routes on loopback at ~18k req/s sequential, ~7.3 MB RSS.
- Pure-Blood SQLite (bsqlite/sql.sqlite) handles Sanguine's schema, migrations, FTS5 triggers, Blood-side BM25/weighted ranking, WAL reader snapshots and backup/restore at D1 scale within the search p95 budget.
- A Blood `pkg/ui` web app builds to wasm and runs in a real browser (Canvas 2D fallback) through a login/catalog/sign-out interaction; a Blood server-rendered fallback works too.
- A Blood `pkg/ui/android` app builds and packages into a signed, aligned, DEX-free NativeActivity APK using the stock C23/Vulkan/JNI host with NDK r29.
- Canonical EPUB text/layout/tracking/selection logic works headlessly in Blood, including jump-to-end zero-evidence, reflow-invariant canonical coverage, masks, exact hit-testing/selection and cross-layout highlight ranges.
- PDFium through Blood FFI renders real PDFs deterministically; the `PageRasterizer` seam and fake backend keep tests pure.
- IRC/DCC protocol, strict DCC policy and safe ZIP extraction work against a loopback mock; sync rules converge across randomized multi-device schedules with compaction and epoch reset.
- All pieces compose: the combined scenario drives store → reader → selection → sync (two devices, compaction, epoch, conflict copy) → PDF → DCC policy/extraction in one Blood executable.

**Not yet proven / blocked:**
- **Android runtime**: launch, render, touch/scroll, Offline switch and rotation now PASS on an Android 15 API 35 emulator (x86_64 Play Store image + ARM64 translation; `spikes/s4-android/artifacts/runtime/`); no physical arm64 device or GPU profile yet, IME/Back handling still fail in the stock host, and clipboard/insets/Keystore/SAF/share/camera/TalkBack remain unbuilt.
- **WebGPU**: browser smoke used Canvas 2D in headless Firefox; real-WebGPU and headed browser matrix are untested; wasm admin is not yet wired to the real API/cookies/CSRF.
- **Real network/TLS**: no Caddy/nginx live TLS proxy, no verified outbound native TLS egress, no live IRC; libsodium KDF is verified as an ABI sketch only and not yet the login path.
- **Productization gaps**: N1 store is in-memory (D1/S6 not wired through HTTP), S6 is in-memory (no JSON wire/bsqlite tables), reader lacks NFC/CSS/OPF richness and real `pkg/ui` fonts/shaping, PDF Android ABI/wrapper not built, D1 external ACID oracle skipped due to host SQLite version, and the D1 dataset is synthetic.

---

## Recommended next steps

1. **M2 — Blood server foundation:** wire **D1 store + N1 HTTP + S6 sync** (bsqlite-backed ops/snapshots/idempotency, real sessions/rate limits, setup/pairing/devices), move libsodium FFI KDF into the login path, add native TLS egress behind `pkg/http`, and serve the S5 Blood Web bundle at `/admin` with API/cookie/CSRF wiring. Keep the Blood server-HTML fallback.
2. **Android device loop:** get an arm64 device/emulator attached; install the S4 APK; test launch/render/touch/rotation/perf; implement the missing IME/clipboard/insets/Back/a11y host pieces and thin JNI/Java bridges for Keystore/SAF/share/camera/barcode.
3. **Reader → UI:** connect S1/S2 layout to `pkg/ui` text shaping/painting or port the needed Rune/Parley-style primitives; add NFC (implement/port), CSS subset, OPF metadata/TOC, 10-book corpus and scroll-mode tracking; then integrate `sanguine-reader` into the Android/web shared UI package.
4. **PDF on Android:** build/package PDFium for arm64-v8a, load it in the Blood app, validate the S3 corpus including larger/encrypted PDFs; keep `PdfRenderer` JNI as fallback.
5. **Acquisition/TLS:** implement the OpenSSL FFI egress path and helper RPC/queue/cancel; run mock suite through the actual worker protocol.
6. **Security & supply chain:** wire libsodium KDF, add TLS egress tests, pin/verify Blood compiler artifacts, and keep the gap register + ADRs updated as gaps close.