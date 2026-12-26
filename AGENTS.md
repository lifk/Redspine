# AGENTS.md — Redspine engineering guide

Redspine is a Blood-first self-hosted library of record and native Android reader.

## Read first

1. [`docs/agents/blood-reference.md`](docs/agents/blood-reference.md) — pinned Blood toolchain, latest release/upgrade status, skill state, commands and language traps.
2. [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md) — architecture, verification numbers, repository layout and full design/research index.
3. [`docs/design/09-shared-client-parity.md`](docs/design/09-shared-client-parity.md) — Web/Android parity architecture, completed Phases 1–2 and next Phases 3–5.
4. Relevant design docs under `docs/design/` and research notes under `docs/research/` (latest daily note: `13-blood-ecosystem-2026-12-26.md`).

## Current state (2026-12-26)

- Blood is pinned to **0.0.23** in `.blood-version`; latest release **0.0.24** is pending a dedicated migration/upgrade (do not bump casually).
- One root Blood workspace; shared client UI/model lives in `packages/client` (`redspine_client`), Web host in `packages/web`, server in `packages/server`, Android app/core in `packages/android`.
- Shared-client parity **Phases 1 and 2 are complete and verified** (2026-12-26): root workspace + `packages/client`, Android Settings → Manage library shared UI with bearer device session/outbox and external cover textures, Settings → Check for updates with release `update.json`, bearer server routes, server/emulator evidence and APK refresh. Next are Phases 3–5 in `docs/design/09-shared-client-parity.md`.
- Android keeps native pairing, EPUB/PDF reader, reading-progress outbox/sync and platform bridges; shared management screens are online-only by product decision. File upload/download and reader handoff remain Phase 4/3 work.
- Recent docs/evidence refresh (2026-12-26) and daily research note `13-blood-ecosystem-2026-12-26.md` should stay with any commit; check `git status` before editing. Preserve unrelated uncommitted work from other agents.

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
