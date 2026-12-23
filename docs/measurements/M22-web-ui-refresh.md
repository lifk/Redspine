# M22 — Modern responsive Web admin visual refresh

**Date:** 2026-12-23  
**Scope:** production-oriented visual and interaction refresh of the Blood Web admin across the static shell/CSS (`index.html`, `admin.css`), host JS polish (`host.js`), and the Blood-rendered UI (`web.blood`), followed by four Antigravity / Gemini Helium visual-review rounds until PASS. API, host bridge, accessibility mirror and smoke contracts stay intact.  
**Status:** verified: Web VM tests **39/39**, real-browser Firefox smoke `WEB REAL SMOKE OK` (public + offline fixture runs), offline gate **20/20**, full gate **23/23**, Antigravity visual review final verdict **PASS** (conversation `30af1bf2-77c8-4f1e-a9a1-c6ebcb4acc15`). Wasm **1,493,116 B**, SHA-256 `9186fd62d0aae5efd3079611fff37eea31248374e6ea63f6d7a55feb6f9d357b`.

## Final design

### 1. Shell and design system (`packages/web/web/index.html`, `admin.css`)
- Unified cool-navy palette (canvas `#0c1019`, slate surfaces, crimson primary actions, gold focus/accents) with system/offline fonts only; no external fonts, images or CDNs.
- Slim status-only header with emerald `Connected` dot, amber while connecting and red for errors (`#status[data-state]`).
- Contextual compact file toolbar shown only on Imports (book file) and Work details (cover image): visible field label, cool-slate `Choose file` / `Choose image` button, single filename line, format/size hint and explicit “then click Upload file / Upload cover file” wording. Native duplicate “No file selected” text is hidden; native inputs remain accessible and clear after successful uploads.
- `#surface` uses `clamp(760px, calc(100dvh - 64px), 1060px)` with `data-height="auto"`, soft top/bottom fade cues inside scrollable views, subtle cover framing and border around `#covers img`, offscreen-until-focused skip link, visible `:focus-visible` rings, forced-colors and reduced-motion fallbacks.
- Preserved all existing DOM IDs, labels, ARIA attributes, host bridge hooks, smoke-selected labels/text (except intentional copy improvements covered by updated smoke assertions) and the pre-served `@layer blood-ui-host` mirror rules.

### 2. Host-side interaction polish (`packages/web/web/host.js`)
- Screen metadata sync (`body[data-screen]`, `data-authenticated`, document title such as `Library · Redspine Admin`, `aria-current="page"` on active nav buttons, `redspine:screenchange` event), with text-based fallback detection for all screens.
- Cover image lifecycle (`redspine-cover` class, loading/loaded/error states, CSP-safe inline SVG fallback), skip-link focus handling, drag/drop assignment for `#upload-bar`, online/offline state and public `window.RedspineAdmin` API.
- File inputs reset and clear their filename labels after successful upload/cover upload. Preserved the wasm bridge, polling/delivery, upload/cover hooks, accessibility mirror and `window.__redspineFetchLog`; no fetch wrapping or dependencies.

### 3. Blood-rendered UI (`packages/web/src/web.blood`, `model.blood`, rebuilt `surface.wasm`)
- **Auth:** centered crimson rounded-square `R` + Redspine lockup with centered tagline; responsive setup/login cards. Password fields are masked with bullets (`mask_secret` / `secret_edit`); setup/login/re-login work through the existing input bridge. Login copy reads “Sign in to your Redspine library”.
- **Shell:** cool-navy sidebar with brand block, section label, full-width nav pills and compact user card (no repeated library/server line); contextual topbar title/subtitle/divider.
- **Dashboard:** hero panel, four colored-dot stat cards with reconciled unread count, action bar, Continue reading card using the book's real cover artwork when available (dedicated external slots 61–63) and a deterministic monogram fallback, progress bar, `1 annotation` pluralization and `Resume reading`; Recently added dense 2-column grid capped at 2 cards below 1100 px so there is no cut-off row.
- **Library:** search toolbar, reconciled inline overview counts (`N reading · N finished · N unread`), `Continue reading`/`Resume` banner, Add book panel with labeled metadata lookup (`Title or query`, `Author (optional)`), candidate cards with initial tiles and humanized provider names (`Open Library`, `Google Books`, `Built-in lookup`), responsive 3/2/1-column book cards with deterministic cover gradients, brightened `View details` actions and a clean empty state.
- **Imports:** upload panel with pill-style Auto-approve toggle + status dot, Staged imports list first with semantic state pills (`Needs review`, `Approved`, `Duplicate`, `Rejected`), collapsed Import review panel until an import is selected, IRC acquisition below with `Open staged import`, and import detail with cleaned identifiers and humanized job state.
- **Jobs:** each row has humanized kind (`Metadata enrichment`, `Import analysis`, `Cover fetch`, `IRC acquisition`), semantic Completed/Failed/Queued pill, target book/file and UTC updated timestamp from resolved payload IDs, with attempt count only when retried/running; raw payload/result JSON dumps removed.
- **Devices:** pairing panel, sync-log summary (`Sync position · Snapshot at · History from`, active/archived counts, archived range) with secondary Compact sync log action, readable UTC pairing/device timestamps and revoke action.
- **Work detail:** hero panel; Cover panel first with help text on top, monogram/real preview, `Apply cover URL`, provider fetch, upload and remove; Edition card with nested Add physical copy, copy editing, reading progress (`43% read · 302 of 704`) and annotations; Metadata sources with right-aligned Lock/Unlock and Accept claim actions, locked-field explanation instead of suggestions, humanized field names and claim sources; danger-toned delete zone.
- Lookup candidate selection fills Title/Authors and collapses results; external cover slots stay within the 64-slot ceiling (`1..60` cards, `61..63` continue-reading, `64` detail).

