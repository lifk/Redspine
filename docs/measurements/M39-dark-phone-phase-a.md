# M39 — Dark phone-first UI system (Phase A + shared icons)

**Date:** 2026-12-27  
**Scope:** design 10 Phase A (dark tokens/theme, tokenized style helpers, dark host CSS, phone
five-tab shell + More sheet, Android JNI window insets, 44pt phone controls, phone viewport
evidence) and the Phase B shared icon system (stroke module + Web stroke/triangle painter, CSS
mask removal, nav/action-tile/More-sheet icons).

## What changed

### Theme and tokens

- **`packages/client/src/theme.blood`**: dark-only `Swatch` constants for the design 10 palette
  (`BG_CANVAS/BASE/TRAY/CARD/RAISED/HOVER/WASH/WASH_STRONG/WASH_HOVER`, hairlines, ink tiers,
  accent/hover/pressed/mark, focus, danger/success/warn, scrim), spacing/radii/touch constants and
  typography helpers, plus `to_color`, `with_alpha`, `luminance`, `contrast` and `composite`.
- **`packages/client/src/model_tests.blood`**: contrast contract test for every measured pair in
  design 10 §2.1 plus the More-sheet state/Back/navigation tests (**58/58**).
- **`packages/client/src/ui.blood`**: shared style helpers (`ui_field_style`, primary/secondary/
  action/danger/panel/card/inner/rule styles, stat cards, mobile nav, chips) now consume theme
  tokens; phone-height controls/fields use 44pt vertical sizing (`v.width() < 700`) while desktop
  keeps compact sizing. Remaining raw `ui.Color.srgb` literals are limited to the cover-fallback
  palette (content placeholders, not chrome). Auth hero gradient replaced with flat `bg_tray`;
  accent/bg washes, dividers, badges and selected chips reference tokens.
- **`packages/web/web/admin.css`** + **`index.html`**: mirrored CSS custom properties (including
  hover/wash/faint/accent-mark/warn/scrim helpers), `env(safe-area-inset-*)` body padding,
  44pt coarse-pointer file pick controls, dark `theme-color` and `color-scheme: dark`.

### Phone shell and Android insets

- **Phone shell (Web + Android shared client)**: five-tab bottom navigation
  **Home / Library / Imports / Activity / More** with icon+label cells, active wash/edge/marker,
  cleared on gallery/More toggles, and a **More** bottom sheet (account card with user/role,
  Devices, Options, Sign out). Back closes the More sheet before leaving the screen; navigation
  clears the sheet. Desktop sidebar/manage flows remain.
- **Android JNI WindowInsets**: `RedspineActivity.rpWindowInsets()` packs system-bar/cutout/IME
  insets as quarter-dp 16-bit words; `android_platform_shim.c` exports
  `redspine_android_platform_window_insets`; `abi.blood` `sync_client_insets` updates
  `client.inset_top/bottom/left/right` on viewport sync (initial 24pt top fallback before first
  callback). Shared root padding and More sheet use the live insets; status/nav bars no longer
  overlap content (emulator reports 48.75pt top inset).
- **`packages/android/scripts/ux_runtime_test.py`**: navigation updated for the five-tab/More
  sheet layout, inset and sheet-open/Back checks added, coordinate updates for 44pt controls, full
  parity flow kept green.

### Shared icon system (Phase B item 1)

- **`packages/client/src/icons.blood`**: shared stroke glyphs on a 24×24 grid (1.8pt stroke,
  round caps) rendered with `ui.canvas_static` for the required set (`home, library, imports,
  activity, devices, options, add, upload, search, refresh, back, chevron-right, chevron-down,
  close, check, alert, info, trash, edit, more, shelf, read/book, bookmark, download, external`).
- **`packages/web/web/render.js`**: Web painter for `StrokeInst` and `TriInst` planes (lines,
  quadratic/arc strokes, per-vertex triangles, clip slots, bands/overlay layers, premultiplied
  half-float ink) integrated into both WebGPU and Canvas 2D paths before text runs.
- **`admin.css`**: removed the CSS mask iconography and active-nav pseudo-marker blocks;
  shared canvas icons now render identically on Web and Android. Bottom nav, desktop sidebar,
  More sheet rows and dashboard action tiles render their icons; mask-only buttons (Refresh/Manage
  etc.) fall back to clean tokenized text controls without blank icon padding.
- **Web evidence/smoke**: `packages/web/scripts/web_phone_shots.py` captures phone screenshots
  against the stub host; `web_real_smoke.py` now also captures real-server 390×844 screenshots
  (home, 2-col library, More sheet, devices, options, imports, activity, work detail).

## Verification (2026-12-27)

| Check | Result |
|---|---|
| Root `blood check` | **ok** |
| Shared-client model tests | **58/58** (incl. contrast contract + More state/Back) |
| Android core tests | **45/45** |
| Web wasm build + real-browser smoke | rebuilt; **WEB REAL SMOKE OK** (including phone captures) |
| Web phone shots | **PHONE SHOTS OK** (390×844 setup/home/More/devices/options/library/imports/activity + 360×740 library) |
| Android emulator UX runtime | **78/78** (`UX_RUNTIME_OK checks=78 passed=78`) incl. More sheet open/Back, insets ≥16pt, full reader/parity flow |
| APK | signed arm64 debug, versionCode **1083** (Blood v0.0.23), SHA-256 `8538a20b369511148ea0b5b2d735100cdb5f0b2828a8fb112419386fcbfc109c` |

## Evidence

- Android emulator shots: `packages/android/evidence/ux/shots/01..35` plus
  `02b-more-sheet.png`; log `packages/android/evidence/ux/ux-runtime-test.txt`.
- Web real-server shots: `packages/web/evidence/real-*.png` and
  `phone-real-*.png`; logs `web-real-smoke.txt`, `web-phone-shots.txt`.
- Web stub phone shots: `packages/web/evidence/phone-390x844-*.png`,
  `phone-360x740-library.png`.

## Known limits / follow-ups

- Phase A is complete; design 10 Phases B–D remain: notice queue/Undo rail and shared notice
  renderer, shared modal/sheet migration (delete/revoke/filter/quick actions), shared empty-state
  components, work-detail tabs + sticky action bar, phone filter bottom sheet + active chips,
  motion tokens/reduced-motion verification, dashboard readouts/reading activity, copy pass and
  final QA/evidence expansion beyond Phase A phone shell captures.
- `packages/web/scripts/web_smoke.py` (older standalone stub flow) still assumes the legacy
  initial Catalog screen and is not part of the verify gate; `web_real_smoke.py` is the active
  Web browser gate.
- Legacy pre-M28 reader/pdf/tls emulator scripts beyond the shared-shell entry remain outside the
  verified UX suite (as noted in M38).
