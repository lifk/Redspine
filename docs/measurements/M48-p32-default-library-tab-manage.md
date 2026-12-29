# M48 — P3.2 default library forwarding and tab long-press manage

**Date:** 2026-12-29  
**Scope:** close the remaining P3.2 library-tab gaps: default library on new additions and a long-press manage menu.

## Changes

- **Server:** `add_work_to_library(user_id, library_id, work_id)` validates a user-owned `library` collection and inserts work membership with position/updated_at. `POST /api/v1/works`, `POST /api/v1/sources/{id}/add-to-library`, and `POST /api/v1/imports/{id}/approve` accept optional `library_id` and attach the created/reused work; unknown/foreign ids are ignored and never attach across users.
- **Client model:** `work_body_full_library`, `approve_new_body_library`, `approve_existing_body_library` and `source_add_to_library_body_library` forward `default_library_id` on manual book add, staged-import approve (new/existing work) and source add-to-library. Existing builders stay back-compatible.
- **Shared UI:** library and shelf tabs use press tracking (`on_input` Down/Move/Up/Cancel with 450 ms `cmds.after` timer, 12 pt slop, stale-token guard, haptic) so a long-press opens a manage sheet (Open, Set/Clear default, Pin/Unpin, Delete, Cancel) while a normal tap selects the tab; Back closes the sheet. Tabs show accessibly labeled nodes with the same visuals.
- **Tests/QA:** client model tests 141/141, server tests 71/71 (new work-create library ownership test plus import/source assertions), Phase 4 emulator QA 38/38 (second library + shelf fixtures, long-press library and shelf tabs, set default library, normal tab tap and All reset), refreshed evidence under `packages/android/evidence/phase4`.

## Remaining

- Optional hide/show of individual tabs and drag-reorder remain future polish; pinned-first ordering covers reorder today.
- Live AniList OAuth, external share-provider grants, TalkBack/translated overflow/RTL, hardware soak, background page transfer, launcher shortcuts and predictive Back remain tracked in design 17.
