# M84 — Follow-up dead-code, parser and UI module cleanup

**Date:** 2027-01-02  
**Scope:** Additional simplification pass after M83: remove remaining dead server helpers, split the largest client model/UI modules, and consolidate repeated style builders.

## Changes

- **Dead server/client helpers pruned:** removed **18** unreferenced functions (≈253 lines) across `uploads`, `acquire_extract`, `acquire_protocol`, `auth_store`, `cbz`, `jobs`, `sources`, `sources_html`, `sources_js` and `tracker`, plus two client parser wrappers. Includes obsolete source fetch/text/image compatibility wrappers, path-based CBZ helpers, unused upload/error helpers and source-refresh duplicate env reader.
- **Request/path split:** split `model_parsers.blood` into `model_requests.blood` (1,378 lines: URL/query/body/path builders, sorting and filter helpers) and `model_parsers.blood` (2,391 lines: typed JSON response parsers and display helpers).
- **UI component split:** split `ui_components.blood` into `ui_styles.blood` (style builders, switch and settings-row primitives), `ui_cards.blood` (icon buttons, book cards/rows, grids/skeletons, continue cards, summary strip) and remaining `ui_components.blood` (formatters, chrome/nav, auth and forms).
- **Shared style helpers:** added five shared helpers for repeated active wash controls, clipped surface cards, raised cover frames, active check tiles and recessed cover spines, replacing 13 duplicated inline style blocks across seven UI modules.

## Metrics

- Client Blood source: **43,379 → 43,330 lines** (**-49**); UI source: **15,342 → 15,315 lines** (**-27**).
- UI modules: **14 → 16**; the largest client model file is now `model_parsers.blood` at **2,391 lines** (was 3,791), and `ui_components.blood` drops from **2,755 → 1,464 lines**.
- Server source: **-253 lines** from dead-helper removal.
- Tracked artifacts rebuilt: `surface.wasm` **4,950,887 bytes**; APK **0.2.252 / versionCode 1252** SHA-256 `ea5e935dd9b547751d31e7d4b026458b382a6364392cfd24a9a61b06551598be`.

## Verification

- `blood check`: OK; `python3 scripts/check_architecture.py`: OK.
- Client model tests: **184/184**; server tests: **100/100**.
- Full offline + Android gate `REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 bash scripts/verify-m2.sh`: **PASS=26 FAIL=0** in **104 s**, including real Web smoke and `check_agent_docs.py` (`artifacts=2`).
