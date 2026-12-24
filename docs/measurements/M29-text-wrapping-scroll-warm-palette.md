# M29 — Text wrapping review, mobile scroll/blink fix, warm Android palette

**Date:** 2026-12-24  
**Scope:** Full UI text-wrapping pass across Web and Android, mobile touch-scroll smoothing/anti-blink in the Web host, warm (no blue) Android palette matching Web.

## 1. Text wrapping

### Web (`packages/web/src/web.blood`)
- Added scale-aware wrap helpers (`ui_para_scale`, `ui_para_inset`, `ui_para_chars`) so headings, labels, nested cards and button-adjacent text budget the correct character width instead of using one fixed 6.2 px cell for every font size. Long unbroken words are already split on grapheme boundaries by `ui_wrap_lines`.
- Mobile library toolbar stacks below 700 px: line 1 `Search catalog` + `Grid/List` + book count; line 2 `Sort`, `Files only`, `Filters` so labels no longer clip (`Filters & shelves`, `Sort: Recent` fit cleanly).
- Active filters row wraps in a padded card on compact screens with wrapped summary text and Clear filters below.
- Work detail: title, subtitle, authors, edition title/meta, copy lines, reading state, metadata current values, provider claim values/meta and annotations metadata now wrap; compact claim rows place Accept claim below the wrapped value; long work titles (e.g. *La Espada de la Verdad no 01/17 El Libro de las Sombras Contadas*) wrap cleanly at mobile widths.
- Imports list rows now use a column layout with wrapped title/summary/error/job and a full-width button on compact; import detail title/note and 53 dynamic error/success/info notices across Home/Library/Imports/Work/Devices/Jobs/Options/Login now wrap via `ui_para` instead of single-line clipping.
- Home Continue card authors/meta and device rows wrap away from their action buttons.
- Verified mobile screenshots at 500 px logical width, including long-title work detail, filter state and active-filters card.

### Android (`packages/android/core/app.blood`)
- `wrap_text` now splits long unbroken words (URLs, ISBNs, CJK runs) on grapheme boundaries; `android_chars(avail, font_pt)` computes width-aware byte budgets; `android_short` adds `…` when truncating.
- 3-column cards wrap titles dynamically from the measured column width (2 lines + `…` when clipped), cover fallback titles/author fit the cover; facet chips and reading rows ellipsize to measured widths.
- Pairing intro/steps/errors, global errors, reading empty/error/hero/entry copy, Settings version/reading notes and server/device values, and reader header author/title, error box, highlight hint/info, TOC labels, search results/hit rows, mark/highlight quotes and notes all wrap with viewport-aware budgets.
- Verified at 360 dp width (density 480): library grid, Reading empty state, Settings, Pairing and immersive/chrome reader at 360 dp wrap without clipping; core wrapping tests added (long URL break, CJK break, width budgets) → **41/41** core tests.

## 2. Mobile scrolling and blink fix (Web host)

- Root cause of jank/blink on touch: each pointer move synchronously sent an `EV_MOVE` (painted a frame) and then an `EV_SCROLL` (painted a second frame), and scrolling had no inertia.
- `packages/web/web/host.js`:
  - Touch drag deltas are accumulated and flushed once per `requestAnimationFrame`.
  - `dispatchScroll` runs the leading `EV_MOVE` step with rendering suppressed and paints only the final `EV_SCROLL` frame (one paint per presented frame, hover/focus still updated).
  - Added decaying fling momentum after release (with idle-pause guard, max speed cap, stop at scroll boundary, cancel on new touch/wheel).
  - Kept tap semantics: tap opens the card/work detail; drag does not click.
- Verified with synthetic touch on the real Firefox client: an 8-step drag moved content 144 px, momentum continued ~132 px after release, direction was correct in both directions, and a tap still navigated to work detail; no JS errors.

### Android host touch inertia

- Added decaying fling momentum to the Android host (`packages/android/host/pkg/ui/android/host/native_activity.c`): drag velocity is sampled with a 60/40 exponential filter, a fast lift within 90 ms starts a Choreographer-driven fling (max 5000 dp/s, 0.93/frame decay, stop below 40 dp/s or on new touch/cancel), so list and reader scrolling coasts naturally instead of stopping dead. Verified with an adb swipe on the 146-book library with no crash.

## 3. Warm Android palette (blue retired)

- Replaced navy chrome with the Web warm charcoal/burgundy palette: background gradient `#100e12 → #08080a`, cards `#141317`, inner fields `#0d0c10`, borders `#312c2f`, muted copy `#aea8a0`, note copy `#938c85`, fields/buttons/chips/toolbars warm neutrals; removed blue selection tint (warm rose selection), blue reader-dark background and blue fallback-cover swatch. No blue-dominant `Color.srgb` remains in `app.blood`.
- Screenshots at 411 dp (UX evidence) and 360 dp confirm the library, Reading, Settings, Pairing and reader match the Web dark warm look.

## 4. Verification

- Android core tests: **41/41** (`packages/android/run-tests.sh`).
- Android UX emulator runtime: **24/24** (`scripts/ux_runtime_test.py`), refreshed warm-theme evidence under `packages/android/evidence/ux/`.
- Web VM tests: **46/46**; host touch dragging/momentum/tap verified in Firefox.
- Full gate `bash scripts/verify-m2.sh`: **PASS=24 FAIL=0** (server contract 78, sync 84, ingest 90, acquire 31, backup 22, Calibre, Grimmory, metadata 11, Web real-browser smoke OK, Android tests/APK build).
- Evidence: `packages/web/evidence/m29-mobile-*.png`; refreshed warm-theme Android UX shots `packages/android/evidence/ux/shots/01..17` plus 360 dp shots `18-360dp-library.png`, `19-360dp-reading.png`, `20-360dp-settings.png`, `21-360dp-pairing.png`.