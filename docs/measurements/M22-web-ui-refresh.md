# M22 — Modern responsive Web admin visual refresh

**Date:** 2026-12-23  
**Scope:** visual and interaction refresh of the Blood Web admin across three parallel workstreams — static shell/CSS (`index.html`, `admin.css`), host JS polish (`host.js`), and the Blood-rendered UI (`web.blood`) — while keeping the API, host bridge, accessibility mirror and smoke contracts intact.  
**Status:** verified: Web VM tests **38/38**, real-browser Firefox smoke `WEB REAL SMOKE OK`, offline gate **20/20**, full gate **23/23**. Wasm **1,496,945 B**, SHA-256 `ddc4c5171f906f0025d54a7daabc1da4f9bd7a6577ce62b203df94d8dde8166c`.

## What changed

### 1. Shell, design system and responsive CSS (`packages/web/web/index.html`, `admin.css`)
- Warm dark “reading-room” palette (espresso/charcoal surfaces, cream ink, crimson/copper accents, amber focus), layered borders/shadows, CSS custom properties, system/offline serif + sans typography (no external fonts, images or CDNs).
- New brand header with monogram, wordmark and tagline; status pill with subtle pulse; upload bar rebuilt as a two-column file panel with styled file inputs, hints and filename slots; skip link, `theme-color`, `color-scheme`, selection/scrollbar styling, forced-colors and reduced-motion fallbacks.
- Rounded elevated `#surface` container, refined `#covers img` framing and error alert styling; preserved every existing DOM ID, label, hidden/ARIA attribute, script path and the pre-served `@layer blood-ui-host` mirror rules.
- Responsive breakpoints at 760/560/380 px plus coarse-pointer touch-target sizing; long labels/hints wrap and file inputs stack without horizontal overflow.
- `#surface` keeps `data-height="820"` so the Blood virtual viewport and existing responsive layout/smoke contracts stay stable; the page scrolls on short viewports.

### 2. Host-side interaction polish (`packages/web/web/host.js`)
- Screen metadata sync (`body[data-screen]`, `data-authenticated`, `#surface[data-screen]`, document title such as `Library · Redspine Admin`, `aria-current="page"` on active mirror nav buttons, `redspine:screenchange` event).
- Optional DOM nav bridge for `[data-nav-screen]` / `[data-redspine-nav]` elements and a responsive drawer helper (toggle/scrim/Escape/outside-click/focus handling) that stays dormant until matching DOM markup is added; public `window.RedspineAdmin` API.
- Skip-link handling (`scrollIntoView` + focus move), cover image lifecycle (`redspine-cover` class, loading/loaded/error states, CSP-safe inline SVG fallback), drag/drop assignment for `#upload-bar`, online/offline body class, and safer cleanup.
- Preserved the wasm bridge, polling/delivery, upload/cover file hooks, accessibility mirror and `window.__redspineFetchLog`; no fetch wrapping and no external dependencies.

### 3. Blood-rendered UI redesign (`packages/web/src/web.blood`, `surface.wasm`)
- Rebuilt `draw(s: Model, mut v)` with private UI helpers for panels, cards, buttons, badges, progress bars, book grids, shelves, cover previews and metadata blocks.
- **Auth:** centered brand lockup and responsive gradient card for setup/login with full-width primary action and preserved Enter-key submit.
- **Shell:** wine-and-ink sidebar with brand block, section label, full-width nav pills, compact user card; contextual topbar title/subtitle/divider.
- **Dashboard:** hero panel, four colored-dot stat cards, action bar, single-column continue-reading cards with progress bars, responsive 3/2/1-column Recently added shelf grid.
- **Library:** card-style fixed search toolbar, count badge, responsive stacked search controls on narrow widths, highlighted reading-overview/continue banner, grouped Add book panel (metadata lookup vs book details), candidate cards and responsive book card grid with gradient placeholder covers.
- **Imports / Jobs / Devices:** grouped upload & IRC panels, responsive field grids, styled staging cards, import review summary/edit/actions, job cards with code-style payload/result blocks, pairing-code highlight card, sync-log summary and device cards with danger-ghost revoke.
- **Work detail:** hero panel with title/subtitle/authors/description/meta and back action; edition/copy/asset cards; reading progress bars and annotation cards; responsive metadata/copy edit grids; cover panel with preview frame beside details/URL/actions on wide screens and stacked on compact; metadata sources with nested claim cards; danger-toned delete zone.
- Choosing a lookup candidate fills Title/Authors and collapses the result list so the editable Add book form is immediately visible; all smoke-asserted text, labels, loading/error/empty states, external cover slots (`1..N` cards, `64` detail) and API behaviors are preserved.

