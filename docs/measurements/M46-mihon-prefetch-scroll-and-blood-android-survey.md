# M46 — Mihon-style prefetch, native scroll inertia, and Blood Android performance practices

**Date:** 2026-12-29  
**Scope:** Android shared manga chapter reader scrolling, fling physics, prefetch queue, image upload path; ecosystem survey of Blood Android projects.

## Mihon reference analysis

Cloned Mihon `main` under `/tmp/opencode/mihon` and read the viewer/loader paths:

- `HttpPageLoader.kt` plans **rolling chunks** from the selected page: current page alone first, then `next, prev`, then further ahead before behind, with chunk start size 1 growing to 5; on page selection it cancels downloads outside the first planned chunks so the current page gets the connection/bandwidth first.
- `WebGpuViewer.kt` `preloadPages` builds the prev/next window around the current page, **drops queued decodes outside the window**, cancels/re-requests load jobs in reading order, and starts downloads current → next → prev before decode priority. `WebGpuViewerContinuous` sizes prefetch from visible pages: `max(3, pagesBelow)` ahead and `max(2, pagesAbove)` behind.
- Legacy `WebtoonViewer` uses RecyclerView with `WebtoonLayoutManager(extraLayoutSpace = 0.75 × screen)`, `setItemViewCacheSize(4)`, and recycles holders (cancelling their page jobs). Fling is standard Android `OverScroller` spline physics; no custom damping.
- `WebtoonFrame.kt` delegates fling to RecyclerView; zoom double-tap/drag is handled separately by the frame scale detector.

## Implemented changes

- **Deeper prefetch window:** vertical reading prefetches **8 pages ahead / 4 behind** (up from 4/2) and renders the same band (13 realized page nodes around the current page), so prefetched pages are declared and can texture-upload while still offscreen rather than arriving on the page-change frame. The reader retainer window remains 25 slots, so deeper prefetch does not increase the maximum retained memory.
- **Priority image queue (native):** reader payload order now follows Mihon's chunk order: current, next, previous, then further ahead, then farther behind. Native jobs carry a payload rank; `imgq_retain` drops queued/ready work outside the window, re-ranks pending/ready/inflight jobs, and **cancels in-flight HTTP reads** whose page left the window (the existing `cancel_flag` path now aborts mid-body). Workers pop the lowest rank; while the current page is pending/inflight only that page runs (one transfer at a time, as Mihon's first chunk), then the rest of the window runs on 4 workers. Ready results are polled in rank order.
- **Stale prefetch retry fix:** Blood prunes `client_cover_tried` entries outside the current payload, so prefetched pages that leave and later return to the window are queued again instead of staying permanently blank. `sync_client_covers` now separates `covers_dirty` (payload/window changed) from `covers_pending` (async queue busy) and polls using the cached payload rather than rebuilding/parsing it every scroll frame; during scroll at most one GPU upload per frame is adopted.
- **Fling physics (Android OverScroller):** replaced the exponential velocity decay with the exact AOSP `OverScroller.SplineOverScroller` spline table, friction `0.015`, physical coefficient `g × 39.37 × 160 × 0.84` in dp (density cancels), max fling velocity `8000 dp/s` and min `50 dp/s`. Position is computed from absolute elapsed time per frame and converted to cumulative 1/16-dp deltas, removing per-frame rounding drift and early cutoff. For a 2123 dp/s fling this gives ~718 dp travel / 966 ms (old linear formula ~692 dp; at 4000 dp/s new ~2157 dp vs old ~1304 dp).
- **Touch velocity from Android history:** `ACTION_MOVE` feeds `AMotionEvent_getHistorySize` historical samples into a 100 ms least-squares velocity estimator at lift. Android batches high-rate touch samples, so ignoring history severely underestimated launch velocity. Same synthetic raw swipe on the emulator: old scroll offset ~1445 px (drag 800 + fling ~645) vs new ~2686 px (drag 800 + fling ~1886); logged launch velocity 2123 dp/s matches the ~304.8 dp / ~141 ms gesture.
- **Per-event hot path:** direct-touch scrolls now call `Scene.input(Input.Wheel{x,y,dy,dx})` anchored at the touch-down point instead of routing restore-move + scroll + clear-hover (three routes per sample), and touch-scroll events skip the unrelated `handle_client_actions` checks. Scroll tracking re-keys only when chapter/preview/view revision changes instead of allocating a key string per scroll event.
- **Virtualized reader correctness/smoothness:** `sync_reader_scroll_state` now marks the scene dirty when `reader_current_page` or `reader_window_start` changes, so the page band and live counter update every page instead of waiting for an image upload to happen to invalidate; this removes stale/blank bands during scroll and the apparent black-screen state after tap→swipe. Reader draw also no longer clones the full model per page in `reader_boundary_label(s.clone(), pi)`.
- **Image upload path (Blood Android ecosystem practices):**
  - GPU uploads and clears call `ui.WindowHost.upload_external/clear_external` directly instead of adopting/detaching a temporary `ui.Window` (`ShellCore` + render queue) per image.
  - Image-only uploads mark `window.pending.join(.Paint)` instead of invalidating into a full `.Rebuild`; model-driven page/counter changes still rebuild.
  - Reader page decode target is 1536 px max side: 25 retained `1024×1536` RGBA slots fit within the host's 160 MiB image-store budget (was 1600, where 25 full slots could exceed the cap) and matches the 1.4–1.6× screen-width target used by other Blood readers.

## Ecosystem survey

Surveyed ~85 Blood Android projects; full catalog and links are in [docs/research/18-blood-android-performance-survey-2026-12-29.md](../research/18-blood-android-performance-survey-2026-12-29.md). The immediate adopted wins above came from the official `pkg/ui/android` host/engine, Hyvel (history touch samples, no redundant layer/records), Vein/Bloodstremio/just-manga (image budgets, target decode sizes, priority prefetch), and bjpdict/Bloodread (avoiding per-page JNI copies and synchronous decode).

## Verification (2026-12-29)

| Check | Result |
|---|---|
| Root `blood check` | **ok** |
| Client model tests | **121/121** |
| Android core tests | **56/56** |
| Offline gate | **PASS=20 FAIL=0** |
| Android arm64 cdylib + debug APK | **ok** |
| Emulator `redspine35x` (24-page CBZ) | initial page fully loaded via paint-only uploads; fast swipes reached page 5–8/24 with images; end card at 24/24; scrollback to 1/24 filled and retained; double-tap zoom 175%/reset and tap-then-immediate-swipe stayed at 100%; raw swipe inertia 1445 px (old) → 2686 px (new); after full-chapter scroll with 8/4 prefetch, Native Heap ~155–159 MB / PSS ~249–253 MB |
