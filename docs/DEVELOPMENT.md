# Development, architecture and verification

This document holds the engineering-facing material that used to live in the README: architecture and design details, Blood-specific policy, build and test commands, CI/release workflows, verification numbers, milestone status, repository layout and the design/research index. For product overview and download/usage instructions, see the [README](../README.md).

## Architecture and implementation notes

Redspine is built in **Blood** (pinned to **v0.0.23**, `.blood-version`; latest upstream release is **v0.0.24**, upgrade pending — see [research 13](research/13-blood-ecosystem-2026-12-26.md) and [research 07](research/07-blood-v0.0.19-release.md)):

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
- **Acquisition:** OpenBooks-style IRC search bot → DCC results → chosen file via DCC, with explicit env config, verified TLS via native FFI, DCC sender/address/port/size policy, safe extraction and staged import. The worker selects the first allowed result and stages it in Imports for manual review; Redspine hosts no content.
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

- **Design and research:** design docs 01–09, research notes 01–13, ADRs and gap register are written (latest: [research 13 — Blood ecosystem 2026-12-26](research/13-blood-ecosystem-2026-12-26.md)).
- **M1 spikes:** `bash spikes/run-all.sh` → **PASS=20, FAIL=0, SKIP=1**; combined integration scenario `INTEGRATION_OK`; evidence in [spikes/REPORT.md](../spikes/REPORT.md) and [M1-spikes.md](measurements/M1-spikes.md).
- **Product packages:**
  - `packages/server`: file-backed bsqlite server with Argon2id auth, sessions/CSRF, pairing/Bearer devices, catalog + FTS5 search, work edit/delete, resumable uploads → EPUB/PDF analysis → staged import review/approve/reject → content-addressed asset blobs, asset HEAD/Range/ETag download, durable `/api/v1/sync/*`, derived work reading/annotations/overview APIs, work detail with editions/copies/assets, `/view` hosting, OpenLibrary lookup with SQLite cache, provider claims/locks/metadata review, durable jobs (`metadata.enrich`, `cover.fetch`, `ingest.analyze`, `acquire.irc` with retry/backoff/cancel/run and a 500 ms ticker), cover pipeline (fetch, content-addressed storage, ETag/304 serving, server-side thumbnail/large JPEG variants, replace/remove/upload, embedded EPUB/PDF extraction, bounded retries), async analysis with conservative EPUB auto-approve, physical copy add/edit (`POST /works/{id}/copies`, `PATCH /copies/{id}`), borrower tracking (`lent_to`), IRC acquisition requests (`/api/v1/acquisition/requests`, migration 12) with TLS IRC search, DCC policy/download, safe extraction and inbox staging, and sync log compaction/archive (`POST /api/v1/sync/compact`, `GET /api/v1/sync/archive`, migration 13 `sync_archive`, materialized snapshot `state_json`, 410 cursor expiry), plus personal libraries/shelves CRUD and work membership, catalog facets/filters and persisted provider rating scores (migration 15).
  - `packages/client`: `redspine_client`, the shared Blood client model + UI screens used by the Web host and the Android app (Phases 1–5 verified: platform-adapted app shell, native reader handoff, app options/prefs/update state, shared skeleton, native upload/cancel/cover/download/share actions with mobile Read/Download/Share asset actions, management-action audit status; dark phone-first tokens/icons live in `theme.blood`/`icons.blood`, with phone shell/insets/44pt controls in design 10 Phase A (M39)).
  - `packages/web`: Blood wasm host wrapping `redspine_client` with the browser UI bridge (brand shell + system-font design system, host JS screen metadata/drawer/cover fallback/skip-link/drag-drop polish) — sidebar, Home dashboard with stat cards/Continue reading/shelf grid, Library cover grid/add/search plus `Filters & shelves` panel (personal libraries/shelves, automatic author/series/genre facets, persisted rating filters and sorts), setup/login, chunked upload, Imports review/edit/approve/reject with job state + auto-approve toggle, IRC acquisition request panel/list with cancel/retry and View import, work detail hero with reading/annotations, library/shelf membership toggles, metadata sources, row/stack cover panel, edit metadata, physical copy add/edit/lending, two-step delete, Jobs screen, Devices pairing/revoke + reading sync log stats/compact.
  - `packages/sync-store`: codec for all 11 sync ops, persistence, replay/conflict copies, paging/410, epoch 409, snapshot JSON, sync archive/compaction with materialized state and cursor expiry.
  - `packages/egress`: OpenSSL FFI HTTPS + raw TLS stream with chain/hostname verification, no plaintext fallback.
  - `packages/metadata`: ISBN-10/13 validation + OpenLibrary and Google Books search/ISBN adapters, cover URLs, optional Google Books API key and combined lookups with per-provider fallback.
  - `packages/android`: native pairing (unpaired/auth lost), Keystore-encrypted token, HTTPS with platform trust/optional CA, offline EPUB reader with TOC/search/bookmarks/highlights/notes/annotations, PDF via PDFium + Vulkan with outline contents/text search/zoom-pan, dwell-gated sync/resume/outbox with compacted-log retention indicator; signed arm64 APK with a tiny Java `RedspineActivity` host bridge (`classes.dex`, no Java UI) for SAF document/cover picking, MediaStore download save and share chooser. **Main view is the shared `redspine_client` shell** with bearer-token outbox, external covers, platform-adapted Read/Continue native reader handoff, Android Options app panel (reader appearance, update check/open download via edge `update.json`, Unpair device), and shared upload/cover/download/share actions wired to the native media bridges; the superseded native Catalog/Reading/Settings UI is retired.
  - `scripts/`: standard-library operations — `backup.py` (online SQLite+blob backup/verify/restore), `calibre_import.py` (read-only Calibre migration via the public API with idempotency journal), release bundle/preview builders.