### 4. Smoke harness compatibility
- `web_smoke.py`: `click()` scrolls DOM targets into view before computing pointer coordinates; `web_real_smoke.py`: `bring_control()`/`wait_control()`/`click_label()` support indexed controls and page-scroll the surface; lookup waits for candidate text before scrolling; import/approval IDs verified from SQLite; IRC flow scrolls to the relocated panel; assertions updated only for intentional copy/state labels (humanized states, Open Library, `43% read · 302 of 704`, `Sync position`, `View details`); setup/password masking exercised end-to-end.
- Real-browser flow covers setup/login/logout/wrong password/re-login, catalog search/add/lookup, upload/import/approve/reject/duplicate, work metadata edit, copy edit/lending, metadata enrich/lock, cover remove/replace/fetch/upload, reading overview, delete, sync-log compact, pairing/revoke, IRC acquisition with mock TLS server, and jobs.

## Visual review iterations (Antigravity / Gemini Helium)
1. Initial review: **NEEDS WORK** — microscopic shrink-to-fit text, palette mismatch, global file bar, clipped canvas, raw engineering dumps, cover/catalog/CTA/badge issues.
2. Round 2: **NEEDS WORK** — improved but flagged black test cover, red Connected dot, unlabeled file bar, scroll cues, stale counts, sparse jobs rows, plain status text, setup lockup.
3. Round 3: **NEEDS WORK** — large leap; remaining P0/P1 were plaintext password on Sign in, unlabeled second lookup input, 3rd-card sliver/cover mismatch on Home, and “Blood Web admin” copy.
4. Round 4: **PASS** — all blockers resolved (masked passwords, Redspine login copy, labeled lookup + Open Library, matching cover art and clean 2-card Home, no sliver). Remaining notes are non-blocking polish (e.g., lookup CTA hierarchy, compact status-dot placement, field placeholders unsupported by current Blood field API).

## Commands and results

```sh
cd packages/web && blood check .
# ok: check
cd packages/web && BLOOD_NO_VERDICT_CACHE=1 blood test src/model_tests.blood --engine vm
# ok listed=0 picked=39 executed=39 passed=39 failed=0 skipped=0 refused=0
cd packages/web && blood build redspine_web.web --target wasm32-unknown-unknown --emit cdylib -o web/surface.wasm
# ok: built redspine_web.web -> web/surface.wasm
REDSPINE_SERVER_BIN=<server> python3 packages/web/scripts/web_real_smoke.py
# WEB REAL SMOKE OK
REDSPINE_SERVER_BIN=<server> REDSPINE_SKIP_PUBLIC=1 python3 packages/web/scripts/web_real_smoke.py
# WEB REAL SMOKE OK
REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 REDSPINE_SKIP_ANDROID=1 bash scripts/verify-m2.sh
# M2_CHECKS PASS=20 FAIL=0
bash scripts/verify-m2.sh
# M2_CHECKS PASS=23 FAIL=0
```

## Evidence

- Code: `packages/web/web/index.html`, `packages/web/web/admin.css`, `packages/web/web/host.js`, `packages/web/src/web.blood`, `packages/web/src/model.blood`, `packages/web/src/model_tests.blood`, `packages/web/web/surface.wasm`, `packages/web/scripts/web_real_smoke.py`, `packages/web/scripts/web_smoke.py`.
- Real-browser smoke screenshots refreshed under `packages/web/evidence/` (`real-setup.png`, `real-dashboard.png`, `real-catalog.png`, `real-library-cover.png`, `real-metadata-lookup.png`, `real-work-detail.png`, `real-work-detail-progress.png`, `real-metadata-sources.png`, `real-work-cover-replaced.png`, `real-imports-empty.png`, `real-import-uploaded.png`, `real-acquisition.png`, `real-devices.png`, `real-jobs.png`, `real-login-error.png`, …) and `evidence/web-real-smoke.txt`.
- Docs: `docs/measurements/M22-web-ui-refresh.md`, `docs/measurements/README.md`, `packages/web/RESULTS.md`, `docs/DEVELOPMENT.md`, `README.md`.

## Limits

- The Blood canvas scrolls inside a viewport-sized surface with top/bottom fades rather than switching to document-level natural height; dark theme only (forced-colors/reduced-motion supported).
- Current Blood field API has no placeholder property, so lookup/input fields use persistent above-field labels rather than placeholders.
- External metadata-provider candidate covers are shown as initial tiles until accepted (allowlisted local cover images only; no arbitrary external image loads under CSP).
- DOM nav drawer helper stays dormant for future DOM markup; visible navigation is still drawn inside the Blood surface.
