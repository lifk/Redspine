# M27 — Grimmory import, full-browser auth and Web library UX refinement

**Date:** 2026-12-24  
**Scope:** import a real Grimmory instance into Redspine, fix Enter-to-submit on login, redesign sign-in as a full-browser split layout, deepen UX research against Grimmory/BookOrbit patterns, and refine the real 146-book Web library after three Antigravity / Gemini Helium visual-review rounds ending **PASS**.  
**Status:** verified: server tests **22/22**, Web VM tests **46/46**, Grimmory importer checks **27/27**, real-browser smoke `WEB REAL SMOKE OK` (including Enter-key login), full gate **24/24**, Antigravity review final verdict **PASS**.

## 1. Grimmory importer (`scripts/grimmory_import.py`)

Read-only HTTP migration from a Grimmory (BookLore) instance into Redspine's public API, with an idempotency journal outside the source system:

```bash
python3 scripts/grimmory_import.py \
  --grimmory-url https://booklore.home.luis.quest \
  --grimmory-username "$bookloreuser" --grimmory-password "$booklorepassword" \
  --base-url http://127.0.0.1:8080 --username owner --password 'secret' \
  --journal ~/.local/state/redspine/grimmory-import.json
```

- Authenticates with `POST /api/v1/auth/login`, reads `GET /api/v1/books` and libraries; never writes to Grimmory.
- Maps title, subtitle, authors, publisher, published date, language (name/BCP-47 -> short code), page count, validated ISBN-10/13, series name/position, and genres (format tags such as `Ebooks` / `Audiobook` are excluded). Invalid ISBNs in source metadata are omitted rather than failing the work.
- Creates rich Redspine works (`POST /api/v1/works`), physical copies (`POST /api/v1/works/{id}/copies`), reads `readStatus: READ` as manual finished status (`PATCH /api/v1/works/{id}/read-status`), and maps Grimmory libraries to Redspine personal libraries (`POST /api/v1/libraries` + item assignment).
- Imports digital primary EPUB/PDF files through the real upload -> analysis -> staged import -> approve-existing pipeline (`--skip-files` turns this off), and uploads Grimmory covers (`/api/v1/media/book/{id}/cover`) when available (`--skip-covers` disables).
- `--books-json` reads a saved `/api/v1/books` snapshot for offline/reproducible runs; `--dry-run`, `--book-id`, `--limit`, `--force`, `--prune-empty-libraries` and `--insecure`/`--ca-file` are supported.
- `scripts/grimmory_test.py` (wired into `scripts/verify-m2.sh`) runs **27 checks** over ISBN validation, language/series mapping, payload mapping/filtering and URL validation.

### Live instance import (2026-12-24)

The user's `https://booklore.home.luis.quest` contained **146 books** (144 physical, 2 digital EPUB: *Jade City* and *King of the Murgos*) in libraries `Paper` (84) and `Ebooks` (62); 78 were marked read, one reading. The live import created **146 works**, **144 physical copies**, **78 finished statuses**, mapped both libraries, and uploaded **122 OpenLibrary fallback covers** (by valid ISBN) while the Grimmory API stopped responding mid-session. Exact Grimmory covers and the two EPUB files remain queued in the journal: rerunning the same command with live Grimmory access completes them idempotently (`--force` re-fetches covers).

Preview user: `http://127.0.0.1:8091/admin/` with `demo` / `redspine-demo`.

## 2. Full-browser auth + Enter-to-submit

- `packages/web/web/host.js`: Enter in a text field now finds and activates the screen's primary submit button (`Sign in` / `Create library`) directly through the accessibility mirror, so keyboard submission works reliably across browsers; other screens keep the existing key-event path. Regression covered by the real-browser smoke (re-login after reload submits with Enter from Password).
- Login/setup/boot now render a full-viewport split layout at >=920 px: a crimson/slate brand hero (large Redspine logo, tagline, three product highlights, roadmap note) beside the auth card; narrow viewports keep the centered single-column brand lockup. Added 12 px breathing room below the login subtitle.
- The existing `#surface` shell is full-bleed 100dvh (`workspace` flex, no rounded window frame) with a bottom fade cue for scroll continuity; status header is hidden and Refresh moved out of the account card into page headers / the dashboard hero.

