# Scrolling, foldable layout and reader virtualization patterns

**Date:** 2026-12-25  
**Scope:** review Blood UI docs and comparable OSS reader/app practices before fixing slow scroll, the Android reader, foldable width changes and the WebView filter panel.

## Sources reviewed

### Blood v0.0.21 UI and Android host

- `blood guide ui` / Blood `docs/guide/ui.md` and `pkg/ui/README.md`: stable node keys across frames, `View.vp()` for resize-aware layout without forcing a rebuild, container-scoped `on_click`/`on_input`, and `View.list`/`VList` windowing for long lists.
- `pkg/ui/view.blood`: `View.on_input` raw input handlers (must attach to a non-`Scroll` node; container input handlers attach after a child closes), `View.list` / `open_list` (`reads_viewport`, `ListAt` window, contiguous row heights), `View.scroll`.
- `pkg/ui/slab/fenwick.blood`: `VList` (Fenwick-backed row heights, anchor-preserving scroll offset, `shown()` row window).
- `pkg/ui/step.blood`, `pkg/ui/ios/surface.blood`, `pkg/ui/android/android.blood`: `.Paint` vs `.Rebuild` pending work, `Scene.invalidate()` for mutations outside `App.on`, `Surface.step_hidden`/`show`/`frame`, and `Surface.requests` (`REQ_WANTS_FRAME` mapped to Android Choreographer).
- `pkg/ui/android/host/native_activity.c`: Android touch translation (`EV_DOWN/UP/MOVE/SCROLL/BLUR`), native fling on Choreographer, and the per-VSync `EV_TICK` callback; `blood_ui_window_display` reports `frame_rect` in **logical dp** (`width_px / scale`).

### Comparable apps and platform guidance

- Android adaptive/foldable guidance ("Make your app fold aware", `android/adaptive-apps-samples`): use live window size/state and reflow on configuration change instead of assuming a fixed phone width.
- `AnRomanianGuy/Klover-Kavita-Android`: native Kavita client with Compose, `Navigation 3` and Material 3 adaptive layouts, explicitly designed for foldable reading/postures; useful confirmation that adaptive width/relayout is a first-class reader requirement.
- Android rendering/jank guidance and Choreographer docs: frame work must fit the vsync budget (16.7 ms at 60 Hz, 8.3 ms at 120 Hz); input-driven scroll deltas should be coalesced per VSync rather than running a full native/layout/render pass for every `ACTION_MOVE` (same diagnosis as `Zeyafix/zedone#252`: synchronous JNI layout/encode per `ACTION_MOVE` breaks batching and causes jank).
- MDN "Optimizing canvas": avoid `shadowBlur` in per-frame canvas work, avoid repeated state changes and unnecessary per-frame DOM/text updates.
- `frappe/suite` canvas `touch-scroll.ts`: pointer-capture drag with `requestAnimationFrame` glide, exponential decay and a speed cutoff; comparable to the WebView momentum model.
- Design intent in `docs/design/04-reading-sync.md` and `docs/design/05-android-app.md`: reader reflows at current viewport width/typography; scroll mode reports visible canonical ranges and conservative dwell evidence; PDF/EPUB layouts are deterministic from layout inputs.

## What Redspine now does (pattern -> implementation)

| Concern | Pattern | Redspine change |
|---|---|---|
| WebView scroll frame cost | Paint only what changed; avoid `shadowBlur`; keep expensive work off the scroll path | `host.js` coalesces touch deltas into rAF frames; skips full `frameDigest` on touch/momentum (still checks consumption for wheel/page keys and fling edge stop); caps coarse-pointer/pixel-budget DPR; suppresses Canvas 2D shadows, screen-text mirror, cover-map refresh and shell metadata while fast-scrolling, then repaints a settled frame. `render.js` accepts a `fast` frame flag that skips soft shadows only on fast-scroll frames. |
| Fling boundaries | Stop inertia when content cannot move | Momentum frames still use the frame-digest consume check; `stopMomentum` ends cleanly and schedules one settled repaint. |
| WebView panels opened from a scrolled catalog | Remount scroll container so the action's panel is in view | `Model.toggle_organize_panel` and `Model.toggle_add_panel` bump `view_rev` when opening; the `catalog-scroll-${view_rev}` node remounts at the top so Filters/Add are visible below the toolbar. |
| Android frame loop | One layout/render per VSync; no unconditional rebuilds or disk I/O per input event | `abi.blood` no longer calls `window.invalidate()` after every event or `surface.frame()` on every `EV_MOVE`/`EV_SCROLL`. `EV_SCROLL`/`EV_MOVE` update state/paint requests only; the host's Choreographer `EV_TICK` presents once per VSync. `EV_TICK` skips status writes and full catalog scans, continuing incremental cover/image loads with small budgets and pausing cover requests during active scroll. Network/pending sync is never run from a scroll event. Outbox saves happen when dirty; status writes on scroll happen only at page boundaries. |
| Android foldable width | Read live window size; relayout with current viewport | `sync_viewport` reads `WindowHost.window_display(handle).frame_rect()` (logical dp) and sends `ViewportChanged(w,h)`. `reader_layout_viewport` / `build_reader_book_viewport` lay out at live `w x (h - chromeTop)`, clamped to safe ranges; `EV_RESIZE`/viewport changes set `want_relayout`, relayout preserves the current page/canonical start and restores the within-page relative scroll fraction. Evidence layout fingerprint now includes the live `WxH:margin`. |
| Android continuous EPUB reader | Virtualize long lists; keep scroll state visible to the app | The continuous reader no longer mounts every page from the first page to EOF. `reader_scroll_y` is app state; geometry helpers compute page heights (lines, gaps and image tiles consistently with render), the viewport clips a small window of pages around the scroll offset, and `on_input` consumes `Wheel` to update scroll/page/progress/outbox. Page changes update `reader_page` and queue position updates locally; sync waits for leave/refresh. `jump_reader_page` re-anchors the scroll offset. Images scale to available content width (not a fixed 270 dp) and full-viewport tap-to-toggle chrome is retained. |
| Why not `v.list` directly | Blood's `View.list` is the right primitive when the app owns row heights and offset | It tracks contiguous rows with a Fenwick tree and `ListAt` window, but the app still drives `VList.scroll_by`/`shown()` from input. This reader also needs app-visible scroll offset for page/progress mapping and consistent gaps/image heights, so we mirror the same window + lead/tail spacer invariants in app state rather than adding a second scroll authority. |

## Limits and follow-ups

- `reader_page` progress/evidence in continuous scroll mode remains page-granular (conservative); finer line-level visible-range sampling is still a follow-up from doc 04.
- Cover/reader image work is still synchronous on the Blood side, just budgeted and paused during scroll; moving image decode/HTTP to a background worker would remove the remaining idle-time stalls.
- Emulator verification covered live width change (`wm size 1080x2400 -> 1600x2400`, logical 411 -> 610 dp); a physical fold hinge/posture test was not available.
- Filter panel remount is deliberately simple (reset catalog scroll to top); preserving grid scroll while auto-scrolling only the filter panel would need an explicit scroll-to-node API.