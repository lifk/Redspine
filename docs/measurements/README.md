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

## M2 product packages

| Package | Record | Status |
|---|---|---|
| `packages/server` (`redspine_server`) | [packages/server/RESULTS.md](../../packages/server/RESULTS.md) | **done (core + sync + ingest + reading + metadata/jobs + covers + background ingest)** — 17 tests; 78 contract + 83 ingest + 63 sync live checks; restart persisted |
| `packages/sync-store` (`redspine_sync_store`) | [packages/sync-store/RESULTS.md](../../packages/sync-store/RESULTS.md) | **done** — 10 tests incl. snapshot JSON; replay hash parity; file-backed |
| `packages/web` (`redspine_web`) | [packages/web/RESULTS.md](../../packages/web/RESULTS.md) | **done** — wasm 1,415,523 B; 33 VM tests; real-server Firefox smoke OK (sidebar/dashboard/library grid with rendered cover images, manual work metadata edit, work cover replace/fetch/remove/local-upload, upload/imports/approve/reject/detail with async ingest job state + auto-approve toggle, metadata sources + jobs/devices pairing + revoke) |
| `packages/egress` (`redspine_egress`) | [packages/egress/RESULTS.md](../../packages/egress/RESULTS.md) | **done (Linux x86-64)** — 3/3 tests + 26/26 live TLS checks (local mock + public); Android ABI pending |
| `packages/metadata` (`redspine_metadata`) | [packages/metadata/RESULTS.md](../../packages/metadata/RESULTS.md) | **done (OpenLibrary)** — 3/3 tests + 11/11 live lookup checks via `/api/v1/metadata/lookup` |
| `packages/android` (`redspine_android`) | [packages/android/RESULTS.md](../../packages/android/RESULTS.md) | **wired + emulator-verified** — 29 core tests; APK 5,595,636 B; 57/57 base + 82/82 EPUB/annotations/bookmarks/contents/search + 37/37 PDF + 41/41 HTTPS/TLS/Keystore runtime checks (pairing, catalog, EPUB + PDF readers, bookmarks, dwell-gated sync, resume, outbox, HTTPS + Keystore-encrypted token; soft-IME polish pending) |

Full M2 summary and verified numbers: [M2-product.md](M2-product.md); one-shot check script: `bash scripts/verify-m2.sh` (PASS=20 FAIL=0).

M3 ingest pipeline: [M3-ingest.md](M3-ingest.md) — **57/57** live ingest checks; sync suite uses a real uploaded EPUB. M4 reading/Android reader: [M4-reader.md](M4-reader.md) — **63/63** sync checks, Android reader runtime **47/47**, base runtime **56/56**. M5 metadata/jobs + admin extension: [M5-library.md](M5-library.md) — server **15/15** tests, Web VM **30/30**, offline gate **17/17** (`PASS=17 FAIL=0` in `scripts/verify-m2.sh` with public/Android skipped). M6 EPUB bookmarks: [M6-bookmarks.md](M6-bookmarks.md) — Android core **29/29**, EPUB runtime **82/82**, PDF runtime **37/37**. M7 Web admin UI refresh: [M7-web-admin-ui.md](M7-web-admin-ui.md) — sidebar/dashboard/cover grid inspired by Grimmory + BookOrbit, Web VM **30/30**, real Firefox smoke OK. M8 cover images: [M8-covers.md](M8-covers.md) — migration 10, allowlisted fetch + content-addressed store + ETag/304 serve, Web DOM cover layer renders real images in Library/Dashboard, offline gate **17/17**. M9 cover management + embedded covers + retry jobs: [M9-cover-management.md](M9-cover-management.md) — replace/remove/provider fetch API + Web panel, EPUB/PDF embedded cover extraction on import, bounded 3-attempt cover.fetch backoff, server **16/16**, Web VM **31/31**, live ingest **70/70**, offline gate **17/17**. M10 background ingest: [M10-background-ingest.md](M10-background-ingest.md) — async upload complete + durable `ingest.analyze` queue + 500 ms worker ticker, conservative EPUB auto-approve, Web auto-approve toggle/awaiting polling/import job state, server **17/17**, Web VM **32/32**, live ingest **78/78**, offline gate **17/17**. M11 local cover upload: [M11-cover-upload.md](M11-cover-upload.md) — raw PNG/JPEG/WebP upload endpoint with CSRF/size/magic validation, Web Cover image picker + Upload cover file action with refreshed preview, server **17/17**, Web VM **32/32**, live ingest **83/83**, live sync **63/63**, offline gate **17/17**. M12 manual work metadata edit: [M12-work-metadata-edit.md](M12-work-metadata-edit.md) — work-detail title/subtitle/authors form via PATCH with validation, metadata refresh, VM **33/33**, real-browser smoke OK, preview seed async poll fix, offline gate **17/17**.
