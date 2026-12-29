# AGENTS.md — Redspine engineering guide

Redspine is a Blood-first self-hosted library of record and native Android reader.

## Read first

1. [`docs/agents/blood-reference.md`](docs/agents/blood-reference.md) — pinned Blood toolchain, latest release/upgrade status, skill state, commands and language traps.
2. [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md) — architecture, verification numbers, repository layout and full design/research index.
3. [`docs/design/09-shared-client-parity.md`](docs/design/09-shared-client-parity.md) — Web/Android parity architecture and completed Phases 1–5.
4. Relevant design docs under `docs/design/` — especially [`15-unified-roadmap.md`](docs/design/15-unified-roadmap.md) (current 4-pillar Done/TODO roadmap) and [`14-manga-and-light-novels.md`](docs/design/14-manga-and-light-novels.md) — plus research notes under `docs/research/` (latest daily note: `16-blood-ecosystem-2026-12-28.md`).

## Current state (2026-12-28, `e50366d`)

- Blood is pinned to **0.0.25** in `.blood-version`/`workspace.blood` (upgraded 2026-12-27, M41); release **v0.0.25** is a patch over v0.0.24 with no new breaking changes (do not bump casually; v0.0.26 is still draft on `dev`).
- One root Blood workspace; shared client UI/model lives in `packages/client` (`redspine_client`), Web host in `packages/web`, server in `packages/server`, Android app/core in `packages/android`.
- **Grimmory + OpenBooks + Mihon + LNReader pillars are live end-to-end** (see [`docs/design/15-unified-roadmap.md`](docs/design/15-unified-roadmap.md) for the exact Done/TODO status):
  - **Library & Books (Grimmory):** Works/editions/copies, physical + digital tracking, FTS5 search, covers, shelves/facets/ratings, EPUB/PDF readers, highlights/sync + compaction, Calibre importer, backup/restore, Library origin badges (`Asura`/`NovGo`/source/`Local`/`Physical`).
  - **Acquisition (OpenBooks):** Durable `acquire.irc` job, two-step search → select → DCC download → safe extract → staged import, Options UI.
  - **Manga, Webtoons & Light Novels (Mihon + LNReader):** `media_kind` + `work_chapter` model, server CBZ ingest (`ComicInfo.xml`), declarative JSON/HTML source plugins, `.agents/skills/port-source-plugin/SKILL.md`, `asura-scans` **v1.4.0** JSON API (`offset={offset}`, `is_premium` skipped) and `novgo-net` **v1.3.0** (`div.con` covers, `ajax-chapter-option`), allowlisted cached server image proxy (`/api/v1/sources/{id}/image`, max 1000 files LRU/mtime eviction), Mihon-style `SourceBrowse` cover grid + action sheet, cover persistence + HTML stripping on add-to-library, external-source Work Detail cleanup (no Request ebook / Copies tabs), compact chapter rows, online manga/webtoon **and** Light Novel text chapter reader (pure Blood), true fullscreen overlay HUD (center-tap floating top bar + bottom progress bar), pinch/double-tap-hold zoom bridge (`RedspineActivity.java` live wake + cancel → `abi.blood`, zero Java UI), scroll-driven `READER_SLOT_WINDOW = 25`, tall-strip `BitmapRegionDecoder` tiling, and async background `pthread` image fetch/decode queue (`AndroidImgQ` with 4-entry strip cache).
  - **Shared UI & Options:** Obsidian & Crimson design system (`DESIGN.md`), 4-tab phone bottom nav (`Home`/`Library`/`Explore`/`More`), Options submenus (`General & Updates`/`Sources & Plugins`/`Metadata & Requests`), in-app APK update download/install, Android repaint-after-HTTP fix (`service_client_requests` sets `changed = true`).
- **Latest verification:** `blood check` OK; client `model_tests.blood` **111/111**; Android core **53/53**; server `sources_tests.blood` **17/17**, `sources_html_tests.blood` **18/18**, `api_tests.blood` **17/17**; Web wasm build OK. (Local Android SDK/NDK/JDK live at `/home/luis/.cache/android-sdk`, NDK `29.0.14206865`, JDK `21`.)
- Recent docs/evidence refresh, measurements M37/M38, and research notes 13–16 should be preserved; check `git status` before editing and never overwrite unrelated uncommitted work.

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

- **Blood-first & OSS check before big implementations:** Keep as much of Redspine in pure Blood as possible (UI, state, parsers, layout, business logic); use tiny C/JNI/Java host bridges only where OS/Android APIs have no Blood path. Before starting any major feature or refactor, check GitHub (`topic:blood-lang`, `awesome-blood`, Blood Bank, and recent `docs/research/*` notes) for OSS Blood projects we can borrow ideas or patterns from (re-verifying against the pinned Blood version).
- **Keep docs and roadmaps current as features ship:** Whenever you finish a feature or sprint, update [`docs/design/15-unified-roadmap.md`](docs/design/15-unified-roadmap.md) (flipping items from `[TODO]` to `[DONE]` with commit/notes), [`docs/design/14-manga-and-light-novels.md`](docs/design/14-manga-and-light-novels.md) when manga/LN/plugin status changes, [`docs/design/08-roadmap.md`](docs/design/08-roadmap.md) for major milestones, and `AGENTS.md` **Current state** when test counts, versions, or architecture change. Also keep `docs/DEVELOPMENT.md` and `docs/agents/blood-reference.md` current.
- Keep changes minimal and consistent with surrounding Blood code; use direct edits, not generated patch scripts.
- Preserve existing user/other-agent changes; never overwrite unrelated docs or evidence.
- Do not claim done without checks: run the focused tests/build and report failures; regenerate Android evidence/artifacts only when verified.
