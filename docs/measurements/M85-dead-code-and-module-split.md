# M85 — Dead-code sweep and sub-1000-line module split

**Date:** 2027-01-02  
**Scope:** Remove all unreferenced package code, then split every production and test Blood file that exceeded 1,000 lines.

## Dead-code removal

Commit `c3ba864` removed unreferenced definitions across 48 files (**+626 / -2,977 lines**, net **-2,351**):

- Deleted four wholly unused modules: `epub/src/selection.blood`, `epub/src/tracking.blood`, `store/src/backup.blood` and `sync-engine/src/client.blood`.
- Removed unused helpers, types and constants across client, server, Android, epub, sync, egress, metadata, CLI, protocol, pdf-probe and store (including the dead client theme tokens/helpers and obsolete wrappers).
- Retained helpers exercised by tests; `blood lint --dead` now reports only test-covered definitions (plus untouched vendored packages).

## Module splits

Split 31 production files and the large test suites (51 new `*.blood` files) at top-level declaration boundaries in the same namespace:

- **Client model:** split catalog actions/detail, reader controls/session, parser work/reading, source browse/controls, request bodies, wire DTOs, response actions, helper types and workbench actions into focused modules; test suite split from 6,117 lines into 7 files.
- **Client UI:** extracted `ui_imports_screen`, `ui_devices_screen`, `ui_jobs_screen`, `ui_stats_screen`, `ui_options_screen`, `ui_screen_state`, `ui_callbacks`, `ui_work_detail_panels`, `ui_work_cover_panel`, `ui_work_catalog_sheets` and `ui_components_panels`; `ui.blood` now contains only the root draw shell and `covers_payload`.
- **Server:** split `sources` into fetch/store, `sources_api` into feed/admin, `sources_html` into parser/executor, `sources_js` into runner/host, `uploads` into upload/import flows, `acquire` into core/flow; split `api_tests` into 4 focused test files.
- **Android:** split `abi` events, `abi_net` requests, `abi_reader` page glue, core `app_state` types, `app_ui` screens and extracted six large update handlers from `app.blood`; split Android test suites.
- **CLI/metadata:** split `backup` archive helpers and metadata providers.

All **227** non-vendor package Blood files are now under 1,000 lines (maximum **989** lines, down from **6,117**). The 31 files ≥1,000 lines are gone.

## Metrics

- Package Blood source: **108,527 → 106,489 lines** (**-2,038** overall after split headers/signatures; dead-code removal net -2,351).
- Client: **43,330 → 43,545**; UI: **15,315 → 15,551** (increase is namespace headers and extracted function signatures required by splitting; no feature code added).
- Test inventory grew from 23 to **34** covered test files; `scripts/verify-m2.sh` runs all split client suites.
- Rebuilt artifacts: `surface.wasm` **5,014,782 bytes**; APK **0.2.254 / versionCode 1254** SHA-256 `c0e42bcd1bb5a320398f13e24522607e2225ec21ce67954f49aca19440ebb413`.

## Verification

- `blood check`: OK; `python3 scripts/check_architecture.py`: OK.
- Client model tests: **184/184**; server tests: **100/100**; Android core tests pass via `run-tests.sh`.
- Full offline + Android gate `REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 bash scripts/verify-m2.sh`: **PASS=26 FAIL=0** in **106 s**, including real Web smoke and `check_agent_docs.py` (`artifacts=2`).
