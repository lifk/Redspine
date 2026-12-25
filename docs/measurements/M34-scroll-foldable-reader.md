# M34 — Smooth scroll, foldable reader width and filter panel visibility

**Date:** 2026-12-25  
**Scope:** WebView and Android scrolling feel, Android immersive reader responsiveness and foldable width adaptation, WebView filters/Add panel visibility from a scrolled library.  
**Status:** verified: Web model tests **50/50**, Android core tests **42/42**, Android UX emulator runtime **24/24**, Android APK rebuild + install OK, headless Firefox canvas profiling and real-server filter probe OK, full gate **23/23**.

## Root causes found

- **WebView:** the custom canvas scroller paid a full-frame hash (`frameDigest`) on every touch/momentum step, drew expensive Canvas 2D shadows during every scroll frame, updated screen-text/shell DOM state per frame, and could allocate very large backing canvases on high-DPR foldable browsers.
- **WebView filters:** the catalog filter/Add panels are rendered inside the catalog scroll container at the top; opening them while scrolled far down mounted them above the viewport.
- **Android host/ABI:** `android_event` called `window.invalidate()` unconditionally after routing every event, forcing a full `.Rebuild`/layout/draw on every touch move and fling step, and called `surface.frame()` synchronously at the end of every event while the Choreographer `EV_TICK` also rendered. Every `EV_TICK` wrote `status.txt`, scanned cover state, and could run image/sync work; this turned each scroll frame into disk I/O + layout + render.
- **Android reader:** continuous mode mounted every page from the first page to the end of the book, so large books exploded node/layout/render cost and scroll/gesture handling stalled. Layout width/height were hard-coded to `360x520` with a fixed fingerprint, so a foldable never reflowed to its real width. Scroll offset did not advance pages/progress.
- **Android host fling/scroll:** touch drags arrive as `EV_SCROLL`; without per-VSync coalescing and without skipping per-frame side effects, the scroll path competed with rendering work.

## Changes

- **WebView host (`packages/web/web/host.js`, `render.js`):**
  - Touch/momentum scrolling no longer computes `frameDigest`; wheel and Page keys retain consume detection, and momentum still stops at content boundaries.
  - Fast-scroll path suppresses Canvas 2D shadows (`fast` frame flag), screen-text mirroring, cover-map refresh and shell metadata updates, then schedules one settled repaint after the fling ends (restoring shadows/DOM state).
  - DPR capped to 2 on coarse pointers and by a canvas pixel budget (4.5M coarse / 8M fine) so foldable/high-DPR canvases stay bounded.
  - Momentum uses an explicit active flag so fast-frame detection works inside rAF callbacks.
- **WebView model (`packages/web/src/model.blood`):** opening Filters or Add increments `view_rev`, remounting `catalog-scroll-${view_rev}` at the top; added model test (50/50).
- **Android ABI/host (`packages/android/abi.blood`):**
  - Removed per-event unconditional invalidate; `EV_MOVE`/`EV_SCROLL`/`EV_TICK` frame-only paths skip network, status writes and full catalog scans; `EV_TICK` presents once per VSync and continues incremental cover/image loads with small budgets, pausing cover loads during active scroll.
  - Status writes on scroll only at page boundaries; outbox saved when dirty; prefs saved on change. `sync_viewport` reads live logical window frame.
  - Relayout preserves canonical page and relative scroll position via `reader_scroll_fraction` / `ReaderScrollFraction`.
- **Android core (`packages/android/core/reader.blood`, `app.blood`):**
  - Dynamic `reader_layout_viewport(prefs, w, h)` and `build_reader_book_viewport`; `ReaderBook` records `layout_width`/`layout_height`; evidence fingerprint reflects live layout.
  - Continuous EPUB reader virtualized with app-owned `reader_scroll_y`, consistent page-height/placeholder geometry, `on_input` Wheel handling, visible page window with lead/tail spacers, page mapping/progress/outbox updates on scroll, and dynamic image max width.
  - Added viewport/readout fields to `status_summary` (`viewport_w/h`, `reader_layout_w/h`, `reader_scroll_y_milli`) for runtime assertions.
  - Added core test: dynamic viewport reflow line count, viewport relayout flag, scroll clamping/page mapping and reflow position restoration (42/42).

## Verification

- **Web model tests:** `blood test src/model_tests.blood --engine vm` -> `ok listed=0 picked=50 executed=50 passed=50 failed=0`.
- **Android core tests:** `packages/android/run-tests.sh` -> `executed=42 passed=42 failed=0` (includes new viewport/scroll test).
- **Android emulator (1080x2400 @ 420 dpi, 411 dp logical):**
  - `wm size 1600x2400` changed logical viewport to `610x914`; reader relayouted `layout_width=610`, `layout_height=880`, preserved within-page scroll (e.g. scroll 380.9 dp before widen -> 333.1 dp at wider layout -> 380.9 dp after restore), page count stayed 4 for `mini.epub`, no crash.
  - Swipe up/down in continuous mode updated `reader_scroll_y` and page (`page=1` -> `page=2` -> `page=1`); tapping text toggled chrome; UX runtime `24/24` passed including display panel, sepia, search, contents, PDF reader and settings version.
  - APK built and installed (`versionCode 1069`, stable debug key).
- **Headless Firefox performance (1280/700 CSS px, devicePixelRatio 2.5, canvas 1750x2038 = 3.57M px):** Canvas 2D paint time per frame median ~8 ms on settled frames (shadows enabled) vs ~5 ms on fast-scroll frames (shadows suppressed), about a 37% reduction in canvas paint time; touch scroll deltas are rAF-batched and wheel/PageDown fall-through behavior preserved.
- **WebView real-server filter probe (preview server, 146 books):** wheeled down the catalog, clicked `Filters & shelves`; `Hide filters`, Libraries/Shelves/Genres/Authors/Series facets appeared and screenshot showed the panel starting below the toolbar within the viewport (scroll remounted at top).

## Full gate

`bash scripts/verify-m2.sh` -> **PASS=23 FAIL=0** (logs: `/tmp/redspine-m2-20261225-031404`): root check, sync-store 11/11, server 22/22, egress 3/3 + TLS live 25/25, server contract 78/78, sync 84/84, ingest 90/90, acquire 31/31, backup 22 checks, Calibre OK, metadata live 11/11, Web real smoke OK, Android tests/build OK.