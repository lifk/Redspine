# Measurements

Measurements are recorded per milestone/spike with dataset, commands, tool versions and pass/fail. Nothing in the design docs is a measured number until it appears in a file here (or in the linked spike `RESULTS.md` while the spike is still in progress).

## M1 spikes

| Spike | Record | Status |
|---|---|---|
| S1+S2 — Blood-native EPUB reader, tracking, selection/highlights | [spikes/s1-s2-reader/RESULTS.md](../../spikes/s1-s2-reader/RESULTS.md) | **done** — 31 tests; mini EPUB 704 cp; jump/reflow/mask/selection goldens pass; headless only |
| S3 — PDF rasterization bake-off | [spikes/s3-pdf/RESULTS.md](../../spikes/s3-pdf/RESULTS.md) | **done** — 9 tests; PDFium FFI renders real PDF (595×842 RGBA), ~0.32 ms warm; pkg/pdf has no renderer |
| S4 — Blood Android host + platform bridges | [spikes/s4-android/RESULTS.md](../../spikes/s4-android/RESULTS.md) | **artifact done** — signed 1.02 MB arm64 NativeActivity APK, no DEX; runtime launch untested (no device) |
| S5 — Blood Web admin host | [spikes/s5-web/RESULTS.md](../../spikes/s5-web/RESULTS.md) | **done** — wasm UI runs in headless Firefox; fallback passes smoke |
| D1 — bsqlite schema/FTS5/WAL/ACID/perf | [spikes/d1-store/RESULTS.md](../../spikes/d1-store/RESULTS.md) | **done** — 11 tests; 5k works/10k copies in 3.75 s; search p95 22.4 ms; backup/restore OK |
| N1 — pkg/http + Blood auth slice | [spikes/n1-http/RESULTS.md](../../spikes/n1-http/RESULTS.md) | **done** — 9 Blood tests + 28 live checks; ~18k req/s seq, ~8k conc; ~7.3 MB RSS |
| A1 — IRC/DCC helper skeleton | [spikes/a1-acquire/RESULTS.md](../../spikes/a1-acquire/RESULTS.md) | **done** — 23 tests + mock E2E OK; 10 s pacer, DCC policy, safe extraction |
| S6 — sync convergence fuzz | [spikes/s6-sync/RESULTS.md](../../spikes/s6-sync/RESULTS.md) | **done** — 21 tests, 8 seeds × 5 devices converge with identical state hashes |

All eight spikes are complete and combined: see [M1-spikes.md](M1-spikes.md) for the verified summary and [spikes/REPORT.md](../../spikes/REPORT.md) for the full per-spike report and raw outputs. `bash spikes/run-all.sh` → PASS=20, FAIL=0, SKIP=1.
