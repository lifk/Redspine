# M40 — Dark phone-first UI system (Phases B–D)

**Date:** 2026-12-27  
**Scope:** design 10 Phases B–D on top of M39: shared notice queue/Undo rail, shared
overlay sheets, shared empty states and copy pass, work-detail tabs and phone action bar,
phone filter sheet and quick-actions sheet, More sheet on the shared overlay, motion styles and
reduced-motion paths, dashboard readouts/activity bars, and extended Web/Android QA evidence.

## What changed

### Notices, Undo and overlays

- **`packages/client/src/model.blood`**: shared `Notice` type/constants, single visible
  `notice` + `notice_queue` (+N), timed `notice_remaining_ms` with host `NoticeTick`, and real
  Undo actions for reversible operations: shelf/library membership toggle and metadata lock
  toggle. Destructive delete/revoke use confirmation sheets instead of fake Undo. Metadata lock
  actions keep legacy `*_notice` fields set for status/API compatibility while the UI renders only
  the shared rail.
- **Announcements/queue**: notices coalesce same-kind updates, queue behind active Undo notices,
  show countdown bars for timed notices, dismiss/act on tap, and auto-expire through the shared
  `cmds.after(100ms, NoticeTick)` timer. Fixed `notice_tick_scheduled` reset so repeated ticks
  expire and advance the queue on both hosts (verified on Android).
- **`ui_overlay_sheet`**: shared phone bottom sheet / desktop centered modal with scrim, grabber,
  safe-area padding, Back/Close/scrim dismissal and fade/rise transition. Migrated delete
  confirmation, device revoke confirmation, phone filters, work Book actions, catalog card quick
  actions, and the More menu (account card, Devices, Options, Unpair/Sign out). Notice rail hides
  while a blocking overlay is open so it never covers sheet actions.
- **Shared empty states/copy**: `ui_empty_state` with icon/title/body/action applied to Imports,
  Acquisition, Devices, Jobs and Catalog/Work lists, plus no-match states with Clear search/Clear
  filters actions; viewing-mode catalog empty state offers Manage library instead of admin Add.

### Work detail, catalog and dashboard

- **Work detail tabs**: Overview / Reading / Copies / Metadata & cover, sticky phone action bar
  (Read book/Continue reading, Edit, More), fixed phone top bar (Back to library, title, More),
  edit Save/Cancel bottom bar, Metadata & cover view placeholder + Edit/Manage CTA, and Book
  actions sheet (Manage/Done, Edit book, Refresh, Delete book).
- **Filters and catalog**: phone bottom filter sheet with sticky Clear all / Show N books footer,
  `Filters (N)` active count, sidebar library/shelf expand-collapse, catalog card `Actions`
  quick-actions sheet (Open details + work-scoped library/shelf toggles with real Undo notice),
  and shared `Book actions` sheet on cards.
- **Dashboard**: 2×2 stat cards, library readout strip (formats/libraries/shelves/annotations +
  trust line), reading-activity bars from tracked progress with an empty state, and quick action
  tiles.
- **Motion/reduced motion**: sheet/notice/More/quick-actions styles use `fade_enter/fade_exit`
  and `enter_dy`; Web host passes `prefers-reduced-motion` to `openWindow`, Android passes
  `reduce_motion` from system animator scale to `.Reduced`; Android UX includes a reduced-motion
  run opening/closing the More sheet.

### Tests and QA

- **`packages/client/src/model_tests.blood`**: added notice queue ordering/expiry/coalescing and
  real shelf-Undo test, work-detail tabs/Back + revoke confirm gating test, catalog quick actions
  and shelf-toggle request test (**61/61**).
- **`packages/android/abi.blood`**: status keys for work tab, Work actions sheet, revoke confirm,
  quick actions sheet and shared notice text/kind/action/queue.
- **`packages/android/scripts/ux_runtime_test.py`**: updated for new work-detail action bar/tabs,
  Copies Download/Share, Edit/Metadata/Delete coordinates, confirm sheets, filter sheet,
  Book actions sheet, quick-actions/filter states, notice rail visibility/expiry/Undo action,
  reduced-motion run, and robust large-upload focus before Cancel (**90/90**).
- **`packages/web/scripts/web_real_smoke.py`**: updated for Reading/Copies/Metadata tabs, copy
  editing on Copies tab, delete/revoke confirmation sheets, phone filter sheet, quick-actions
  sheet, work-detail tab captures, delete confirm capture and current empty-state copy; passes
  offline/fixture path (`REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1`).

## Verification (2026-12-27)

| Check | Result |
|---|---|
| Root `blood check` | **ok** |
| Shared-client model tests | **61/61** (VM) |
| Android core tests | **45/45** |
| Web wasm build + real-browser smoke | rebuilt; **WEB REAL SMOKE OK** with `REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1` (incl. phone filter/quick-actions/work tabs/delete-confirm captures) |
| Web phone shots | **PHONE SHOTS OK** (stub 390×844 + 360×740) |
| Android emulator UX runtime | **90/90** (`UX_RUNTIME_OK checks=90 passed=90`) incl. filter sheet, work tabs, Book actions, revoke/delete confirms, notice rail/timer/Undo, reduced-motion run |
| APK | signed arm64 debug, versionCode **1086** (Blood v0.0.23), SHA-256 `5f108a3f3174c3477f40fe0fe1a56d914152c2488a6d1a77ae895d3128b09cef` |

## Evidence

- Android emulator shots: `packages/android/evidence/ux/shots/01..35` plus
  `02b-more-sheet.png`, `03b-filters-sheet.png`, `04b-work-actions.png`,
  `23b-revoke-confirm.png`; log `packages/android/evidence/ux/ux-runtime-test.txt`.
- Web real-server shots: `packages/web/evidence/real-*.png` plus phone
  `phone-real-{home,library,filters,quick-actions,more,devices,options,imports,activity,work-detail,work-detail-reading,work-detail-copies,work-detail-metadata,delete-confirm}.png`;
  logs `web-real-smoke.txt`, `web-phone-shots.txt`.
- Web stub phone shots: `phone-390x844-*.png`, `phone-360x740-library.png`.

## Known limits / follow-ups

- Dark-only shared UI; light/paper themes and the command palette remain non-goals. Native Android
  reader retains its Dark/Sepia/Light themes.
- Manual TalkBack/screen-reader announcement audit was not performed in this emulator run; Web
  and Android semantics trees/controls continue to be generated by the shared UI framework.
- `packages/web/scripts/web_smoke.py` remains the older standalone stub flow outside the active
  gate; `web_real_smoke.py` is the Web gate.
