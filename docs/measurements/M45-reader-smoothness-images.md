# M45 — Manga reader scroll/zoom smoothness and image pipeline

**Date:** 2026-12-29  
**Scope:** Android shared chapter reader vertical scrolling, pinch/double-tap zoom, and async image loading.

## Improvements

- **Vertical reader virtualization:** the vertical chapter reader now realizes only the pages within `READER_FETCH_RADIUS` (3) of the current page and replaces off-window pages with exact-height spacers instead of instantiating every page in the chapter. Long chapters no longer lay out hundreds of page/image/placeholder nodes per frame.
- **Scroll metrics cache:** Android host page-height and prefix-top metrics are cached per chapter/zoom/viewport and updated on change; scroll events find the current page with a binary search rather than recomputing every page height twice per event.
- **Zoom position preservation:** when zoom changes, the tracked scroll offset is rescaled and the scene scroll container is moved by the same delta via `Scene.input` wheel input before the zoom frame is drawn, keeping the reading position and preventing jumps into empty virtualized regions.
- **Double-tap robustness:** double-tap zoom now requires a clean first tap (no drag/fling), tighter timing/distance thresholds (220 ms / 20 dp), and waits for the second touch to resolve. An immediate second-touch movement is treated as a scroll instead of zoom; a deliberate 80–350 ms hold followed by drag keeps double-tap-hold zoom. Drag zoom sensitivity was reduced to 1.0x.
- **Image loading pipeline:** HTTP(S) connections are now reusable (no `disconnect()` after successful stream close), custom CA `SSLSocketFactory` instances are cached per CA file (preserving TLS session/connection reuse), four image workers run in parallel, stale jobs skip decode after fetch, the strip cache is 6 entries, vertical prefetch is 4 ahead / 2 behind, and loaded images inside the 25-page reader slot window are retained rather than cleared when they leave the fetch radius.

## Verification (2026-12-29)

| Check | Result |
|---|---|
| Root `blood check` | **ok** |
| Client model tests | **121/121** |
| Android core tests | **56/56** |
| Offline gate | **PASS=20 FAIL=0** |
| Android arm64 cdylib + debug APK | **ok** |
| Emulator `redspine35x` | 24-page CBZ reader scrolled to page 9/24 with images loaded; pinch 100% → ~200% → 100% kept content visible and anchored (no blank spacer), double-tap toggle and hold-drag zoom worked, tap-then-immediate-swipe stayed at 100% with no accidental zoom, double-tap reset returned to 100% |
