# M43 — Manga reader performance pass

**Date:** 2026-12-29  
**Compiler:** Blood v0.0.26  
**Scope:** Android shared chapter reader (CBZ / online manga-webtoon / light-novel chapter mode) frame loop, pinch/double-tap zoom bridge, async image queue and Vulkan image upload path.

## Root causes addressed

1. **Dropped pinch/double-tap ticks.** Native pinch and double-tap-hold moves posted a Choreographer frame without marking the host as wanting a frame, so `on_frame_ns` usually skipped the Blood tick. Native reader gestures now set `wants_frame` before posting (`blood_android_request_reader_frame`), track an active/idle gesture timestamp consumed by Blood, and only flip zoom/pan dirty flags when a value actually changes.
2. **Extra-frame zoom latency and gesture ticks doing background work.** `client_frame_and_requests` polled zoom/pan and stepped the UI before calling `invalidate()`, rendering the new value one frame late. Interactive gesture/scroll ticks now invalidate before stepping, skip viewport/network/status/cover bursts, and still keep the tick chain alive while scrolling, transforming, or waiting on pending requests; `covers_dirty` is set on page/window changes and non-scroll input.
3. **Redundant cover/image work every tick and over-eager prefetch.** The reader payload was re-parsed and re-enqueued on every busy tick, and the full 25-page slot window was fetched eagerly. `sync_client_covers` now caches the payload, polls decoded uploads on the fast path, and retains only active jobs (`AndroidImgQ.retain`). `covers_payload` emits a center-out priority window (radius 3 vertical, radius 2 paged) within the slot window. The async queue runs two pthread workers with a thread-safe pinned strip cache and now also handles plain-HTTP local/LAN servers through the same off-thread path.
4. **Full-image-table copy on every image change.** Every new page/slot copied the whole 100–160 MiB image table into both frames' combined vertex/pixel buffers whenever `images->generation` changed, causing large memory-bandwidth spikes during scrolling and pinch while images arrived. The renderer now keeps a separate per-frame storage pixel buffer, records per-slot generations, and uploads only image slots referenced by the visible scene when their slot generation changed. Inactive/dead pixel ranges are reclaimed by compaction instead of recopying the full table.
5. **Multiple decoded RGBA copies.** Decoded RGBA bytes copied from the worker result into a Blood `Bytes` buffer and again into the image store. `AndroidImgQ.res_rgba_detach` hands ownership to `blood_android_upload_external_owned`, which adopts the worker allocation directly into the external image slot (taking ownership on both success and failure).

## Verification (2026-12-29)

| Check | Result |
|---|---|
| Root `blood check` | **ok** |
| Client model tests | **121/121** (added center-out vertical/paged payload priority and window-bound checks) |
| Android core tests | **56/56** |
| Offline gate (`REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 REDSPINE_SKIP_ANDROID=1 bash scripts/verify-m2.sh`) | **PASS=20 FAIL=0** (server 68/68, client 121/121, metadata 8/8, egress 4/4, sync-store 11/11, live 78/86/120/33, TLS 21, backup 26, Calibre 3, web smoke OK) |
| Android arm64 cdylib + debug APK | **ok** (versionName 0.2.139 / versionCode 1139; local build, pre-existing dirty `artifacts/*` preserved) |
| Emulator `redspine35x` runtime (Android 15, 1080×2400) | 24-page CBZ uploaded through the real server, opened in the shared chapter reader; 6 fling swipes advanced to **page 6/24** with images decoded/rendered; raw multi-touch pinch reached **271%** and double-tap reset to **100%**; memory stayed stable (~159–165 MB PSS, ~60–65 MB native heap) across scroll/zoom with no crash/trap. |

## Notes

- Emulator screenshots and logs were kept outside the repository under `/tmp/opencode/manga-perf/`.
- Existing dirty `packages/android/artifacts/*` files were preserved and not included in the change.