## 3. Deeper self-hosted library UX (Grimmory / BookOrbit patterns)

Applied patterns from `docs/research/01-library-managers.md` and a live inspection of the user's Grimmory instance:

- **Sidebar:** clickable library shortcuts (`Ebooks · 62`, `Paper · 84`) and shelf shortcuts with active state; compact nav with line icons; Sign out alone in the account card; Refresh in the page header/dashboard hero.
- **Home:** greeting hero with Refresh, KPI strip reconciled with reading overview, separated `QUICK ACTIONS` row with a single white primary `+ Add a book` CTA, honest `Continue reading` empty state, and one full row of `Recently added` with `View all books` (no clipped row at 1440×950).
- **Library:** server-backed `WorkView` now exposes ready `formats`, `is_physical` and `read_status`; cards show real cover artwork (`object-fit: contain`, no jacket cropping), fixed-height title/author blocks, format label (`Print` / `EPUB` / `PDF` / `Catalog`) and `Finished`/`Unread` state; whole card is clickable (no chevron clutter); typographic gradient fallback (initial + title + author, 8-color palette) when no cover exists.
- **Catalog toolbar:** DOM input placeholder `Search title, author, or ISBN…` (via host mirror, styling in CSS), visible `Sort: Recent/Title/Author/Rating` cycle control, explicit `Files only: off/on` toggle, secondary Search and icon-padded primary `+ Add a book`, compact inline reading counts (`N reading · N finished · N unread`) with no extra bordered bar.
- **Work detail:** `← Back to catalog` top-left and Refresh top-right; duplicate `Add a copy`/`Details` labels removed; real cover without double frame; date/year and language names formatted; genres filtered/curated (`Genre · Genre +N`); content-sized `✓ In <library>` / `+ Add to <library>` chips with distinct active styling; copy metadata grouped with right-aligned `Edit copy`; physical `Finished`/`Unread` badge adjacent to its action; secondary `Mark as read/unread`.

## 4. Visual review

Antigravity / Gemini Helium conversation `8a2a1d46-cea3-4f47-a574-21a5a3c571b7`:

1. **NEEDS WORK** — misaligned row-2 card, coverless grid, inverted toolbar CTA, split work-detail copy metadata, KPI/action pairing, low contrast.
2. **NEEDS WORK** — card grid aligned and real covers loaded; remaining P1/P2 were blank search/no toggle/sort, overlapping Add icon, shelf chip width, Home row-2 clip, terminology, login spacing, sidebar filter affordance.
3. **PASS** — all P1 issues resolved; only P2 polish remains (e.g. password reveal toggle, magnifier glyph, right-aligned sidebar counts, source cover edge on one jacket). Home `READING` caption updated to `in progress`.

## 5. Verification

- `blood check` root + `packages/web`: OK.
- Server tests **22/22**; Web VM tests **46/46**; Grimmory importer **27 checks**.
- Real Firefox smoke `WEB REAL SMOKE OK` in offline fixture mode (covers setup/login with Enter, cards, work detail, copies, metadata, imports, jobs, options, devices, IRC acquisition) and public-network smoke.
- Full gate `bash scripts/verify-m2.sh`: **PASS=24 FAIL=0** (adds grimmory_import step). Also fixed metadata lookup to validate ISBN before provider fan-out so invalid/malformed ISBN consistently returns 422 `invalid_isbn` (live metadata **11/11**).
- Evidence: refreshed `packages/web/evidence/` screenshots and `web-real-smoke.txt`; real-library screenshots captured for visual review at 1440×950.

## Limits

- Grimmory API stopped responding after metadata fetch; 122 covers came from OpenLibrary fallback and the 2 EPUB downloads wait for a Grimmory restart. Rerun `scripts/grimmory_import.py` to sync exact covers/files.
- Blood `v.field` does not expose placeholder as a canvas property; the search placeholder is supplied through the DOM input mirror in `host.js`.
- Canvas shell still scrolls internally with a bottom fade; no document-level scrollbar.
