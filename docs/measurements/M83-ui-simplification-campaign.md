# M83 — UI modularization and simplification campaign

**Date:** 2027-01-02  
**Scope:** Ten iterations reducing client/UI size, splitting oversized UI modules, and deleting dead or duplicated helpers while preserving behavior.

## Result

- Client Blood source: **43,931 → 43,379 lines** (**-552**, -1.26%) across `packages/client/src/*.blood`.
- UI source (`ui*.blood`): **15,797 → 15,342 lines** (**-455**, -2.88%).
- UI module count: **8 → 14**; largest UI module **3,997 → 3,154 lines** (`ui.blood`).
- Client test suite remains **184/184**; no server, protocol, or model behavior changes.
- Tracked artifacts rebuilt from the final source: `surface.wasm` **4,955,373 bytes**; APK **0.2.249 / versionCode 1249** SHA-256 `e730a6dacf9f7378dc5495b7941dc6e517467400c282a951eb23c88812b9d10f`.

## Iterations

| # | Commit | Change | Client total | UI total |
|---|---|---|---:|---:|
| 1 | `cdb047e` | Delete 291 lines of unreferenced legacy dashboard helpers from `ui_components.blood` (`continue_label`, `ui_action_style`, `ui_chip_style`, `ui_overview_counts`, `ui_stat_card`, `ui_dashboard_*`) | 43,931 → 43,640 | 15,797 → 15,506 |
| 2 | `eaebbfc` | Prune unreferenced action tiles, media-kind label, dead callbacks, and dead model parser/reader/offline/filter wrappers across UI/model files | 43,640 → 43,508 | 15,506 → 15,463 |
| 3 | `a12ff07` | Split the ~843-line `on()` message handler out of `ui.blood` into `ui_on.blood` (845 lines) | 43,508 → 43,510 | 15,463 → 15,465 |
| 4 | `9206516` | Split `ui_work_catalog.blood` into work-detail panels (`ui_work_catalog.blood`) and catalog toolbar/filters (`ui_catalog_browse.blood`) | 43,510 → 43,513 | 15,465 → 15,468 |
| 5 | `ec5029e` | Split `ui_sources_options.blood` into `ui_source_browse.blood` (SourceBrowse/detail/filters) and `ui_sources_options.blood` (Options hub/panels) | 43,513 → 43,516 | 15,468 → 15,471 |
| 6 | `654ed61` | Split `ui_screens.blood` into `ui_explore.blood`, `ui_home_library.blood`, and `ui_work_detail_screen.blood`; move shared `UiStyles` into `ui_components.blood` | 43,516 → 43,520 | 15,471 → 15,475 |
| 7 | `a095f8d` | Split `ui_sheets.blood` into overlay dialogs/sheets/palette/More (`ui_sheets.blood`) and library table/catalog inspector (`ui_inspector.blood`) | 43,520 → 43,524 | 15,475 → 15,479 |
| 8 | `cdcbe88` | Replace three duplicated facet filter grid functions in `ui_catalog_browse.blood` with generic `ui_facet_filter_grid` + `ui_facet_filter_msg` | 43,524 → 43,471 | 15,479 → 15,426 |
| 9 | `4b24969` | Share repeated panel, active-chip, cover-frame/spine, and hit-target styles via `ui_components.blood` helpers across six UI modules; rebuild wasm | 43,471 → 43,411 | 15,426 → 15,366 |
| 10 | `3dbbf06` | Share circular hit-wash style helper, remove two dead model wrapper functions, rebuild wasm + APK | 43,411 → 43,379 | 15,366 → 15,342 |

Refactor-only splits (iterations 3–7) traded a few wrapper lines for smaller, feature-focused modules; the campaign still removed 552 client lines overall and cut the largest UI file by 843 lines.

## Final UI module layout

`ui.blood` (draw/layout/callbacks, 3,154 lines), `ui_components.blood` (2,755), `ui_work_detail_screen.blood` (1,287), `ui_work_catalog.blood` (1,255), `ui_source_browse.blood` (992), `ui_home_library.blood` (929), `ui_on.blood` (845), `ui_reader.blood` (809), `ui_sources_options.blood` (696), `ui_sheets.blood` (645), `ui_catalog_browse.blood` (559), `ui_inspector.blood` (524), `ui_updates.blood` (491), `ui_explore.blood` (401).

## Verification

- `blood check`: OK; `python3 scripts/check_architecture.py`: OK (`pure=5 batches=9 size_budget=4000`).
- Client model tests: **184/184** on native engine.
- Full offline + Android gate `REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 bash scripts/verify-m2.sh`: **PASS=26 FAIL=0** in **94 s** (agent docs check OK, artifacts=2).
- `python3 scripts/check_agent_docs.py`: OK with rebuilt `surface.wasm` and APK committed alongside source.
