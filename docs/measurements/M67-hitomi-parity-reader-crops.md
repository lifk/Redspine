# M67 — Hitomi.la speed/reliability parity and reader page-crop fixes

**Date:** 2027-01-01  
**Compiler:** Blood v0.0.29 (`blood 0.0.29 (#60aab0c7, store vintage #0a10e4f8)`)  
**Scope:** Close the Hitomi.la plugin speed/reliability gap against Mihon/Tachiyomi and fix the reported reader bugs where ordinary manga pages were squeezed vertically or skipped.

## 1. Hitomi.la plugin v1.3.0 (`plugins/hitomi-la.json`, embedded template synced)

- **Feed page size 6 → 25** and concurrent gallery metadata hydration through `fetchBatch` (25 galleries per page; failed non-404 hydrations retry once).
- **Search parity:** bare terms resolve through a full validated SHA-256 B-tree data block; multiple terms resolve in parallel by tree level; namespaced terms (`female:`/`male:`/`language:`/`artist:`/…), negatives (`-term`) and intersections work; implied language is added for plain queries like Mihon; nozomi/404/416 pages return empty/error cleanly.
- **Server JS host upgrades (`sources_js.blood`, `http_client.blood`):**
  - `fetchBatch` accepts per-URL header objects (e.g. different `Range` values) and runs same-host requests concurrently over keep-alive connections (`https_get_batch_parallel_requests`, up to 8 workers).
  - new `fetchBatchBytes` returns base64 bodies through the same cache, and native `decodeU32Ids`/`decodeBTreeIds` host helpers decode big-endian gallery IDs and validate B-tree blocks (avoids VM step exhaustion on large tags).
  - per-run keep-alive connection pool for single `fetch` calls; fetch budget raised to **128 requests** and batch limit **32 URLs**; longer-lived source cache still covers galleries, B-tree nodes/data, version, nozomi and `gg.js`.
- **Pages:** preserve per-page `width`/`height`; use WebP for animated galleries and tall webtoon strips (`height > 3 × width`) while keeping AVIF for ordinary static pages.
- **Reader slicing fix:** shared `source_page_needs_slicing(width, height)` now slices only genuinely tall strips (height > 2200 **and** height/width ≥ 3). Ordinary Hitomi portrait pages such as **2203×2880** stay a single page instead of being cut into 1500 px slices.
- **Android slot constants:** `abi_reader.blood` now uses shared `READER_SLOT_BASE/WINDOW` constants (slots 40..59) for page-to-slot mapping, active zoom slot, retry filtering and page classification; removed the stale hardcoded 40..64 window and old 25-page window.
- **AVIF region fallback:** `android_platform_shim.c` falls back to sampled full-image `BitmapFactory` decode + vertical crop + downscale when `BitmapRegionDecoder` cannot decode an AVIF region (so remaining tall-strip slices never disappear).
- **Web crop rendering:** `bridge.js` applies `object-position` based on the source URL's `y`/`h` crop and the loaded image dimensions, so sliced tall pages display the requested vertical slice instead of `object-fit: cover` center-cropping a full strip.

## 2. Live benchmark and checks

Local release server (`build-server.sh --release`), fresh temp DB, real Hitomi network from the dev host, 2027-01-01. Each value is end-to-end API response time (server + upstream) on a warm local process; network variance is noted as ranges:

| Operation | Before (M66, page size 6) | After (v1.3.0, page size 25) |
|---|---:|---:|
| `popular` page 1 | 2.56 s | 2.44–3.38 s (25 items) |
| `popular` page 2 | 2.75 s | 2.15–2.60 s |
| `latest` page 1 | — | 1.82–1.90 s |
| `search` (single namespaced `female:anal`) | 7.35 s | 2.10–2.31 s |
| `search` (bare `blue`, `genre=all`) | — | 2.92–3.22 s |
| `search` (two bare terms `blue archive`, `genre=all`) | — | 4.24–4.28 s |
| `search` (negative `female:anal -male:anal`) | — | 1.65–2.25 s |
| `search` page 2 (server cache) | — | 0.030 s |
| `pages` (gallery 3438512) | 0.645 s | 0.66–1.01 s (388 pages, width/height preserved) |
| image proxy miss / hit | 0.982 s / 0.001 s | 0.88–1.12 s / 0.001 s |

Verified live: gallery `3438512` first page is `2203×2880` and remains unsliced by the shared parser; search results for `blue archive` with implied English language contain only English galleries while `genre=all` includes Chinese/Japanese results; page 2 search hits the cache in 30 ms.

## 3. Verification

- `blood check` OK; client model + jobs tests **173/173**; server **93/93** (including new `decodeU32Ids`/B-tree block validation test); egress **9/9**; Android core tests and APK build OK.
- Full offline + Android gate: `REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 bash scripts/verify-m2.sh` **PASS=26 FAIL=0** in **100 s** (root check, architecture/lint, live contract **78**, sync **86**, ingest **120**, acquire **33**, TLS **21**, backup **33**, Calibre **3**, Web real smoke OK, Android build OK, agent docs OK).
- Rebuilt artifacts: `packages/web/web/surface.wasm` **4,646,049 bytes**; `packages/android/artifacts/redspine-android-debug.apk` **0.2.218** (versionCode **1218**) SHA-256 `b1513287a366cc7f2cbb7e53b6bd6808ff6bb3fed762f02a87d761f574b641bd`.
