# M30 — Web UX peer review and refinement

**Date:** 2026-12-24  
**Scope:** full visual and interaction review of the Blood Web admin against two leading self-hosted library managers, covering navigation/chrome, dashboard, library toolbar, cover grid, filters, work detail, secondary screens, iconography, palette and responsive behavior.  
**Status:** verified: Web VM tests **46/46**, real-browser smoke `WEB REAL SMOKE OK`, full gate **23/23**; refreshed public-fixture screenshots in `packages/web/evidence/real-*.png`.

## Peer-review takeaways

- **Strengths to keep:** Redspine's warm editorial identity, serif titles, cover-first cards, single clear cream primary action, honest physical/ebook copy model and calm panel hierarchy read as a product rather than a CRUD console.
- **Density:** peers fit more covers and controls above the fold (6+ columns on a 1440-wide desktop, 2 columns on small phones) and keep toolbar controls in one or two compact rows.
- **Toolbar affordance:** peers put search first, move result counts into the page heading, label primary actions with icons, and avoid orphan labels ("Search catalog") separated from their field.
- **Filters:** peers keep facet lists compact instead of stacking dozens of full-width chips in one column.
- **Work detail:** peers pair the cover/title block with an at-a-glance summary or side panel and prominent contextual actions instead of leaving the hero half empty.
- **Icons and palette:** peers use one consistent line-icon family with enough padding and no unrelated cool-blue accents in a warm theme.

## Refinements shipped

### Chrome and navigation
- Removed the duplicate Refresh from the mobile top bar; every page now exposes exactly one Refresh (the Dashboard gets it in the brand row on mobile).
- Sidebar libraries and shelves are now borderless rows matching primary navigation instead of boxed chips, with a warm active tint.
- Refresh, Search, Back to catalog, Upload file and Create pairing code buttons now use the same 1.8 px line icons as the sidebar and quick actions, with icon padding so labels never collide.
- Account avatar moved from cool blue to the warm burgundy palette; the cool ambient wash, candidate-cover frame, tagline and pairing URL colors were warmed.

### Library toolbar and cover grid
- Rebuilt the library toolbar search-first: search field + Search + primary Add a book on the first row; Filters & shelves, Files only, Sort and Grid/List on the second row.
- The book count moved next to the "Library" title as a badge. On compact screens the toolbar collapses to search, primary Add a book + view toggle, then compact filter/sort chips.
- Denser responsive grid: 7/6/5/4/3/2 columns at 1700/1400/1160/980/640/355 px, including a true 2-column layout at 360 px.
- Book cards gained a subtle hover border and keep the existing cover mat and status row.

### Filters and work detail
- Filters & shelves now highlights while open, gained an explicit Close button, and lays Genres, Authors and Series out in responsive 2/3-column grids instead of single-column stacks.
- Rating and Sort rows split on compact widths so nothing overflows at 360 px; Delete actions are muted until hover.
- Work detail heroes now include an "At a glance" side card on desktop with reading status, editions/copies/ebook file counts and ISBN. Back to catalog and Refresh use icon buttons.

### Empty states
- Staged imports, paired devices and background jobs use centered empty-state copy under the shelf-spines motif for consistent alignment.

## Verification

- `blood check` root and `packages/web`: OK.
- Web VM tests: **46/46**.
- Real-browser smoke: `WEB REAL SMOKE OK` (desktop flow plus refreshed public-fixture screenshots).
- Headless Firefox visual checks at 1440×1000, 500×850 and 360×800: toolbar and filter chips fit without overflow, 2-column cover grid holds at 360 px, Dashboard Refresh stays reachable on mobile.
- Full gate `bash scripts/verify-m2.sh`: **PASS=23 FAIL=0**.

## Remaining opportunities (not in this pass)

- No global search / command palette, table view, sidebar collapse or mobile bottom navigation.
- Grid cards do not expose hover quick actions or reading-progress bars.
- Work detail remains a single vertical scroll rather than tabs; the Web admin has no built-in reader, so there is no Read CTA.
- Book requests and provider settings could be split into subsections as they grow.
