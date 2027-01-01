# Development, architecture and verification

This document holds the engineering-facing material that used to live in the README: architecture and design details, Blood-specific policy, build and test commands, CI/release workflows, verification numbers, milestone status, repository layout and the design/research index. For product overview and download/usage instructions, see the [README](../README.md).

## Architecture and implementation notes

Redspine is built in **Blood** (pinned to **v0.0.29**, `.blood-version` + `workspace.blood` toolchain pin, upgraded 2027-01-01 — see [M64](measurements/M64-blood-adoption-backup-jobs-json.md), [M63](measurements/M63-blood-0.0.29-upgrade.md), [M60](measurements/M60-blood-0.0.28-upgrade-community.md), [M42](measurements/M42-blood-0.0.26-upgrade.md), [research 19](research/19-blood-ecosystem-2026-12-30.md) and [research 07](research/07-blood-v0.0.19-release.md)):

- **Redspine server** — blood HTTP API + WebView host: `pkg/http`, `sql.sqlite` (pure-Blood SQLite 3 with WAL, transactions and external-content FTS5), content-addressed blobs, durable jobs executed by detached worker subprocesses, auth via libsodium Argon2id FFI, OpenSSL TLS egress FFI, and an embedded **Blood Web** admin built with `pkg/ui`/`ui.web`. Runs behind Caddy/nginx; it binds loopback only.
- **Redspine Reader (Android)** — Blood app using `pkg/ui` + `ui.android` + C23/Vulkan/JNI NDK host, with a Blood-native reader for reflowable EPUB 2/3 and rasterized PDF (PDFium FFI prebuilt `chromium/8218`). Pairing, native reader and reading-progress outbox stay Android-native.
- **Shared client (Web + Android)** — `packages/client` (`redspine_client`) holds the model and UI screens; `packages/web` is the `ui.web` wasm host and the Android app's main view is the same shared shell (Phases 1–5 of [design 09](design/09-shared-client-parity.md) verified; management is online-only, native pairing/reader/sync remain Android-native, and shared-shell media actions use the tiny Android host bridge).
- **Shared Blood workspace** (one root `workspace.blood`: `packages/server`, `client`, `web`, `sync-store`, `egress`, `metadata`, `cli`, `android`, plus donor spikes) shares the type system, text model and test suites. `packages/cli` holds root CLI wrappers for library packages whose `main`s need Host/FFI under v0.0.26+'s program-root rule, plus the native Blood `redspine-backup` CLI (`packages/cli/src/backup.blood`).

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
        │ HTTPS via native TLS FFI           │ IRC acquisition worker (subprocess)
  metadata providers (Open Library,       ┌──▼─────────────────────────────────┐
  Google Books, Hardcover, Amazon,        │ IRC + DCC + safe extraction →       │
  Goodreads adapters/toggles)             │ staged import for review            │
                                           └─────────────────────────────────────┘
        reverse proxy (Caddy/nginx) terminates TLS in front of the server