- **Latest verification (Phases 4–5, 2026-12-27, Blood v0.0.23):** `REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 bash scripts/verify-m2.sh` **PASS=22 FAIL=0** — server **23/23**, sync-store **11/11**, metadata **8/8**, egress **3/3**, live contract **78/78**, live sync **84/84**, live ingest **90/90**, live acquire **31/31**, local TLS **21/21**, backup **22 checks**, Calibre **18 checks**, shared-client model **56/56**, Android core **45/45**, real-browser smoke OK, signed APK built (versionCode 1082). Android emulator UX runtime **75/75** (`UX_RUNTIME_OK checks=75 passed=75`) covering shared main Home/Library, platform-adapted Read/Continue → native EPUB/PDF reader and return, Options app prefs/update check + server option keys/toggles, Devices bearer pairing code/revoke/sync compact, native document picker upload + cancel, cover upload, MediaStore download + share chooser, metadata claims/locks, two-step delete, IRC acquisition selection/staged import and Unpair → native pairing; evidence `packages/android/evidence/ux/shots/01..35`. See [design 09](design/09-shared-client-parity.md), [M38](measurements/M38-android-bridges-retirement.md), [M37](measurements/M37-merged-app-shell.md) and [M36](measurements/M36-shared-client-android.md).
- **Blood upgrade pending:** pinned v0.0.23; upstream **v0.0.24** (2026-12-26T19:17Z) needs a dedicated migration/upgrade commit (135 rewrite rules, ownership/API breaks, refreshed vendored UI/Android host). See [research 13](research/13-blood-ecosystem-2026-12-26.md).
- **CI / release workflows:**
  - `.github/workflows/ci.yml` — root workspace check/tests, client model tests, server live tests (offline gate), Android core tests + APK build, plus non-blocking public-network smoke; pinned Blood v0.0.23.
  - `.github/workflows/preview.yml` — builds, smoke-tests and uploads the `redspine-preview-bundle` artifact on every push/PR or manual dispatch.
  - `.github/workflows/release.yml` — builds Linux server/preview bundles + arm64 APK; generates and publishes `update.json` (version/versionCode/commit/APK URL/SHA-256) with every **`edge`** prerelease update (every `main` push) or tagged release (`v*`).
- **Still open / not production-ready:** Dynamic window-inset query/IME and touch-target polish, older pre-M28 reader E2E script coordinates beyond shared-shell updates, PDF rotation/pinch zoom, PDF highlights/notes, cross-page selection/note-edit UI, Android physical-device testing, cover client-side crop/extra sizes, additional metadata providers, and richer acquisition. Blood v0.0.23 → v0.0.24 upgrade. See [design 09](design/09-shared-client-parity.md), [measurements](measurements/README.md) and [gap register](gap-register.md).

### Local build and verification (requires Blood v0.0.23)

```bash
export PATH=/path/to/blood-v0.0.23/bin:$PATH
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
    ├── design/                       01-product … 09-shared-client-parity
    └── research/                     01-library-managers … 13-blood-ecosystem-2026-12-26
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
