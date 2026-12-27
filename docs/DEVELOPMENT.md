# Development, architecture and verification

This document holds the engineering-facing material that used to live in the README: architecture and design details, Blood-specific policy, build and test commands, CI/release workflows, verification numbers, milestone status, repository layout and the design/research index. For product overview and download/usage instructions, see the [README](../README.md).

## Architecture and implementation notes

Redspine is built in **Blood** (pinned to **v0.0.25**, `.blood-version` + `workspace.blood` toolchain pin, upgraded 2026-12-27 — see [M41](measurements/M41-blood-0.0.25-upgrade.md), [research 15](research/15-blood-ecosystem-2026-12-27.md) and [research 07](research/07-blood-v0.0.19-release.md)):

- **Redspine server** — blood HTTP API + WebView host: `pkg/http`, `sql.sqlite` (pure-Blood SQLite 3 with WAL, transactions and external-content FTS5), content-addressed blobs, durable in-process jobs, auth via libsodium Argon2id FFI, OpenSSL TLS egress FFI, and an embedded **Blood Web** admin built with `pkg/ui`/`ui.web`. Runs behind Caddy/nginx; it binds loopback only.
- **Redspine Reader (Android)** — Blood app using `pkg/ui` + `ui.android` + C23/Vulkan/JNI NDK host, with a Blood-native reader for reflowable EPUB 2/3 and rasterized PDF (PDFium FFI prebuilt `chromium/8218`). Pairing, native reader and reading-progress outbox stay Android-native.
- **Shared client (Web + Android)** — `packages/client` (`redspine_client`) holds the model and UI screens; `packages/web` is the `ui.web` wasm host and the Android app's main view is the same shared shell (Phases 1–5 of [design 09](design/09-shared-client-parity.md) verified; management is online-only, native pairing/reader/sync remain Android-native, and shared-shell media actions use the tiny Android host bridge).
- **Shared Blood workspace** (one root `workspace.blood`: `packages/server`, `client`, `web`, `sync-store`, `egress`, `metadata`, `android`, plus donor spikes) shares the type system, text model and test suites.

```text
┌──────── Blood Android app (pkg/ui android + Blood reader) ────────────┐
│ Library · pairing · offline reader · outbox/sync                      │
└──────────────────────────────────┬────────────────────────────────────┘
                                   │ HTTPS /api/v1
┌──────────────────────────────────▼────────────────────────────────────┐
│ Redspine server (Blood: pkg/http · bsqlite WAL+FTS5 · content blobs)   │
│ Catalog · Metadata · Ingest · Search · Reading & Sync · Jobs · Auth    │
│ /view: Blood WebView (pkg/ui web wasm) + JSON API                  │
└───────┬────────────────────────────────────┬──────────────────────────┘
        │ HTTPS via native TLS FFI           │ planned: optional acquire worker
  metadata providers (Open Library only)  ┌──▼─────────────────────────────────┐
                                           │ IRC + DCC + extraction (in progress)│
                                           └─────────────────────────────────────┘
        reverse proxy (Caddy/nginx) terminates TLS in front of the server
```

### Product principles and current scope

1. **Adding is faster than not cataloging.** Physical/ebook add flows, upload → analysis → dedupe/enrich → staged import/auto-approve.
2. **The catalog matches reality.** Work → Edition → Copy → Asset makes physical copies, printings and ebook files first-class.
3. **Read means read.** Progress is **evidence of content actually visible in the reader**, not the furthest place reached. Reflowable EPUB uses the render-independent `epub_text_v1` code point model; PDF uses pages. `finished` is explicit.

