# M27 — full-browser auth and Web library UX refinement

**Date:** 2026-12-24  
**Scope:** fix Enter-to-submit on login, redesign sign-in as a full-browser split layout, deepen self-hosted library UX and refine the responsive Web library after three Antigravity / Gemini Helium visual-review rounds ending **PASS**.  
**Status:** verified: server tests **22/22**, Web VM tests **46/46**, real-browser smoke `WEB REAL SMOKE OK` (including Enter-key login), full gate **23/23**, Antigravity review final verdict **PASS**.

## 1. Full-browser auth + Enter-to-submit

- `packages/web/web/host.js`: Enter in a text field now finds and activates the screen's primary submit button (`Sign in` / `Create library`) directly through the accessibility mirror, so keyboard submission works reliably across browsers; other screens keep the existing key-event path. Regression covered by the real-browser smoke (re-login after reload submits with Enter from Password).
- Login/setup/boot now render a full-viewport split layout at >=920 px: a crimson/slate brand hero (large Redspine logo, tagline, three product highlights, roadmap note) beside the auth card; narrow viewports keep the centered single-column brand lockup. Added 12 px breathing room below the login subtitle.
- The existing `#surface` shell is full-bleed 100dvh (`workspace` flex, no rounded window frame) with a bottom fade cue for scroll continuity; status header is hidden and Refresh moved out of the account card into page headers / the dashboard hero.

## 2. Deeper self-hosted library UX

- **Sidebar:** clickable library shortcuts and shelf shortcuts with active state; compact nav with line icons; Sign out alone in the account card; Refresh in the page header/dashboard hero.
- **Home:** greeting hero with Refresh, KPI strip reconciled with reading overview, separated `QUICK ACTIONS` row with a single white primary `+ Add a book` CTA, honest `Continue reading` empty state, and one full row of `Recently added` with `View all books` (no clipped row at 1440×950).
- **Library:** server-backed `WorkView` now exposes ready `formats`, `is_physical` and `read_status`; cards show real cover artwork (`object-fit: contain`, no jacket cropping), fixed-height title/author blocks, format label (`Print` / `EPUB` / `PDF` / `Catalog`) and `Finished`/`Unread` state; whole card is clickable (no chevron clutter); typographic gradient fallback (initial + title + author, 8-color palette) when no cover exists.
- **Catalog toolbar:** DOM input placeholder `Search title, author, or ISBN…` (via host mirror, styling in CSS), visible `Sort: Recent/Title/Author/Rating` cycle control, explicit `Files only: off/on` toggle, secondary Search and icon-padded primary `+ Add a book`, compact inline reading counts (`N reading · N finished · N unread`) with no extra bordered bar.
- **Work detail:** `← Back to catalog` top-left and Refresh top-right; duplicate `Add a copy`/`Details` labels removed; real cover without double frame; date/year and language names formatted; genres filtered/curated (`Genre · Genre +N`); content-sized `✓ In <library>` / `+ Add to <library>` chips with distinct active styling; copy metadata grouped with right-aligned `Edit copy`; physical `Finished`/`Unread` badge adjacent to its action; secondary `Mark as read/unread`.

## 3. Visual review

Antigravity / Gemini Helium review rounds:

1. **NEEDS WORK** — misaligned row-2 card, coverless grid, inverted toolbar CTA, split work-detail copy metadata, KPI/action pairing, low contrast.
2. **NEEDS WORK** — card grid aligned and real covers loaded; remaining P1/P2 were blank search/no toggle/sort, overlapping Add icon, shelf chip width, Home row-2 clip, terminology, login spacing, sidebar filter affordance.
3. **PASS** — all P1 issues resolved; only P2 polish remains (e.g. password reveal toggle, magnifier glyph, right-aligned sidebar counts, source cover edge on one jacket). Home `READING` caption updated to `in progress`.

## 4. Verification

- `blood check` root + `packages/web`: OK.
- Server tests **22/22**; Web VM tests **46/46**.
- Real Firefox smoke `WEB REAL SMOKE OK` in offline fixture mode (covers setup/login with Enter, cards, work detail, copies, metadata, imports, jobs, options, devices, IRC acquisition) and public-network smoke.
- Full gate `bash scripts/verify-m2.sh`: **PASS=23 FAIL=0**. Also fixed metadata lookup to validate ISBN before provider fan-out so invalid/malformed ISBN consistently returns 422 `invalid_isbn` (live metadata **11/11**).
- Evidence: refreshed `packages/web/evidence/` fixture screenshots and `web-real-smoke.txt`.

## Limits

- Blood `v.field` does not expose placeholder as a canvas property; the search placeholder is supplied through the DOM input mirror in `host.js`.
- Canvas shell still scrolls internally with a bottom fade; no document-level scrollbar.
