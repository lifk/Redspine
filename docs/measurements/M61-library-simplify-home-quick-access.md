# M61 — Simplified mobile Library + Home quick access

**Date:** 2026-12-30  
**Scope:** declutter the Library top on phones and make Home lead with quick access to the four media kinds (Books, Light Novels, Manga, Webtoons).

## Library simplification

- **Phone header** now carries `Library` + real count (count-only under 368dp), a compact **Filters** pill (with active hidden-filter count) and the Grid/List toggle. The separate action-chip row (Sort, Physical, Select, Request) was removed.
- **Search row only** under the header: search field + Search icon button. Add panel hide control still appears only when the add panel is open.
- **Media-kind strip** (All / Books / Light Novels / Manga / Webtoons) stays as the single primary category row; media kind is no longer duplicated in the active-filter banner/count.
- **Library/shelf tab strip removed on phones**; libraries, shelves and per-library/shelf **Manage** now live in the filter sheet (Manage opens the existing manage sheet for open/default/pin/refresh override/delete; tapping a selected chip again clears it). Fold/desktop keep the tab strip and sidebar; desktop toolbar drops duplicate Files-only/Physical buttons (still in the filter panel).
- **Select** is a full-width action in the phone filter sheet (closes the sheet and enters bulk-select mode); **Request** stays in the More sheet/desktop toolbar.

## Home quick access

- Replaced the old All books / Physical / E-books quick chips with a **Quick access** section directly below the greeting: **Books, Light Novels, Manga, Webtoons** tiles with editorial `media_art`, real per-kind counts, 2×2 on phone and 4-across on fold/desktop.
- Tiles call `Msg.OpenCatalogMedia` → `Model.open_catalog_media_kind(kind)`: clears search and filters, sets `media_kind_filter`, enables series grouping for manga/webtoons/light novels, and opens a clean Library view for that kind.
- Dashboard now always fetches the global unfiltered works list (Library's filters stay stored in the model and are re-applied when returning), so Quick access counts and Recently added stay accurate after filtering Library.

## Files

- `packages/client/src/ui.blood` — Home media tiles/shortcuts, simplified phone Library header/toolbar, media/shelf filter-sheet changes, active-filter tweaks.
- `packages/client/src/model.blood` — `open_catalog_media_kind`, Dashboard works path stays unfiltered while Library filters persist for return, `active_filter_count`/`has_active_filters` exclude media kind, `toggle_bulk_select_mode` closes filter sheet, `open_library_manage_from_filters`.
- `packages/client/src/model_tests.blood` — new Home quick-access + Dashboard unfiltered-works regressions (model **152/152**).
- `packages/client/src/i18n.blood` — `home.quick_access` in English/Spanish/Arabic.
- `packages/android/scripts/phase4_runtime_test.py` — library QA adapted to the filter-sheet library/shelf Manage flow and chip select/deselect (8 checks preserved).
- `packages/web/web/surface.wasm`, `docs/design/13-screen-catalog.md`.

## Verification

- `blood check`: OK.
- Client model tests: **152/152**.
- Server tests: **77/77**; sync-store **11/11**; egress **4/4**; metadata **8/8**.
- Offline gate `REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 REDSPINE_SKIP_ANDROID=1 bash scripts/verify-m2.sh`: **PASS=20 FAIL=0** (web real smoke OK).
- Full Android gate `REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 bash scripts/verify-m2.sh`: **PASS=22 FAIL=0** (Android core **56/56**, APK rebuilt **0.2.164**, SHA-256 `fc2f405d69302e47fa9bf63bf8d955034c6beceef4adc12ca21322a2dde244af`).
- Visual captures at 390×844, 344×882, 712×900 and 1440×900: phone/fold/desktop Home Quick access + simplified Library + phone Filters sheet + Manga tile → filtered Library under `/tmp/opencode/home-library-review/`.
- Phase 4 emulator runtime QA: **137/137** checks on **0.2.164** (APK SHA prefix `fc2f405d69302e47`, crash log empty); library checks adapted to the filter-sheet Manage flow and chip select/deselect (net +1 check).
