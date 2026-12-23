# M7 — Web admin UI refresh (Grimmory / BookOrbit inspiration)

**Date:** 2026-12-23  
**Scope:** Web admin app shell, Home dashboard, Library cover grid, auth cards, field styling.  
**Status:** verified with Web VM tests and real-server Firefox smoke.

## Inspiration reviewed

- **Grimmory:** sidebar navigation layout (PR #3448), Dashboard scrollers (Continue Reading, Recently Added, Discover), grid/table book browser, metadata lookup and editable details.
- **BookOrbit:** dashboard stat cards + shelves (Continue Reading, Recently Added), book detail with cover/reading progress/metadata, clean dark surfaces and focused actions.

Borrowed: persistent sidebar, Home dashboard with stat cards and shelves, cover-card library grid, focused add flow, consistent dark field/card styling. Kept Redspine-specific Work/Edition/Copy/Asset model, metadata claims/locks, Jobs and Devices admin.

## Commands and results

```sh
cd packages/web
blood check
# ok: check
blood test src/model_tests.blood --engine vm
# ok listed=0 picked=30 executed=30 passed=30 failed=0 skipped=0 refused=0
blood build redspine_web.web --target wasm32-unknown-unknown --emit cdylib -o web/surface.wasm
# ok: built redspine_web.web -> web/surface.wasm
# from repo root:
REDSPINE_SERVER_BIN=/tmp/opencode/redspine-gate/redspine-server REDSPINE_SKIP_PUBLIC=1 python3 packages/web/scripts/web_real_smoke.py
# WEB REAL SMOKE OK
```

## Evidence

- `packages/web/RESULTS.md` UI extension section.
- Screenshots: `packages/web/evidence/real-dashboard-empty.png`, `real-catalog.png`, `real-work-detail.png`, `real-imports-empty.png`, `real-jobs.png`, `real-metadata-sources.png`.
- Wasm 1,375,569 B SHA-256 `59a51a60fc0251ff8a8f3062f2160eb4a4785e5efdcaf30fe14c53945b684912`.

## Limits

- Cover placeholders only at M7 time; superseded by [M8-covers.md](M8-covers.md).
- Desktop-first fixed sidebar; no responsive collapse.
- No dashboard widget/shelf customization, grid/table toggle, or cover-size control yet.
- Dashboard does not yet surface pending import/job counts.