```

### Product principles and current scope

1. **Adding is faster than not cataloging.** Physical/ebook add flows, upload → analysis → dedupe/enrich → staged import/auto-approve.
2. **The catalog matches reality.** Work → Edition → Copy → Asset makes physical copies, printings and ebook files first-class.
3. **Read means read.** Progress is **evidence of content actually visible in the reader**, not the furthest place reached. Reflowable EPUB uses the render-independent `epub_text_v1` code point model; PDF uses pages. `finished` is explicit.

- **Blood-first gap policy:** build in Blood → port from Rust/other → wrap an audited/necessary native library via FFI only when needed ([ADR-014](decisions.md#adr-014--gap-policy-build-in-blood--port--audited-ffi), [gap register](gap-register.md)). Current native FFI: libsodium (KDF), OpenSSL (TLS egress), PDFium (PDF rasterization on Android).
- **Security boundary:** inbound TLS terminates at Caddy/nginx; outbound TLS and password/token KDF use audited native libraries via Blood FFI; Blood's `std.crypto.Argon2` remains test/dev only ([ADR-015](decisions.md#adr-015--security-boundary-reverse-proxy-tls--native-audited-kdftls-egress)).
- **Reading truth and sync:** navigation sends only `position.update`; content visible for a dwell threshold emits `read.evidence`; evidence is append-only with unread/reset masks; per-field LWW handles annotations/reading state; sync is an append-only ops log with HLC ordering, snapshots, per-user `seq`, separate `catalog_seq`, and a `log_epoch` that rotates on backup restore so clients resnapshot instead of advancing across a restored log.
- **UI fallback rule:** Blood `pkg/ui` web/Android primary; Rune only for a UI shell after explicit owner approval ([ADR-016](decisions.md#adr-016--blood-pkgui-first-for-web-and-android-ui-rune-only-as-gated-fallback)).
- **Reader v1 scope:** reflowable EPUB 2/3 with a text-centric style subset (paragraphs, headings, emphasis, lists, blockquotes, basic tables, images, links, TOC, in-book search, bookmarks, highlights/notes) and rasterized fixed-page PDF (PDFium outline/TOC, text search, dynamic fit and zoom/pan controls implemented; rotation, pinch zoom and PDF text selection/highlights/notes remain open). CBZ ingest and online manga/webtoon/light-novel chapter reading exist (designs 14–15); fixed-layout EPUB, CBR, PDF annotations/TTS, TTS and dictionaries remain post-v1/open.
- **Acquisition:** OpenBooks-style IRC search bot → DCC results → chosen file via DCC, with explicit env config, TLS via native FFI (certificate verification opt-in/off by default), DCC sender/address/port/size policy, safe extraction and staged import. The worker waits `REDSPINE_IRC_JOIN_DELAY_MS` (default 8000) after NAMES completion before sending `@search` or a result echo because IRC Highway drops channel messages sent within ~5s of JOIN (known upstream timeout-during-results_offer cause); then it presents the result picker and stages the chosen file in Imports for manual review. Redspine hosts no content.
- **Rust/Rune roles:** donor/port source and a gated UI fallback only; no baseline dependency.

### Decisions waiting on you

| # | Question | Current default |
|---|---|---|
| 1 | Final product/repo name and Android application ID | Name **Redspine** (Dec 2026); Android application ID placeholder `dev.luis.redspine` |
| 2 | Confirm reader v1 scope | Reflowable EPUB 2/3 + rasterized PDF with TOC/search/zoom controls; CBZ ingest + online/offline manga/webtoon/light-novel chapter reading + paged RTL/LTR/spread modes implemented. Still open/post-v1: PDF rotation/pinch zoom and PDF text annotations/highlights, fixed-layout EPUB, CBR, TTS/dictionaries |
| 3 | Security boundary for v1 | Reverse-proxy TLS; audited native KDF + outbound TLS via FFI; Blood `std.crypto.Argon2` layer for tests/dev |
| 4 | UI fallback rule | Blood `pkg/ui`; Rune only as gated fallback after explicit approval |
| 5 | Single owner vs household UI | Data model carries `user_id`; single-owner UI first |
| 6 | IRC downloads: auto-import? | Manual staged import by default; opt-in auto-approve per format |
| 7 | Metadata provider keys | Open Library needs no key; Google Books API key and Hardcover token implemented as optional keys (save in Options or env); optional scraped Goodreads/Amazon toggles implemented |
| 8 | Existing Calibre library import? | Read-only importer is implemented (`scripts/calibre_import.py`, migration journal, EPUB/PDF assets, catalog-only fallback, covers) |

More in [product doc §8](design/01-product.md#8-open-product-questions).

---

## Status and verification

- **Design and research:** design docs 01–17, research notes 01–26, ADRs and gap register are written (latest: [design 17 — feature/UX parity roadmap](design/17-feature-ux-parity-roadmap.md), [design 15 — unified roadmap](design/15-unified-roadmap.md), [design 14 — manga and light novels](design/14-manga-and-light-novels.md), [research 20 — PsychoScript 0.22 fit](research/20-psychoscript-0.22-fit-2026-12-30.md), [research 19 — Blood ecosystem 2026-12-30](research/19-blood-ecosystem-2026-12-30.md), [research 21 — Blood ecosystem improvements](research/21-blood-ecosystem-improvements-2026-12-30.md), [research 22 — Blood ecosystem 2026-12-31](research/22-blood-ecosystem-2026-12-31.md), [research 23 — anomalyco architecture comparison](research/23-blood-app-architecture-comparison-2026-12-31.md), [research 24 — native Blood opportunities](research/24-native-blood-opportunities-2026-12-31.md), [research 25 — Blood-native libraries from GitHub](research/25-blood-native-libraries-2027-01-01.md), [research 26 — community package adoption decisions](research/26-blood-adoption-decisions-2027-01-01.md)).
- **M1 spikes:** `bash spikes/run-all.sh` → **PASS=20, FAIL=0, SKIP=1**; combined integration scenario `INTEGRATION_OK`; evidence in [spikes/REPORT.md](../spikes/REPORT.md) and [M1-spikes.md](measurements/M1-spikes.md). These spikes are historical; all four reusable libraries (`store`, `sync-engine`, `epub`, `pdf-probe`) have been promoted into first-class packages under `packages/`.
- **Product packages:**
  - `packages/server`: file-backed bsqlite server (migrations 1–24) with Argon2id auth, sessions/CSRF, pairing/Bearer devices, catalog + FTS5 search, work edit/delete, resumable uploads → EPUB/PDF/CBZ analysis → staged import review/approve/reject → content-addressed asset blobs, asset HEAD/Range/ETag streaming, durable `/api/v1/sync/*` + compaction/archive, derived work reading/annotations/overview/stats APIs, work detail with editions/copies/assets, `/view` hosting, metadata lookup/cache/claims/locks, durable Landlock-confined worker subprocess jobs (`metadata.enrich`, `cover.fetch`, `ingest.analyze`, `acquire.irc`), watched inbox (`REDSPINE_INBOX_DIR`), export JSON/CSV, Duplicate Center merge, genres/tags admin, personal libraries/shelves/facets/scores, physical copy tracking/lending, declarative JSON/HTML source plugins with mirror fallbacks and cookie jars, external AniList tracker, and per-work/per-library refresh overrides.
  - `packages/client`: `redspine_client`, the shared Blood client model + UI screens used by the Web host and the Android app (Phases 1–5 verified: platform-adapted app shell, native reader handoff, app options/prefs/update state, shared skeleton, native upload/cancel/cover/download/share actions with mobile Read/Download/Share asset actions, management-action audit status; dark phone-first tokens/icons live in `theme.blood`/`icons.blood`, with shared notices/Undo, overlay sheets, work-detail tabs, filter/quick-actions sheets, dashboard readouts and QA in design 10 Phases A–D (M39/M40); polish pass in design 12/13 adds reading-first Home rails, foldable Library split inspector with cached WorkInfo fetch, Physical/Digital Book Detail overview cards and Explore media/request/collection cards).
  - `packages/web`: Blood wasm host wrapping `redspine_client` with the browser UI bridge (brand shell + system-font design system, host JS screen metadata/drawer/cover fallback/skip-link/drag-drop polish) — sidebar, Home dashboard with stat cards/Continue reading/shelf grid, Library cover grid/add/search plus `Filters & shelves` panel (personal libraries/shelves, automatic author/series/genre facets, persisted rating filters and sorts), setup/login, chunked upload, Imports review/edit/approve/reject with job state + auto-approve toggle, IRC acquisition request panel/list with cancel/retry and View import, work detail hero with reading/annotations, library/shelf membership toggles, metadata sources, row/stack cover panel, edit metadata, physical copy add/edit/lending, two-step delete, Jobs screen, Devices pairing/revoke + reading sync log stats/compact.
  - `packages/sync-store`: codec for all 11 sync ops, persistence, replay/conflict copies, paging/410, epoch 409, snapshot JSON, full-fidelity versioned `state_snapshot` hydration (replays only ops above `snapshot_seq`, legacy fallback), sync archive/compaction, and `verify` property tests for arbitrary state roundtrips.
  - `packages/egress`: pure `caps: []` HTTP/1.1 wire framing plus URL/SSRF/allowlist/redirect policy; `packages/egress_tls`: narrow OpenSSL FFI HTTPS + raw TLS stream with chain/hostname verification and no plaintext fallback.
  - `packages/protocol`: pure `caps: []` route registry (133 `RouteSpec` entries: id/method/path/auth class/body/surface), lookup/path helpers, and invariant tests; drives server routing/auth precheck/CSP classification and shared client path helpers.
  - `packages/epub`: shared pure EPUB parser/TOC/resources/incremental parser, XHTML flow, word-aware layout, tracking, cover extraction, and `verify` property tests for range normalization/layout determinism.
  - `packages/metadata`: ISBN-10/13 validation + Open Library, Google Books and Hardcover search/ISBN adapters, cover URLs, optional Google Books API key/Hardcover token and combined lookups with per-provider fallback.
  - `packages/android`: native pairing (unpaired/auth lost), Keystore-encrypted token, HTTPS with platform trust/optional CA, offline EPUB reader with TOC/search/bookmarks/highlights/notes/annotations and an embedded-illustration tap-to-zoom lightbox (50–400% zoom/pan, hi-res on-demand decode, pinch/double-tap bridge), PDF via PDFium + Vulkan with outline contents/text search/zoom-pan, dwell-gated sync/resume/outbox with compacted-log retention indicator; signed arm64 APK with a tiny Java `RedspineActivity` host bridge (`classes.dex`, no Java UI) for SAF document/cover picking, MediaStore download save and share chooser. **Main view is the shared `redspine_client` shell** with bearer-token outbox, external covers, platform-adapted Read/Continue native reader handoff, Android Options app panel (reader appearance, update check + in-app APK download/SHA-256 verify/installer launch via edge `update.json`, Unpair device), and shared upload/cover/download/share actions wired to the native media bridges; the superseded native Catalog/Reading/Settings UI is retired.
  - `packages/cli`: root CLI programs (`egress.blood`, `metadata.blood`, `pdf.blood`) and the native Blood `redspine-backup` backup/verify/restore/gc CLI (`backup.blood`, `backup_tests.blood`, namespace `redspine_cli.backup`, `redspine-backup-v1` manifest, streaming SHA-256, bsqlite online snapshot, staged restore/rollback, GC); `scripts/backup.py` remains the legacy format-compatible implementation.
  - `scripts/`: operations — `backup.py` (legacy Python backup/verify/restore/GC compatibility tool), `backup_test.py` (live tests, `--backup-bin` / `REDSPINE_BACKUP_BIN` exercises the native binary and cross-compatibility), `calibre_import.py` (read-only Calibre migration via the public API with idempotency journal), release bundle/preview builders.
- **2027-01-01 Blood v0.0.29 + M64 adoption/parity pass:** upgraded toolchain/lock to 0.0.29 (M63); adopted community `gamenerds/blood-webp` v0.1.1, `Xxcreepz/blood-exif` v0.1.0 and `Blood-Libs/whatwg-url` v0.2.0; added native `redspine-backup` CLI (backup/verify/restore/gc, 33 cross-compat checks, Python removed from backup runtime) and typed single-pass client wire decoders (`model_wire.blood`); moved Android background refresh/offline job orchestration into Blood (`abi_jobs.blood` + `JNI_OnLoad`, Java JobServices 906→258 lines) with shared `model_jobs.blood`/`model_offline.blood` helpers; full offline+Android gate **PASS=24 FAIL=0**, APK 0.2.215 (see [M64](measurements/M64-blood-adoption-backup-jobs-json.md), [research 26](research/26-blood-adoption-decisions-2027-01-01.md)).
- **2026-12-29 → 2026-12-30 feature/UX parity Phases 1–4 & M54–M62 (design 17):** reader progress/resume/paged/zoom/chrome/prefs, offline downloads/cache/mirror, catalog/chapter workflow v2, personal metadata/tags, History/Updates/scheduled refresh, Options sections/search, backup/export/diagnostics, privacy/FLAG_SECURE/app lock/share-target/deep links, AniList tracker (fixture OAuth/token encryption/queue/auto-progress/tracked filter), i18n (English/Spanish/Arabic/system locale), accessibility including the Android virtual accessibility tree (`AccessibilityNodeProvider`, labels/roles/bounds/actions)/haptics/pull-to-refresh/reduce-motion, per-tab library profiles/default library, long-press library/shelf tab manage sheet, storage server status/delete-by-range, per-work/per-library refresh overrides with warm notification tap-through, Arabic RTL layout mirroring/translated overflow coverage, static launcher shortcuts, predictive Back, background offline page transfer after process kill, CBZ import auto-chapter, Work Detail action-sheet cleanup + External tracking Settings opt-in, Antigravity visual polish (M56), metadata-only source add + decluttered Work Detail (M57–M59), Blood v0.0.28 upgrade + community source/cookie/selector/CBZ hardening (M60), simplified phone Library + Home cleanup + Explore links + refined chapter icons (M61–M62). Remaining partials (manual TalkBack audit/focus order, deferred app-wide translations/widget font scaling) are tracked in design 17; current verified counts live in [measurements](measurements/README.md) and `AGENTS.md`.
- **Recent delivery summary (2026-12-27 → 2026-12-29):** the shared `redspine_client` shell is the single Web/Android UI (design 09 Phases 1–5; designs 10–13 UI polish: Obsidian & Crimson tokens, dark phone shell, foldable split inspector, reading-first Home, mobile navigation, accessibility-sized touch targets, notices/Undo and overlay sheets). Server/client feature work since then added the ordered chapter model and `media_kind`, CBZ ingest and page serving, declarative JSON/HTML source plugins (built-in public-domain Gutendex source, asura-scans JSON API, novgo-net HTML/AJAX source), declarative source filter sheets, cached source image proxy with LRU eviction, Mihon-style source browsing, online manga/webtoon and light-novel text chapter readers with seamless next-chapter auto-append, and fullscreen reader HUD/zoom bridge (design 14; remaining items in design 15). Android app updates now download, SHA-256-verify and open the installer in-app from the Options app panel, and IRC TLS certificate/hostname verification remains opt-in/off by default (set `irc_verify_tls=true` only when the IRC server supports verified TLS 1.2+). See [design 13](design/13-screen-catalog.md), [design 14](design/14-manga-and-light-novels.md), [design 15](design/15-unified-roadmap.md).
- **Verification status:** do not duplicate rolling test counts here. Run `bash scripts/verify-m2.sh` (see [Local build and verification](#local-build-and-verification-requires-blood-v0028)) for the current gate, and treat the latest `.github/workflows/ci.yml` run plus [measurements](measurements/README.md) as the recorded evidence. Recent milestone records: [M37 — shared client Android main shell](measurements/M37-merged-app-shell.md), [M38 — Android bridge retirement](measurements/M38-android-bridges-retirement.md), [M39 — dark phone UI Phase A + shared icons](measurements/M39-dark-phone-phase-a.md), [M40 — dark phone phases B–D](measurements/M40-dark-phone-phases-bcd.md), [M41 — Blood v0.0.25 upgrade](measurements/M41-blood-0.0.25-upgrade.md), [M42 — Blood v0.0.26 upgrade](measurements/M42-blood-0.0.26-upgrade.md), plus M43–M55 (reader performance/images, UX review, P3.2 default library/tab manage, P2.4 storage server status/delete-by-range, P3.8 refresh overrides/notification tap-through, RTL/shortcuts/predictive Back, P2.1 background offline transfer, M53 translations/a11y/hardware matrix, M54 testing polish/CBZ/reader/singleTask/soak, M55 Work Detail cleanup/external-tracking opt-in, M56 Antigravity visual review across phone/unfolded/desktop, M57 source add-to-library large payload + media-type delete copy, M58 metadata-only source add + delete refresh, M59 Work Detail declutter, M60 Blood v0.0.28 upgrade + community source/ingest hardening, M61 simplified mobile Library + Home quick access, M62 Home cleanup + Explore author/series/genre links + chapter action icons). Historical details and the earlier chronological verification log are preserved in [design 11 §12](design/11-visual-revamp-obsidian-crimson.md#12-implementation--verification-log-2026-12-27), designs 12–13 and the measurement files rather than repeated here.
- **CI / release workflows:**
  - `.github/workflows/ci.yml` — root workspace check/tests, client model tests, server live tests (offline gate), Android core tests + APK build, plus non-blocking public-network smoke; pinned Blood v0.0.29.
  - `.github/workflows/preview.yml` — builds, smoke-tests and uploads the `redspine-preview-bundle` artifact on every push/PR or manual dispatch.
  - `.github/workflows/release.yml` — builds Linux server/preview bundles + arm64 APK; generates and publishes `update.json` (version/versionCode/commit/APK URL/SHA-256) with every **`edge`** prerelease update (every `main` push) or tagged release (`v*`).
- **Still open / not production-ready:** full v1 acceptance on physical hardware and written TalkBack sign-off; PDF rotation/pinch zoom, PDF text selection/highlights/notes and TTS; cross-page EPUB selection/note-edit UI; fixed-layout EPUB and CBR; auto-download-ahead; camera ISBN scanner/Review scans, PDF reader polish and full Android offline catalog mirror; cover client-side crop/additional sizes; extra metadata providers (paid ISBNdb, audiobook/comic specialists, custom external HTTP provider plugins), edition-level re-enrichment UI and merged cross-provider rating; IRC SASL/auth and public-network live verification; watched inbox staging and CSV/JSON catalog export are implemented and tested; older emulator UX/reader E2E scripts still targeting retired UI. See [design 15](design/15-unified-roadmap.md), [design 05](design/05-android-app.md), [gap register](gap-register.md) and [README Current limits](../README.md#current-limits).

### Local build and verification (requires Blood v0.0.29)

```bash
export PATH=/path/to/blood-v0.0.29/bin:$PATH
blood pkg fetch
python3 scripts/check_agent_docs.py       # docs, pin, migration, env and artifact freshness check (also in CI)
bash scripts/verify-m2.sh                 # full local gate (public + Android; auto-detects ~/.cache/android-sdk)
REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 REDSPINE_SKIP_ANDROID=1 bash scripts/verify-m2.sh
bash scripts/preview.sh --reset           # local demo server + WebView
bash scripts/make-release.sh dist/release # build no-Blood Linux bundles
blood build --release redspine_cli.backup.main -o /tmp/redspine-backup
python3 scripts/backup_test.py --binary <server-binary> --port 18095 --backup-bin /tmp/redspine-backup
```

Android emulator runtime suites are separate (need an emulator/device): see comments at the top of `scripts/verify-m2.sh` and `packages/android/scripts/`. Phase 4 QA (`packages/android/scripts/phase4_runtime_test.py`) covers deep links, share-target, AniList fixture OAuth/tracker, background JobScheduler refresh + notification tap-through, per-work/per-library refresh overrides, 200% font, Spanish/Arabic locale + RTL layout/overflow screenshots, launcher shortcut targets, predictive Back, background offline page transfer after process kill, FLAG_SECURE and PIN app lock.

---

## Repository layout

```text
redspine/
├── README.md, AGENTS.md, DESIGN.md, SECURITY.md, OPERATIONS.md, THIRD_PARTY_NOTICES.md
├── .blood-version, workspace.blood, package.lock
├── Dockerfile, docker-compose.yml, .env.example, .dockerignore
├── .github/workflows/                ci.yml, preview.yml, release.yml
├── assets/                           redspine-logo.png / -256.png / .svg
├── plugins/                          opt-in declarative JSON/HTML source descriptors + README.md
├── packages/
│   ├── store/                        redspine_store (all SQLite migrations 1–24, FTS5 search, store helpers)
│   ├── sync-engine/                  redspine_sync_engine (pure-Blood sync state machine, HLC/op replay)
│   ├── epub/                         redspine_epub (pure-Blood EPUB parser, flow, layout, tracking)
│   ├── pdf-probe/                    redspine_pdf_probe (PDF probe + rasterizer backend abstraction)
│   ├── server/                       redspine_server (pkg/http, bsqlite, auth, ingest, sync, reading APIs, /view)
│   ├── client/                       redspine_client (shared modularized model + UI screens)
│   ├── web/                          redspine_web (ui.web wasm host bridge; tracks web/surface.wasm for bundle/smoke reproducibility)
│   ├── sync-store/                   redspine_sync_store (codec, persistence, replay, snapshot JSON)
│   ├── egress/                       redspine_egress (pure HTTP wire + URL/SSRF/redirect policy)
│   ├── egress_tls/                   redspine_egress_tls (OpenSSL FFI HTTPS + TLS stream)
│   ├── metadata/                     redspine_metadata (Open Library, Google Books, Hardcover & Goodreads/Amazon scrapers)
│   ├── cli/                          redspine_cli (root CLI wrappers for egress/metadata/PDF probe + native redspine-backup CLI)
│   └── android/                      Redspine Reader Android app + core model + C23/Vulkan host (tracks artifacts/redspine-android-debug.apk for release/QA evidence)
├── scripts/                          preview.sh, preview_seed.py, make-preview-bundle.sh, make-release.sh,
│                                     backup.py, backup_test.py, calibre_import.py, verify-m2.sh, check_agent_docs.py
├── spikes/                           historical M1 feasibility spikes + REPORT.md (zero production deps)
└── docs/
    ├── DEVELOPMENT.md                this file
    ├── agents/blood-reference.md     pinned Blood toolchain & language notes
    ├── agents/codebase-map.md        module-by-module map, cookbook & invariants for agents
    ├── benchmarks/                   synthetic benchmark harness & results
    ├── decisions.md, gap-register.md, ideas.md
    ├── measurements/                 M1-spikes.md … M62-home-explore-chapter-icons.md
    ├── design/                       01-product … 17-feature-ux-parity-roadmap
    └── research/                     01-library-managers … 23-blood-app-architecture-comparison-2026-12-31
```

---

## Design and research index

### Design (contract)

| Doc | What it settles |
|---|---|
| [01 — Product definition](design/01-product.md) | Living product contract (updated 2026-12-30): vision, Blood-first v0.0.28 stack, shared client/server/native-reader shape, current vs planned scope, signature flows, requirements, budgets, acceptance scenarios, open questions |
| [02 — Domain model](design/02-domain-model.md) | Work / Edition / Copy / Asset, metadata evidence and locks, genres/tags/collections, reading entities, invariants, worked examples; as-built deltas noted for asset-scoped reading state, metadata_lock, annotation/session fields (updated 2026-12-27) |
| [03 — Server architecture](design/03-server-architecture.md) | Living architecture contract (updated 2026-12-30): as-built workspace packages, Blood v0.0.28 stack, gap policy, bsqlite/SQL discipline, native security boundaries, actual storage paths/tables, durable subprocess jobs and acquisition, delivered vs remaining gaps, operations |
| [04 — Reading, progress and sync](design/04-reading-sync.md) | Living normative contract (updated 2026-12-27): canonical `epub_text`/`fixed_pages`, layout → visible ranges, evidence + masks, dwell rules (current fixed 2 s vs target setting), positions, annotations, ops log, snapshots/compaction/archive/epoch, fuzz plan, as-built package/NFC/PDF notes |
| [05 — Android app](design/05-android-app.md) | Living Android client contract (updated 2026-12-30): shared `redspine_client` main shell + native pairing/EPUB/PDF reader, platform/media bridges, offline scope, reader controls/PDFium/tracking, in-app update install, and CBZ/source/manga/LN chapter readers via server/shared client; local bsqlite mirror, scanner, stats, offline source chapters and share-intent intake marked deferred/open; spikes S1–S7 |
| [06 — Cataloging, metadata and acquisition](design/06-cataloging-and-acquisition.md) | Living cataloging/acquisition contract (updated 2026-12-27): as-built uploads/imports/auto-approve, metadata providers (Open Library/Google Books/Hardcover + optional Amazon/Goodreads) and limits, claims/locks, Calibre script, subprocess `acquire.irc` flow/security/retention, planned scanner/inbox/duplicate-center marked |
| [07 — API contract](design/07-api-contract.md) | As-built API contract (updated 2026-12-27): conventions/errors/auth/setup/pairing, works/WorkDetail + metadata/covers/copies, libraries/shelves, uploads/imports, reading/sync endpoints, options/acquisition, jobs/static/health/update.json, sync wire, compatibility; planned routes explicitly flagged |
| [08 — Roadmap and verification plan](design/08-roadmap.md) | Historical milestone/verification plan (older 2026-12-27 snapshot): M0–M6 ordering, spike-first M1 history, stop/go gates, tracks and original post-v1 candidates; current status and Done/TODO list live in design 15 and [Status and verification](#status-and-verification) |
| [09 — Shared Web/Android client and feature parity](design/09-shared-client-parity.md) | Shared `redspine_client` shell as Web + Android main view, platform detection/options adaptation, bearer-auth routes, native reader handoff, mobile layout, native upload/cover/download/share bridges, management audit and retirement of duplicate Android management screens (Phases 1–5 complete) |
| [10 — Dark and phone UI system](design/10-dark-phone-ui-system.md) | Historical system specification (Phases A–D implemented 2026-12-27; palette/component/tab details superseded by designs 11–13): original dark token palette/typography/spacing, motion, notices/Undo, overlay sheets, shared icons, phone navigation/insets/44pt targets, work detail tabs, dashboard readouts, copy rules and phased QA |
| [11 — Visual revamp: Obsidian & Crimson, multi-format & foldable UX](design/11-visual-revamp-obsidian-crimson.md) | Phases 1–4 implemented & verified (2026-12-27): Obsidian & Crimson token system, border reduction, bug/overflow fixes, retired Manage/Done mode, Books/Light Novels/Manga/Webtoons IA, 5-class foldable/adaptive layouts, Web Table/Bulk/Inspector/⌘K workbench, and native Android reader sanctuary with semantic typography, 5 themes, floating HUD, PDF dynamic fit/dimmer, and 2-column foldable spreads. Phase 5 multi-format readers were advanced by designs 14–15 (CBZ ingest, online manga/webtoon + LN text readers, paged RTL/LTR mode, EPUB/LN illustration lightbox); CBR and offline chapters remain open in design 15 |
| [12 — Professional polish plan from foldable & mobile mockups](design/12-professional-polish-plan.md) | Implemented & verified (2026-12-27): reading-first Home, two-column Home rail, foldable Library split inspector + cached WorkInfo fetch, Physical/Digital About cards, redesigned Explore/requests, warning badge tones and radius polish; locks 4 tabs, serif/sans identity, 4 WorkDetail tabs; defers Up Next/streak/media-kind catalog partitioning with reasons; implementation status + plan phases/acceptance |
| [13 — Screen, view and interaction catalog](design/13-screen-catalog.md) | Current implementation reference (2026-12-27): shells/breakpoints, every screen and overlay, navigation/Back order, responsive matrix, platform differences, shared states/copy rules, deliberate deferrals and verification commands |
| [14 — Manga, Webtoons & Light Novels architecture](design/14-manga-and-light-novels.md) | Locked product decisions (one Work with ordered chapters, `media_kind`), CBZ ingest, infinite-scroll manga/webtoon + LN text reader, declarative JSON/HTML source plugins and phased remaining work |
| [15 — Unified roadmap & gap analysis](design/15-unified-roadmap.md) | **Living current status and TODO source** (updated 2026-12-29): Grimmory + OpenBooks + Mihon + LNReader pillars, prioritized Tier 1–4 gaps, remaining source/reader/security/catalog items |
| [16 — Acquisition final audit](design/16-acquisition-audit.md) | Completed 2026-12-29 audit: worker subprocess/Landlock confinement, quarantine and retention TTL, persistent search pacing, IRC/DCC bounds, extraction/type validation, staging boundary, verification and accepted constraints |
| [17 — Feature/UX parity roadmap](design/17-feature-ux-parity-roadmap.md) | Detailed Mihon/LNReader feature and UX parity plan (Phases 1–4 implemented, emulator-verified; remaining TalkBack/hardware/translation partials tracked here) |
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
| [15 — Blood ecosystem update 2026-12-27](research/15-blood-ecosystem-2026-12-27.md) | Blood v0.0.25 release and breaking changes, Blood Bank/awesome-blood updates, Android host/UI tooling findings, Redspine v0.0.25 upgrade context |
| [16 — Blood ecosystem update 2026-12-28](research/16-blood-ecosystem-2026-12-28.md) | Blood v0.0.26 dev prep, Blood Bank 1,352 packages (sync-store/android core/client/web work), newest topic projects incl. `vinny/bloodread` CBZ reader and `dallas-ng/bsoup` CSS parser |
| [17 — Blood ecosystem update 2026-12-29](research/17-blood-ecosystem-2026-12-29.md) | Blood v0.0.26 released with breaking changes (applied in M42), Blood Bank 1,447 packages, refreshed `blood` skill and upgrade recipe/watch notes |
| [18 — Blood Android performance survey 2026-12-29](research/18-blood-android-performance-survey-2026-12-29.md) | Blood Android/reader performance survey (prefetch, scroll, image pipeline) applied in M46 |
| [19 — Blood ecosystem update 2026-12-30](research/19-blood-ecosystem-2026-12-30.md) | Blood v0.0.27 (and later v0.0.28) release/breaking changes, Blood Bank 1,563 packages and `redspine_cli` caps finding, new community projects (`openpanama`, `blood-cookie`, `bsoup`, `web-feeds`, `bloodfile`, `bloodread`) adopted/assessed in M60 |
| [20 — PsychoScript 0.22 fit 2026-12-30](research/20-psychoscript-0.22-fit-2026-12-30.md) | Feasibility spike for `anomalyco/psychoscript` v0.22.0 on Blood v0.0.28 as a confined tier-2 JS source plugin escape hatch |
| [21 — Blood ecosystem improvements 2026-12-30](research/21-blood-ecosystem-improvements-2026-12-30.md) | Simplifications adopted from first-party Blood 0.0.28 and community apps (`html.decode_entities`, scored fuzzy matching, `CorpusStats` search cache) plus recorded future opportunities |
| [22 — Blood ecosystem 2026-12-31](research/22-blood-ecosystem-2026-12-31.md) | Daily check: v0.0.28 pin current, dev-only changes, Blood Bank 1,660 packages and Redspine index status |
| [23 — anomalyco Blood app architecture comparison 2026-12-31](research/23-blood-app-architecture-comparison-2026-12-31.md) | Architecture comparison against blood-web, blood-p2p, switchblade, bloodshot, crypt, isocast and others: duplicated EPUB reader core, missing typed protocol package, monolithic client state/memoization, snapshot hydration, pure egress policy, batches and CI fitness gates |
| [24 — native Blood & performance opportunities 2026-12-31](research/24-native-blood-opportunities-2026-12-31.md) | Survey of remaining C/Java/JS/Python/FFI surface and prioritized pure-Blood replacements: Android JobServices and ImgQ policy, backup CLI, PDF text/TOC, typed client JSON, Web host.js, crypto/TLS ADR constraints |
| [25 — Blood-native libraries from GitHub 2027-01-01](research/25-blood-native-libraries-2027-01-01.md) | GitHub/ecosystem follow-up: Blood 0.0.29 release, DuoSRX/heme pure-Blood image engine, blood-security/noble-blood crypto, bloodstack-dbtools backup prior art, Android PdfRenderer/bloodread pattern, SSRF/TLS and HTML/UI packages mapped to note 24 opportunities |
| [26 — Community Blood package adoption decisions 2027-01-01](research/26-blood-adoption-decisions-2027-01-01.md) | Adopted pinned `blood-webp`/`blood-exif`/`whatwg-url`; evaluated/deferred `heme`, `blood-security`, `noble-blood`, `bloodstack-dbtools`; native backup CLI, typed client JSON and Android jobs-in-Blood evidence/decisions |
