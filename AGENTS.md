# AGENTS.md — Redspine engineering guide

Redspine is a Blood-first self-hosted library of record and native Android reader.

## Read first

1. [`docs/agents/blood-reference.md`](docs/agents/blood-reference.md) — pinned Blood toolchain, latest release/upgrade status, skill state, commands and language traps.
2. [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md) — architecture, verification numbers, repository layout and full design/research index.
3. [`docs/design/09-shared-client-parity.md`](docs/design/09-shared-client-parity.md) — Web/Android parity architecture and completed Phases 1–5.
4. Relevant design docs under `docs/design/` and research notes under `docs/research/` (latest daily note: `15-blood-ecosystem-2026-12-27.md`).

## Current state (2026-12-27)

- Blood is pinned to **0.0.25** in `.blood-version`/`workspace.blood` (upgraded 2026-12-27, M41); release **v0.0.25** is a patch over v0.0.24 with no new breaking changes (do not bump casually).
- One root Blood workspace; shared client UI/model lives in `packages/client` (`redspine_client`), Web host in `packages/web`, server in `packages/server`, Android app/core in `packages/android`.
- Shared-client parity **Phases 1–5 are complete and verified** (2026-12-27): root workspace + `packages/client`, shared client screens are the Android app main shell (Home/Library/Imports/Activity/Devices/Options) with one skeleton on Web and app; platform detection (`.Web`/`.AndroidApp`) adapts Read/Continue handoff, Unpair and the Android Options panel; bearer device session/outbox, external cover slot lifecycle, server bearer routes and release `update.json` work. Phase 4 added native document/cover picking with chunked upload progress/Cancel, MediaStore Downloads save, share chooser and full management-action audit; Phase 5 removed the superseded native Catalog/Reading/Settings UI and updated the older emulator E2E scripts for the shared shell.
- Android keeps native pairing (when unpaired), EPUB/PDF reader, reading-progress outbox/sync and platform bridges; the tiny Java `RedspineActivity` host bridge (`classes.dex`, no UI) forwards Activity picker results, MediaStore download saves and share chooser actions. Shared management screens are online-only by product decision.
- Design 10 dark phone-first UI **Phases A–D are complete and verified** (2026-12-27, M39/M40): shared `theme.blood` tokens/contrast tests, dark host CSS, five-tab phone shell + More sheet, Android JNI `WindowInsets`, 44pt phone controls, shared `icons.blood` stroke icons + Web stroke/tri painter (A); notice queue/Undo rail + timer, shared overlay sheets (delete/revoke/filter/work actions/quick actions/More), shared empty states/copy pass (B); work-detail tabs/sticky action bar, phone filter sheet + sidebar expand, catalog quick-actions sheet, motion fade/reduced-motion paths, dashboard readouts/activity bars (C); extended Web/Android QA evidence and model tests (D). Client **61/61**, Android core **45/45**, emulator UX **90/90**, real Web smoke + phone shots OK, APK versionCode **1086**; light/paper themes and command palette remain out of scope. The compiler/toolchain and vendored Android host are upgraded to Blood **v0.0.25** with root/nested locks and ownership clone fixes (M41; Web real smoke OK, emulator UX **90/90**, Android core **45/45**, client **61/61**, server **23/23**, APK versionCode **1087**).
- Recent docs/evidence refresh, measurements M37/M38, and research notes 13/14 (other agents may be editing docs 10/14) should be preserved; check `git status` before editing and never overwrite unrelated uncommitted work.

## Build and verify

- Load the `blood` skill before editing any `.blood` file. Use the pinned toolchain (see `docs/agents/blood-reference.md`); on this machine `/home/luis/.blood/bin/blood`.
- `blood check` at the repo root checks the whole workspace.
- Client model tests: `cd packages/client && blood test src/model_tests.blood --engine vm`.
- Android core tests: `BLOOD_BIN=/home/luis/.blood/bin/blood bash packages/android/run-tests.sh`.
- Web wasm: `cd packages/web && blood build redspine_web.web --target wasm32-unknown-unknown --emit cdylib -o web/surface.wasm`.
- Android APK: `cd packages/android && ./build-apk.sh` (needs Android SDK/NDK/JDK env; see DEVELOPMENT.md).
- Full offline gate (with Android): `REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 bash scripts/verify-m2.sh` (env vars per DEVELOPMENT.md).
- Emulator UX/reader suites live under `packages/android/scripts/` and need a headless AVD; full gate does not run them.

## Working rules

- Keep changes minimal and consistent with surrounding Blood code; use direct edits, not generated patch scripts.
- Preserve existing user/other-agent changes; never overwrite unrelated docs or evidence.
- Update the relevant design/research/agent doc when a decision, release, or workflow changes; keep `docs/DEVELOPMENT.md` and `docs/agents/blood-reference.md` current.
- Do not claim done without checks: run the focused tests/build and report failures; regenerate Android evidence/artifacts only when verified.