- **Blood-first gap policy:** build in Blood → port from Rust/other → wrap an audited/necessary native library via FFI only when needed ([ADR-014](decisions.md#adr-014--gap-policy-build-in-blood--port--audited-ffi), [gap register](gap-register.md)). Current native FFI: libsodium (KDF), OpenSSL (TLS egress), PDFium (PDF rasterization on Android).
- **Security boundary:** inbound TLS terminates at Caddy/nginx; outbound TLS and password/token KDF use audited native libraries via Blood FFI; Blood's `std.crypto.Argon2` remains test/dev only ([ADR-015](decisions.md#adr-015--security-boundary-reverse-proxy-tls--native-audited-kdftls-egress)).
- **Reading truth and sync:** navigation sends only `position.update`; content visible for a dwell threshold emits `read.evidence`; evidence is append-only with unread/reset masks; per-field LWW handles annotations/reading state; sync is an append-only ops log with HLC ordering, snapshots, per-user `seq`, separate `catalog_seq`, and a `log_epoch` that survives restores.
- **UI fallback rule:** Blood `pkg/ui` web/Android primary; Rune only for a UI shell after explicit owner approval ([ADR-016](decisions.md#adr-016--blood-pkgui-first-for-web-and-android-ui-rune-only-as-gated-fallback)).
- **Reader v1 scope:** reflowable EPUB 2/3 with a text-centric style subset (paragraphs, headings, emphasis, lists, blockquotes, basic tables, images, links, TOC, in-book search, bookmarks, highlights/notes) and rasterized fixed-page PDF (zoom/pan/TOC/text search still open). Fixed-layout EPUB, CBZ/CBR, PDF annotations/TTS, TTS and dictionaries are post-v1.
- **Acquisition:** OpenBooks-style IRC search bot → DCC results → chosen file via DCC, with explicit env config, verified TLS via native FFI, DCC sender/address/port/size policy, safe extraction and staged import. The worker waits `REDSPINE_IRC_JOIN_DELAY_MS` (default 8000) after NAMES completion before sending `@search` or a result echo because IRC Highway drops channel messages sent within ~5s of JOIN (known upstream timeout-during-results_offer cause); then it presents the result picker and stages the chosen file in Imports for manual review. Redspine hosts no content.
- **Rust/Rune roles:** donor/port source and a gated UI fallback only; no baseline dependency.

### Decisions waiting on you

| # | Question | Current default |
|---|---|---|
| 1 | Final product/repo name and Android application ID | Name **Redspine** (Dec 2026); Android application ID placeholder `dev.luis.redspine` |
| 2 | Confirm reader v1 scope | Reflowable EPUB 2/3 + rasterized PDF; fixed-layout EPUB, CBZ/CBR, PDF text annotations/search/TTS and TTS post-v1 |
| 3 | Security boundary for v1 | Reverse-proxy TLS; audited native KDF + outbound TLS via FFI; Blood `std.crypto.Argon2` layer for tests/dev |
| 4 | UI fallback rule | Blood `pkg/ui`; Rune only as gated fallback after explicit approval |
| 5 | Single owner vs household UI | Data model carries `user_id`; single-owner UI first |
| 6 | IRC downloads: auto-import? | Manual staged import by default; opt-in auto-approve per format |
| 7 | Metadata provider keys | Open Library needs no key; Google Books key/Hardcover token planned |
| 8 | Existing Calibre library import? | Read-only importer is implemented (`scripts/calibre_import.py`, migration journal, EPUB/PDF assets, catalog-only fallback, covers) |

More in [product doc §8](design/01-product.md#8-open-product-questions).

---

## Status and verification

- **Design and research:** design docs 01–10, research notes 01–14, ADRs and gap register are written (latest: [research 14 — Blood UI patterns 2026-12-26](research/14-blood-ui-patterns-2026-12-26.md), [research 13 — Blood ecosystem 2026-12-26](research/13-blood-ecosystem-2026-12-26.md)).
- **M1 spikes:** `bash spikes/run-all.sh` → **PASS=20, FAIL=0, SKIP=1**; combined integration scenario `INTEGRATION_OK`; evidence in [spikes/REPORT.md](../spikes/REPORT.md) and [M1-spikes.md](measurements/M1-spikes.md).
- **Product packages:**
  - `packages/server`: file-backed bsqlite server with Argon2id auth, sessions/CSRF, pairing/Bearer devices, catalog + FTS5 search, work edit/delete, resumable uploads → EPUB/PDF analysis → staged import review/approve/reject → content-addressed asset blobs, asset HEAD/Range/ETag download, durable `/api/v1/sync/*`, derived work reading/annotations/overview APIs, work detail with editions/copies/assets, `/view` hosting, OpenLibrary lookup with SQLite cache, provider claims/locks/metadata review, durable jobs (`metadata.enrich`, `cover.fetch`, `ingest.analyze`, `acquire.irc` with retry/backoff/cancel/run and a 500 ms ticker), cover pipeline (fetch, content-addressed storage, ETag/304 serving, server-side thumbnail/large JPEG variants, replace/remove/upload, embedded EPUB/PDF extraction, bounded retries), async analysis with conservative EPUB auto-approve, physical copy add/edit (`POST /works/{id}/copies`, `PATCH /copies/{id}`), borrower tracking (`lent_to`), IRC acquisition requests (`/api/v1/acquisition/requests`, migration 12) with TLS IRC search, DCC policy/download, safe extraction and inbox staging, and sync log compaction/archive (`POST /api/v1/sync/compact`, `GET /api/v1/sync/archive`, migration 13 `sync_archive`, materialized snapshot `state_json`, 410 cursor expiry), plus personal libraries/shelves CRUD and work membership, catalog facets/filters and persisted provider rating scores (migration 15).
  - `packages/client`: `redspine_client`, the shared Blood client model + UI screens used by the Web host and the Android app (Phases 1–5 verified: platform-adapted app shell, native reader handoff, app options/prefs/update state, shared skeleton, native upload/cancel/cover/download/share actions with mobile Read/Download/Share asset actions, management-action audit status; dark phone-first tokens/icons live in `theme.blood`/`icons.blood`, with shared notices/Undo, overlay sheets, work-detail tabs, filter/quick-actions sheets, dashboard readouts and QA in design 10 Phases A–D (M39/M40)).
  - `packages/web`: Blood wasm host wrapping `redspine_client` with the browser UI bridge (brand shell + system-font design system, host JS screen metadata/drawer/cover fallback/skip-link/drag-drop polish) — sidebar, Home dashboard with stat cards/Continue reading/shelf grid, Library cover grid/add/search plus `Filters & shelves` panel (personal libraries/shelves, automatic author/series/genre facets, persisted rating filters and sorts), setup/login, chunked upload, Imports review/edit/approve/reject with job state + auto-approve toggle, IRC acquisition request panel/list with cancel/retry and View import, work detail hero with reading/annotations, library/shelf membership toggles, metadata sources, row/stack cover panel, edit metadata, physical copy add/edit/lending, two-step delete, Jobs screen, Devices pairing/revoke + reading sync log stats/compact.
  - `packages/sync-store`: codec for all 11 sync ops, persistence, replay/conflict copies, paging/410, epoch 409, snapshot JSON, sync archive/compaction with materialized state and cursor expiry.
  - `packages/egress`: OpenSSL FFI HTTPS + raw TLS stream with chain/hostname verification, no plaintext fallback.
  - `packages/metadata`: ISBN-10/13 validation + OpenLibrary and Google Books search/ISBN adapters, cover URLs, optional Google Books API key and combined lookups with per-provider fallback.
  - `packages/android`: native pairing (unpaired/auth lost), Keystore-encrypted token, HTTPS with platform trust/optional CA, offline EPUB reader with TOC/search/bookmarks/highlights/notes/annotations, PDF via PDFium + Vulkan with outline contents/text search/zoom-pan, dwell-gated sync/resume/outbox with compacted-log retention indicator; signed arm64 APK with a tiny Java `RedspineActivity` host bridge (`classes.dex`, no Java UI) for SAF document/cover picking, MediaStore download save and share chooser. **Main view is the shared `redspine_client` shell** with bearer-token outbox, external covers, platform-adapted Read/Continue native reader handoff, Android Options app panel (reader appearance, update check/open download via edge `update.json`, Unpair device), and shared upload/cover/download/share actions wired to the native media bridges; the superseded native Catalog/Reading/Settings UI is retired.
  - `scripts/`: standard-library operations — `backup.py` (online SQLite+blob backup/verify/restore), `calibre_import.py` (read-only Calibre migration via the public API with idempotency journal), release bundle/preview builders.
- **Latest verification (2026-12-27, Blood v0.0.25, Design 11 follow-up + UI button/menu pass + Android scroll-hover fix):** root `blood check` **ok**, shared-client **67/67**, server **23/23**, Android core **51/51**, egress **3/3**, metadata **8/8**, Web wasm build **ok**, `web_phone_shots.py` **PHONE SHOTS OK** (`344×882`–`1440×900`), `REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 python3 packages/web/scripts/web_real_smoke.py` **WEB REAL SMOKE OK**, and full offline gate `REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 bash scripts/verify-m2.sh` **PASS=22 FAIL=0** including Android core + **APK build ok** (`ANDROID_HOME=~/.cache/android-sdk`, `JAVA_HOME=~/.cache/jdk21`; versionCode **1091** / `0.2.91` at HEAD `35719c7`). Android touch-scroll hover fix verified on emulator: touching the Options list and dragging/flinging left stuck hover styling (12,334 hover pixels) on the button under the touch-down point; host-tagged direct-touch `EV_SCROLL` now anchors the pointer for scroll targeting and clears hover before frame commit (0 hover pixels after drag and fling), with taps still working (font 16→14 pt); `blood check` **ok**, Android core **51/51**, APK build **ok** (`0.2.92` / 1092). This pass removed the duplicated `redspine_android_platform_set_fullscreen`/`cutout_top` definitions that broke the `35719c7` CI APK build, stacked the phone filter-sheet new-library field, gave narrow work-detail edit bars a full-width save button, and moved narrow Options provider toggles to their own row; the Android reader HUD now uses a back-arrow icon button and a 2×2 tool grid below 380dp. Earlier Design 11 Phases 1–4 checks: shared-client **66/66**, Android core **49/49**, wasm **ok**, PHONE SHOTS OK, WEB REAL SMOKE OK. Prior upgrade/release checks (M39–M41): sync-store **11/11**, metadata **8/8**, egress **3/3**, Android emulator UX runtime **90/90** (`UX_RUNTIME_OK checks=90 passed=90`), signed APK versionCode **1087**. Prior full offline gate (M38, Blood v0.0.23): **PASS=22 FAIL=0**. See [Design 11 §12](design/11-visual-revamp-obsidian-crimson.md#12-implementation--verification-log-2026-12-27), [M40](measurements/M40-dark-phone-phases-bcd.md), [M41](measurements/M41-blood-0.0.25-upgrade.md), [M38](measurements/M38-android-bridges-retirement.md).
- **Latest follow-up (2026-12-27):** server now embeds the shared `0.2.<commit_count>` version via `scripts/version.sh` + `scripts/build-server.sh` (same formula as the Android APK; Docker users run `scripts/docker-up.sh` or pass `REDSPINE_VERSION_NAME`/`REDSPINE_COMMIT_COUNT`), so `/healthz` and Options show e.g. `0.2.92` instead of hard-coded `0.2.0`; IRC acquisition waits `REDSPINE_IRC_JOIN_DELAY_MS` (default 8000) after channel NAMES before `@search`/echo because IRCHighway drops channel messages sent <~5s after JOIN (the live `timeout during results_offer` failure); full offline gate **PASS=22 FAIL=0** (server 23/23, live contract 78, live acquire 31/31, client 67/67, Android core 51/51, Web wasm + phone shots + real smoke OK, APK build ok `0.2.92`/1092).
- **Library top compaction + Back/scroll/physical-filter follow-up (2026-12-27):** phone Library no longer keeps the title, search/filter toolbar and media strip fixed above the grid — only the app bar stays fixed; a compact Library/count/Grid-List header, the two-row toolbar (search + Filters/Sort/Physical/Request) and the media strip now scroll with the catalog, the redundant phone subtitle is hidden, `Files only` moved into the filter sheet, and a one-tap **Physical** chip was added to the phone toolbar (also present in the filter sheet beside Files only). Back handling was hardened: `AndroidManifest.xml` disables predictive-back key suppression (`android:enableOnBackInvokedCallback="false"`), `Model.handle_back` now closes the command palette / bulk-delete confirm and returns Library → Home instead of exiting, and `RedspineActivity.onBackPressed` gets a JNI fallback (`rpNativeBackPressed`, registered with the insets callback) so an unhandled raw key still reaches the app before finishing. Shared-shell scrolling now coalesces touch/wheel deltas into the next Choreographer tick instead of laying out/presenting inside every scroll event, and quiet scroll frames skip full `Scene.invalidate()` rebuilds plus network/cover/media/status work until scrolling idles. Updated phone smoke expectations; verified root `blood check` **ok**, shared-client **67/67**, Android core **51/51**, Web wasm build **ok**, `web_phone_shots.py` **PHONE SHOTS OK**, `web_real_smoke.py` **WEB REAL SMOKE OK**, APK build **ok** (`0.2.95`/1095), and emulator checks: Library/Options/More Back stays in-app (Home Back exits), Options list swipes paint/scroll correctly, Physical chip shows active filter count/clear row, no crash or JNI registration errors.
- **Animation/perf follow-up — no tab blink, real Back motion (2026-12-27):** removed the whole-page alpha fade from screen roots (it presented a blank frame between tabs); screens now slide 16pt phone / 10pt desktop with `motion.GLIDE`, overlay sheets and the command palette fade + rise 16pt/`GLIDE` (0.28s), cards/lists/filters/rows rise 6–8pt with `motion.SNAP` (0.25s), and sidebar/rail/bottom-nav/work-tab active indicators animate via opacity/colour style transitions (0.2s) instead of `View.spring`, eliminating per-frame full UI rebuilds during indicator motion. Android shared-shell fixes in `abi.blood`/`native_activity.c`: present the event's own frame before servicing queued network requests or covers, skip network/cover/status work on active animation ticks, remove the unconditional pre-frame `invalidate()` that redrew the whole client every event, drop the redundant synthetic Back key-up dispatch, advance the scene clock on Back before mutating the model outside `App.on` (so the Back transition actually starts at press time), and cache Dashboard/Catalog/Options/Jobs/Imports navigation on Android when data is already loaded (Web keeps auto-refresh; explicit Refresh remains). Cover loading runs only on idle frames (not during transitions/scrolling), is split into changed/pending results, and budgets one download per idle tick. Web `editor.js` no longer resets an active field's local selection across unchanged sync frames (which could inject keystrokes at the caret during transitions), and `web_real_smoke.py` waits for scroll/transition settle before pointer clicks. Verified: root `blood check` **ok**, shared-client **67/67**, Android core **51/51**, Web wasm build **ok**, `web_phone_shots.py` **PHONE SHOTS OK**, `web_real_smoke.py` **WEB REAL SMOKE OK**, APK build **ok** (`0.2.97`/1097). Local emulator CPU-side instrumentation before removal showed Library tap route+step dropping from ~76ms to ~27ms, Back animation ticks from ~9–11ms to ~1.3ms and the duplicate Back key-up frame gone; emulator SwiftShader presentation still dominates wall time, so no GPU frame-rate claim is made. Emulator re-check: Home/Library/Back and More open/close update status and render without crash or JNI errors.
- **UI motion & professionalism pass (2026-12-27):** added Blood-native motion across the shared client and native Android reader without changing screen flows: `motion.LEAD`/`motion.SWIFT`/`motion.Spring` helpers in `ui.blood` drive mount fade/rise entrances on screens, grids, lists, cards, rows, overlays/notice rails and auth boot cards, spring-animated active indicators (sidebar background/spine, bottom-nav mark width, work-detail tab underline), style transitions for chips/segments/toggles/links/fields plus `pressed_opacity` press feedback on shared and reader controls, and catalog loading skeletons. The Android reader HUD/sheets/panels gained matching fade/rise motion; `RedspineActivity.rpReduceMotion()` is read through JNI on resume/focus and forwarded to Blood's `prefer(.Reduced)` path (geometry snaps, fades/scroll remain per Blood's contract). Verified: root `blood check` **ok**, shared-client **67/67**, Android core **51/51**, Web wasm build **ok**, `web_phone_shots.py` **PHONE SHOTS OK**, `web_real_smoke.py` **WEB REAL SMOKE OK**, mid-animation Web capture confirms fades/indicators animate between frames and settle, APK build **ok** (`0.2.96`/1096), emulator launch/Home→Library→Back/More sheet renders and responds with reduced-motion flag observed as `1`, no crashes or JNI registration errors. Motion timings are intentionally short (~0.15–0.2 s); no frame-time benchmark is claimed.
- **UI polish review (2026-12-27):** audited shared Web/Android screens and aligned the visual system with [design 11](design/11-visual-revamp-obsidian-crimson.md): theme tokens now use `RADIUS_INNER=4` and `RADIUS_FLOATING=12`; controls/inputs/chips/buttons share radius **8**, cards/panels **10**, inner boxes **4**, covers **6**, sheets **16**, badges/circles **999**; all raw radii in `ui.blood` now consume tokens. Button labels gained optical `TextTrim.Cap` centering (notice `×`/Undo action, table/toolbar chips, segmented/view toggles, sidebar links, inspector action, etc.) and fixed-height buttons no longer pin text to the top. Secondary/action/ghost controls use a soft translucent surface so they remain visible inside raised sheets/modals (filter sheet Add/Clear, delete/revoke Cancel, quick-actions rows, work-shelves rows), while More-sheet rows stay clean ghost list items and the header Close action stays a quiet ghost. Fixed desktop confirm/request modal paragraphs wrapping to the modal width instead of truncating, narrowed work-detail tab underlines to 56pt centered, made single-item quick-action libraries/shelves full width, removed the misleading red-outline Request chip on phone, rendered the phone topbar refresh/+ actions with 44pt hit targets, and rendered missing table formats as plain `—` instead of a pill. Verified: root `blood check` **ok**, shared-client **67/67**, Android core **51/51**, Web wasm build **ok**, `web_phone_shots.py` **PHONE SHOTS OK**, `REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 python3 packages/web/scripts/web_real_smoke.py` **WEB REAL SMOKE OK**, APK build **ok** (`0.2.94`/1094), and emulator Home/More sheet/Options render cleanly without crash.
- **Android screen-size review (2026-12-27):** fixed stale IME inset padding that could squash/cut the shared shell mid-screen: `RedspineActivity` now caches `WindowInsets` from an `OnApplyWindowInsetsListener` and notifies the native host (JNI method registered in `ANativeActivity_onCreate`), while `abi.blood` re-reads insets on every client viewport sync (including zero insets) and invalidates the shared scene when insets change. Emulator-verified: keyboard open moves `shared_inset_bottom` **24 → 370.25 dp** and lifts the shell above the keyboard; closing restores **24 dp** and full height; root check **ok**, Android core **51/51**, APK build **ok** (`0.2.93`/1093), touch-scroll hover regression still **0** hover pixels.
- **Blood upgrade complete (M41, 2026-12-27):** pinned **v0.0.25** in `.blood-version` and `workspace.blood`; root/nested locks refreshed to tag v0.0.25 (adds locked color/gpu/motion deps), vendored Android host refreshed preserving local fling/external-slot/WindowHost/serif hooks, and two ownership clone fixes landed. No migration rewrites were needed. See [M41](measurements/M41-blood-0.0.25-upgrade.md) and [research 15](research/15-blood-ecosystem-2026-12-27.md).
- **CI / release workflows:**
  - `.github/workflows/ci.yml` — root workspace check/tests, client model tests, server live tests (offline gate), Android core tests + APK build, plus non-blocking public-network smoke; pinned Blood v0.0.25.
  - `.github/workflows/preview.yml` — builds, smoke-tests and uploads the `redspine-preview-bundle` artifact on every push/PR or manual dispatch.
  - `.github/workflows/release.yml` — builds Linux server/preview bundles + arm64 APK; generates and publishes `update.json` (version/versionCode/commit/APK URL/SHA-256) with every **`edge`** prerelease update (every `main` push) or tagged release (`v*`).
- **Still open / not production-ready:** Dynamic window-inset query/IME and touch-target polish, older pre-M28 reader E2E script coordinates beyond shared-shell updates (and the emulator UX runtime script still asserts the retired `manage_mode == 0` gate / pre-immersive reader taps), PDF rotation/pinch zoom, PDF highlights/notes, cross-page selection/note-edit UI, Android physical-device testing, cover client-side crop/extra sizes, additional metadata providers, and richer acquisition. See [design 09](design/09-shared-client-parity.md), [measurements](measurements/README.md) and [gap register](gap-register.md).

### Local build and verification (requires Blood v0.0.25)

```bash
export PATH=/path/to/blood-v0.0.25/bin:$PATH
blood pkg fetch
bash scripts/verify-m2.sh                 # full local gate (public + Android)
REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 REDSPINE_SKIP_ANDROID=1 bash scripts/verify-m2.sh
bash scripts/preview.sh --reset           # local demo server + WebView
bash scripts/make-release.sh dist/release # build no-Blood Linux bundles
python3 scripts/backup_test.py --binary <server-binary> --port 18095
```

Android emulator runtime suites are separate (need an emulator/device): see comments at the top of `scripts/verify-m2.sh` and `packages/android/scripts/`.

---

## Repository layout

```text
redspine/
├── README.md, THIRD_PARTY_NOTICES.md, .blood-version, workspace.blood, package.lock
├── Dockerfile, docker-compose.yml, .env.example, .dockerignore
├── .github/workflows/                ci.yml, preview.yml, release.yml
├── assets/                           redspine-logo.png / -256.png / .svg
├── packages/
│   ├── server/                       redspine_server (pkg/http, bsqlite, auth, ingest, sync, reading APIs, /view)
│   ├── client/                       redspine_client (shared model + UI screens)
│   ├── web/                          redspine_web (ui.web wasm host bridge)
│   ├── sync-store/                   redspine_sync_store (codec, persistence, replay, snapshot JSON)
│   ├── egress/                       redspine_egress (OpenSSL FFI HTTPS + TLS stream)
│   ├── metadata/                     redspine_metadata (OpenLibrary adapter)
│   └── android/                      Redspine Reader Android app + core model + copied C23/Vulkan host
├── scripts/                          preview.sh, preview_seed.py, make-preview-bundle.sh, make-release.sh,
│                                     backup.py, backup_test.py, verify-m2.sh
├── spikes/                           M1 feasibility spikes + REPORT.md
└── docs/
    ├── DEVELOPMENT.md                this file
    ├── decisions.md, gap-register.md
    ├── measurements/                 M1-spikes.md … M38-android-bridges-retirement.md
    ├── design/                       01-product … 10-dark-phone-ui-system
    └── research/                     01-library-managers … 14-blood-ui-patterns-2026-12-26
```

---

## Design and research index

### Design (contract)

| Doc | What it settles |
|---|---|
| [01 — Product definition](design/01-product.md) | Vision, Blood-first reference stack, scope/non-goals, signature flows, requirements, budgets, v1 acceptance scenarios, open questions |
| [02 — Domain model](design/02-domain-model.md) | Work / Edition / Copy / Asset, metadata evidence and locks, genres/tags/collections, reading entities, invariants, worked examples |
| [03 — Server architecture](design/03-server-architecture.md) | Workspace/packages, stack, gap policy, bsqlite/SQL discipline, native security boundaries, storage, jobs, testing, risks |
| [04 — Reading, progress and sync](design/04-reading-sync.md) | Canonical `epub_text`/`fixed_pages`, layout → visible ranges, evidence + masks, dwell rules, positions, annotations, ops log, snapshots, compaction, epoch, fuzz plan |
| [05 — Android app](design/05-android-app.md) | Blood + `pkg/ui` Android host, platform bridges, local mirror, sync engine, screens, reader, spikes S1–S7 |
| [06 — Cataloging, metadata and acquisition](design/06-cataloging-and-acquisition.md) | Fast add, upload/inbox pipeline, provider adapters/quotas, field precedence, classification, Calibre import, OpenBooks mechanics, safe helper |
| [07 — API contract](design/07-api-contract.md) | Conventions, device auth + web login/cookie/CSRF, catalog, scans, uploads/imports, sync wire, acquisition endpoints, jobs/manage, compatibility |
| [08 — Roadmap and verification plan](design/08-roadmap.md) | Blood-first milestones M0–M6, spike-first M1, stop/go gates, tracks, post-v1 candidates |
| [09 — Shared Web/Android client and feature parity](design/09-shared-client-parity.md) | Shared `redspine_client` shell as Web + Android main view, platform detection/options adaptation, bearer-auth routes, native reader handoff, mobile layout, native upload/cover/download/share bridges, management audit and retirement of duplicate Android management screens (Phases 1–5 complete) |
| [10 — Dark and phone UI system](design/10-dark-phone-ui-system.md) | Dark-only token palette/typography/spacing, motion, notices/Undo, overlay sheets, shared icons, phone navigation/insets/44pt targets, work detail tabs, dashboard readouts, copy rules and phased QA; excludes light themes and keyboard UX |
| [11 — Visual revamp: Obsidian & Crimson, multi-format & foldable UX](design/11-visual-revamp-obsidian-crimson.md) | Phases 1–4 implemented & verified (2026-12-27): Obsidian & Crimson token system, border reduction, bug/overflow fixes, retired Manage/Done mode, Books/Light Novels/Manga/Webtoons IA, 5-class foldable/adaptive layouts, Web Table/Bulk/Inspector/⌘K workbench, and native Android reader sanctuary with semantic typography, 5 themes, floating HUD, PDF dynamic fit/dimmer, and 2-column foldable spreads (Phase 5 CBZ/CBR/Manga/Webtoon readers remains open) |
| [Gap register](gap-register.md) | Living table of Blood gaps and how each is built, ported or wrapped |
| [Decisions (ADRs)](decisions.md) | Recorded decisions with context, consequences and status |

### Research (evidence)

Notes 01–06 predate the Blood-first pivot; they remain evidence for prior art, sync design, metadata/OpenBooks, Blood release status and Rune fallback knowledge. Note 07 is the live Blood v0.0.19 release investigation. Note 08 is the historical naming research note kept verbatim.

| Doc | What it found |
|---|---|
| [01 — Library managers](research/01-library-managers.md) | Calibre/CWA/Kavita/Komga/Audiobookshelf/BookLore/Grimmory/BookOrbit, consumer catalogers and Work/Edition/Copy projects: physical books, metadata provenance and per-locator read sets are the gaps |
| [02 — Android readers](research/02-android-readers.md) | Readium Kotlin deep-dive, reader UX comparison, locator/progress mechanics, PDF caveats |
| [03 — Acquisition and metadata](research/03-acquisition-and-metadata.md) | OpenBooks end-to-end mechanics/risks, legal sources, provider quotas/terms, identifier priority, subject vocabularies |
| [04 — Sync and progress](research/04-sync-and-progress.md) | KOSync/OPDS/CWA/Kavita/Audiobookshelf/Komga/Hardcover/StoryGraph compared; progress models; evidence + canonical intervals + masks model; protocol sketch/fuzz matrix |
| [05 — Blood readiness](research/05-blood-readiness.md) | Pre-release Blood status and gate framework (historical) |
| [06 — Rune platform assessment](research/06-rune-platform.md) | Rune targets, Android host/built-ins, Web target/CSP/Wasm, missing pieces — fallback/donor knowledge only |
| [07 — Blood v0.0.19 release assessment](research/07-blood-v0.0.19-release.md) | Live release investigation: archives/checksums, compiler/FTS5/HTTP probes, package coverage, gap inventory, gate/security findings |
| [08 — Blood community ecosystem](research/08-blood-community-ecosystem.md) | Overnight GitHub survey: community projects, upstream fixes/issues, reusable parsers/layout/PDFium donors, isolation/crash-test patterns, naming/tooling lessons |
| [09 — Blood ecosystem update 2026-12-24](research/09-blood-ecosystem-2026-12-24.md) | Blood v0.0.20/v0.0.21 releases and breaking changes, 113 new topic repos, adonm pure-Blood HTML/CSS/layout/BM25 stack (local tests), Andcross CC0 app/reader pieces, Blood Bank findings for Redspine |
| [10 — Scrolling, foldable layout and reader virtualization](research/10-scrolling-and-reader-patterns.md) | Blood UI docs and comparable reader/app practices for scroll coalescing, Android VSync/reflow, foldable width changes and filter-panel remounts |
| [11 — Blood ecosystem update 2026-12-25](research/11-blood-ecosystem-2026-12-25.md) | Blood v0.0.22 release and breaking changes, adonm stack consolidated into blood-web, Blood Bank 797 packages, awesome-blood 160 entries, Redspine Android external-install follow-up |
| [12 — Blood web UI and Android design survey 2026-12-25](research/12-blood-ui-design-survey-2026-12-25.md) | 38 audited Blood UI repos: workbench layouts, subject-derived palettes, one-accent tonal systems, command/keyboard UX, notices/undo, responsive/touch patterns, Blood Native Android tokens, and prioritized Redspine design recommendations |
| [13 — Blood ecosystem update 2026-12-26](research/13-blood-ecosystem-2026-12-26.md) | Blood v0.0.24 release and migration/breaking changes since v0.0.23, Blood Bank 1,001 packages and Redspine external-check status, awesome-blood 190 entries, adonm/blood-web v0.12.0, and new Android/UI/testing tooling |
| [14 — Blood UI patterns on GitHub and what Redspine should improve](research/14-blood-ui-patterns-2026-12-26.md) | Fresh GitHub UI survey: 26 repos incl. Vein/Omashop/Cradle/Muoi/Hemoglobin/Blood Writer/Oxy/Hemocharts; token/theme, motion, keyboard, notice/undo, icon, mobile and a11y patterns; source-grounded audit of Redspine's shared UI and prioritized improvements |