### 4. Smoke harness compatibility (main integration)
- `web_smoke.py`: `click()` scrolls DOM targets into view before computing pointer coordinates (robust to the new shell header height).
- `web_real_smoke.py`: `bring_control()` page-scrolls the surface into the viewport; work-metadata assertion checks the updated `Work subtitle` input value; new compact cover layout keeps the preview visible while exercising Remove/Replace/Fetch/Upload; skip link uses `:focus-visible`.
- Re-ran the full real-browser flow against the real server: setup/login, catalog/search/add, upload/import/approve/reject, work detail metadata edit, copy edit/lending, metadata enrich/lock, cover remove/replace/fetch/upload, reading overview, delete, sync-log compact, pairing/revoke, IRC acquisition, and jobs all pass with fresh screenshots.

## Commands and results

```sh
cd packages/web && blood check .
# ok: check
cd packages/web && BLOOD_NO_VERDICT_CACHE=1 blood test src/model_tests.blood --engine vm
# ok listed=0 picked=38 executed=38 passed=38 failed=0 skipped=0 refused=0
cd packages/web && blood build redspine_web.web --target wasm32-unknown-unknown --emit cdylib -o web/surface.wasm
# ok: built redspine_web.web -> web/surface.wasm
REDSPINE_SERVER_BIN=<server> REDSPINE_SKIP_PUBLIC=1 python3 packages/web/scripts/web_real_smoke.py
# WEB REAL SMOKE OK
REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 REDSPINE_SKIP_ANDROID=1 bash scripts/verify-m2.sh
# M2_CHECKS PASS=20 FAIL=0
bash scripts/verify-m2.sh
# M2_CHECKS PASS=23 FAIL=0
```

## Evidence

- Code: `packages/web/web/index.html`, `packages/web/web/admin.css`, `packages/web/web/host.js`, `packages/web/src/web.blood`, `packages/web/web/surface.wasm`, `packages/web/scripts/web_smoke.py`, `packages/web/scripts/web_real_smoke.py`.
- Real-browser smoke screenshots refreshed under `packages/web/evidence/` (`real-setup.png`, `real-dashboard-empty.png`, `real-dashboard.png`, `real-catalog.png`, `real-library-cover.png`, `real-work-detail.png`, `real-work-detail-progress.png`, `real-work-metadata-edit.png`, `real-work-copy-edited.png`, `real-metadata-sources.png`, `real-work-cover-replaced.png`, `real-work-cover-uploaded.png`, `real-devices.png`, `real-sync-compacted.png`, `real-jobs.png`, `real-imports-empty.png`, …) and `evidence/web-real-smoke.txt`.
- Docs: `docs/measurements/M22-web-ui-refresh.md`, `docs/measurements/README.md`, `packages/web/RESULTS.md`, `docs/DEVELOPMENT.md`, `README.md`.

## Limits

- The Blood canvas keeps its 820 px test/logic height; narrow screens scroll the page rather than switching to a differently sized canvas.
- Optional DOM nav drawer/skip-link helpers exist for future DOM markup, but the visible navigation is still drawn inside the Blood surface.
- No light theme toggle; the design is dark-only with forced-colors/reduced-motion support.
- No new VM tests for CSS/layout (static shell and host JS are exercised by the real-browser smoke); the existing 38 model tests are unchanged.