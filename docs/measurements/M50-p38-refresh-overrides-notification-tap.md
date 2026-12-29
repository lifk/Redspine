# M50 — P3.8 per-work/per-library refresh overrides and notification tap-through

**Date:** 2026-12-29  
**Scope:** close the P3.8 overrides and notification tap-through gaps and complete Phase 3.

## Changes

- **Server schedule overrides:** refresh overrides persist in `app_setting` keys (`refresh_override_<scope>_<id>`) with `PUT /api/v1/works/{id}/refresh-override` and `PUT /api/v1/libraries/{id}/refresh-override` (`{"interval_s": 0|900..604800}`, CSRF-protected, ownership/404 checks, 422 validation). `GET /api/v1/works/{id}` and library list items expose `refresh_interval_s`. Effective interval resolution is work override → smallest positive containing-library override → global interval; smart-skip refresh uses it per link, the due scheduler caps global cadence with the smallest override, and `/api/v1/options` exposes `refresh_override_min_interval_s` so the Android JobScheduler job also wakes on shorter overrides.
- **Shared UI/model:** Work Detail chapters panel has a per-work refresh override field + Save with validation/status; the library tab manage sheet has a per-library override field + Save; model paths/bodies/handlers/notices update local facets and work detail without a reload.
- **Android notifications:** `RedspineActivity` handles `onNewIntent` (removing the duplicate override) so taps while the activity is warm deliver the target; PendingIntents use a deterministic target-derived request code, guaranteeing distinct targets do not overwrite each other. Foreground new-chapter notifications route to the first unread update's `work/<id>` (fallback `updates`); download notifications route to Options → Downloads & storage (`storage`), with baseline detection so pre-existing downloads on cold launch do not post a spurious notification. `onCreate`/`onNewIntent` capture targets and the shared ABI routes `work/<id>`, `updates`, `history`, and `storage`.
- **Tests/QA:** server tests **72/72** (new per-work/per-library override validation, ownership, persistence, precedence and clearing test); client model tests **143/143** (override parsing, paths, bodies, save/response handlers and work detail field); Android core **56/56**; offline gate **PASS=20 FAIL=0** (web real smoke OK); Phase 4 emulator QA **51/51** checks, adding API override checks, library manage sheet override load/save, notification shade tap-through from a background JobScheduler notification to Work Detail via `onNewIntent`, and Work Detail override display. Evidence refreshed under `packages/android/evidence/phase4` (including `shots/04b-notification-work.png`).

## Remaining

- Remaining Phase 1–4 caveats tracked in design 17 are external/manual: live AniList OAuth/device QA, external DocumentsProvider share grants, full TalkBack audit + RTL/translated overflow screenshots, hardware soak/rotation/process-death matrix, true background page transfer, launcher shortcuts and predictive Back.
