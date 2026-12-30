# M62 — Home cleanup, Explore links and Work Detail chapter action icons

**Date:** 2026-12-30  
**Scope:** follow-up UX fixes after M61: remove the Home Quick access tiles, make chapter-row actions readable, and route Explore author/series/genre taps into a clean filtered Library view.

## Home cleanup

- Removed the M61 **Quick access** section from Home (`ui_dashboard_media_shortcuts` / `ui_dashboard_media_tile` call and helpers). Home now leads with **Continue reading** directly below the greeting, followed by Collection overview, Shelves & libraries and Recently added.
- Removed the now-unused `Msg.OpenCatalogMedia`, `Model.open_catalog_media_kind`, dashboard media tile helpers and `home.quick_access` translations (English/Spanish/Arabic).
- Kept the M61 Dashboard fix that always loads the global unfiltered works feed while Library filters persist in the model for return, so Home counts and Recently added stay global.

## Work Detail chapter action icons

- Refined the shared stroke icons: `download` now has a cleaner tray/arrow geometry and `check` is taller and better centered inside its viewbox.
- Enlarged chapter row action glyphs from 16 to **20pt** on phones and **18pt** on wider layouts inside the same 40/36pt round buttons; the Chapter options sliders icon increased to 19pt phone / 17pt elsewhere.
- Downloaded chapter rows now show a **trash** affordance for the Remove action instead of reusing the download icon.

## Explore → filtered Library

- Added `OpenAuthorInLibrary`, `OpenSeriesInLibrary` and `OpenGenreInLibrary` messages and handlers; Explore series cards and author/genre buttons now use them.
- `Model.open_author_in_library` / `open_series_in_library` / `open_genre_in_library` clear search, library/shelf, competing filters, status/rating/media-kind/source/language flags, sort, grouping, page, organize panel and bulk selection, set the single requested filter (`author` / `series` / `genre`), then enter Catalog and fetch the matching works.
- Kept the existing toggle helpers for in-filter-sheet toggling.

## Files

- `packages/client/src/ui.blood` — removed Home Quick access call/helpers/message; Explore author/series/genre open-in-library messages and handlers; larger chapter row icons and trash state.
- `packages/client/src/model.blood` — added `clear_catalog_for_explore_open` and the three open-in-library model methods; removed `open_catalog_media_kind`.
- `packages/client/src/model_tests.blood` — replaced the Home quick-access test with an Explore author/series/genre clean-filter test (`model **152/152**`).
- `packages/client/src/icons.blood` — refined `download` and `check` stroke paths.
- `packages/client/src/i18n.blood` — removed `home.quick_access` in en/es/ar.
- `packages/web/web/surface.wasm` — rebuilt shared Web wasm.
- `docs/design/13-screen-catalog.md`, `docs/design/17-feature-ux-parity-roadmap.md`, `docs/DEVELOPMENT.md`, `AGENTS.md`, `docs/measurements/README.md`.
- `packages/android/evidence/phase4/`, `packages/web/evidence/` — refreshed verified device/browser evidence from the M62 QA runs.

## Verification

- `blood check`: OK.
- Client model tests: **152/152**.
- Offline gate `REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 REDSPINE_SKIP_ANDROID=1 bash scripts/verify-m2.sh`: **PASS=20 FAIL=0** (web real smoke OK).
- Full Android gate `REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 bash scripts/verify-m2.sh`: **PASS=22 FAIL=0** (Android core 56/56; APK rebuilt **0.2.165**, SHA-256 `4fadb0138f9d4071560f39f4f659e824fbe451d1fd84c854a95ae1721554e67f`). Client model **152/152** and Web wasm were also verified from a clean M62-only checkout (excluding concurrent plugin work in the shared working tree).
- Real-browser (Firefox headless, phone 390×844) captures under `/tmp/opencode/m62-review/`: Home has no "Quick access" and leads with Continue reading; Explore **Earthsea** series → Library `2 books` (The Tombs of Atuan, A Wizard of Earthsea, active filter `series Earthsea`); Explore **Ursula K. Le Guin** → Library `3 books` (third card The Left Hand of Darkness after scroll, active filter `author Ursula K. Le Guin`); Explore **Fantasy** → Library `5 books` (active filter `genre Fantasy`).
- Work Detail external-source visual captures at 390×844 / 712×900 / 1440×900 under `/tmp/opencode/work-detail-review/` confirm the larger download/check icons read clearly inside the round action buttons.
- Phase 4 emulator runtime QA `packages/android/scripts/phase4_runtime_test.py`: **137/137** checks on **0.2.165** (crash log empty), including refreshed Home/Library/Arabic/Work Detail screenshots in `packages/android/evidence/phase4/`.
- Clean Web real smoke with the M62-only wasm: **WEB REAL SMOKE OK** (evidence refreshed under `packages/web/evidence/`).
