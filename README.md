# Redspine

<p align="center">
  <img src="assets/redspine-logo-256.png" alt="Redspine logo: a book with a crimson spine" width="170">
</p>

> [!WARNING]
> **Personal test project — no guarantees.** Redspine is a random experiment built to try **Blood**; it is not production software. There is no guarantee of maintenance, compatibility, security or fitness for any purpose, and the project may be changed, paused or abandoned at any time. Use at your own risk.

**Redspine** is a self-hosted library of record plus a native Android reader that knows what you have actually read — built as a real-world test of **Blood**.

> **Naming note:** Redspine is the chosen name (Dec 2026). Code, package names, binaries, scripts, environment variables, docs and examples use Redspine / redspine; `docs/research/08-blood-community-ecosystem.md` is kept as the historical research note that led to the name change.

> **Status:** working prototype, 2026-12-23. Design docs 01–08, research notes 01–08, ADRs and the gap register are in place. The Blood server (auth, catalog/FTS5, upload/ingest-to-asset, durable sync, reading/annotations views, OpenLibrary lookup, web admin hosting), Blood wasm admin, OpenSSL TLS egress, Android EPUB reader with progress/highlight sync, and the M1 spike suite are implemented and verified on synthetic/small fixtures — see [docs/measurements](docs/measurements/README.md) and `scripts/verify-m2.sh`. **Blood is pinned to v0.0.19** (`.blood-version`, early pre-alpha; see [docs/research/07-blood-v0.0.19-release.md](docs/research/07-blood-v0.0.19-release.md)). Missing pieces are built in Blood or ported; Rust/Rune remain donor/fallback only (ADR-005/014/016). This is still a personal test project, not production software.

---

## What it is

Redspine is two programs and one library, all in Blood:

- **Redspine server** — a small, efficient, self-hosted Blood server: `pkg/http` for the JSON API, `bsqlite`/`sql.sqlite` (pure-Blood SQLite 3 with WAL, transactions and external-content FTS5) for storage, content-addressed blobs, durable in-process jobs, and an embedded **Blood Web** admin built with `pkg/ui`/`ui.web`. It runs behind Caddy/nginx for TLS.
- **Redspine Reader (Android)** — a Blood app using Blood's own retained GPU UI (`pkg/ui` + `ui.android` + C23/Vulkan/JNI NDK host): offline library, ISBN scanning for physical books, share-to-import for ebooks, and a Blood-native reader for reflowable EPUB 2/3 and rasterized PDF.
- A shared Blood workspace (`core`, `text`, `xhtml`, `api`, `store`, `reader`, `ui`, `web`, `android`, `server`, `acquire`, `ffi`) keeps server, web and app on one type system, one text model and one test suite.

### The three promises v1 must keep

1. **Adding is faster than not cataloging.** A physical book is scan → confirm → saved, with offline scanning and duplicate feedback. An ebook dropped in the inbox or shared to the app is hashed, analyzed, deduplicated, enriched in the background and made readable without typing metadata.
2. **The catalog matches reality.** Work → Edition → Copy → Asset makes physical copies, multiple printings and ebook files first-class. Owning the paperback *and* the EPUB is normal, not a duplicate.
3. **Read means read.** Progress is **evidence of content actually visible in the reader**, not the furthest place reached. Jumping from page 10 to page 300 adds no read pages. PDF uses pages; reflowable EPUB uses a render-independent text model because its “pages” change with font and screen. `finished` is always explicit.

---

## At a glance

```text
┌──────── Blood Android app (pkg/ui android + Blood reader) ────────────┐
│ Library · platform scanner/import bridges · offline reader · sync     │
└──────────────────────────────────┬────────────────────────────────────┘
                                   │ HTTPS /api/v1
┌──────────────────────────────────▼────────────────────────────────────┐
│ Redspine server (Blood: pkg/http · bsqlite WAL+FTS5 · content blobs)   │
│ Catalog · Metadata · Ingest · Search · Reading & Sync · Jobs · Auth    │
│ /admin: Blood Web admin (pkg/ui web wasm; Server-HTML fallback)        │
└───────┬────────────────────────────────────┬──────────────────────────┘
        │ HTTPS via native TLS FFI           │ local RPC, off by default
  metadata providers                   ┌─────▼─────────────────────────┐
  (Open Library, Google Books,         │ redspine acquire-worker       │
   Hardcover, …)                       │ (Blood) IRC + DCC + extraction│
                                       └───────────────────────────────┘
        reverse proxy (Caddy/nginx) terminates TLS in front of the server
```

- **Blood-first, with a gap register:** every missing piece follows **build in Blood → port from Rust/other → wrap an audited/necessary native library via FFI only when needed** ([ADR-014](docs/decisions.md#adr-014--gap-policy-build-in-blood--port--audited-ffi), [gap register](docs/gap-register.md)). Initial gaps: tolerant XHTML/CSS parser, FTS5 BM25 ranking, outbound native TLS, audited KDF FFI, PDF rasterization, Blood Web admin host, Android host packaging + camera/SAF/share/Keystore/a11y bridges, HTTP edge features.
- **Blood v0.0.19 verified:** checksum-matched Linux archive, working compiler (`blood 0.0.19`), fast hello build (~0.4 s), pinned package fetch, a passing pure-Blood FTS5 probe and a passing `@derive(http.Api)` loopback probe. Blood is **early pre-alpha**: unaudited crypto/TLS, ownership-checker gaps, no backward compatibility before 1.0, private-CI non-reproducible archives. See [research 07](docs/research/07-blood-v0.0.19-release.md).
- **Security boundary:** inbound TLS terminates at Caddy/nginx; outbound TLS (providers, IRC) and password/token KDF use audited native libraries through Blood FFI (`libsodium`/`argon2`, OpenSSL/BoringSSL); Blood's `std.crypto.Argon2` is exercised as a test/dev layer, and no Blood TLS is used in production paths ([ADR-015](docs/decisions.md#adr-015--security-boundary-reverse-proxy-tls--native-audited-kdftls-egress)).
- **Reading truth:** canonical coordinate spaces at ingest — pages for PDF, deterministic `epub_text_v1` code points for reflowable EPUB. The **Blood-native reader** lays out EPUB itself, so every laid-out text run carries its exact canonical range; visible ranges come from our layout (no WebView, DOM or JS bridge). Navigation sends only `position.update`; content that stays visible for a dwell threshold emits `read.evidence`. Evidence is append-only; unread/reset masks hide older evidence; per-field LWW handles annotations and reading state; every device keeps its own resume position.
- **Sync:** per-user append-only ops log with monotonic `seq`, idempotent batched push, cursor pull, snapshots/compaction, HLC ordering and a `log_epoch` that survives backup restores. Shared catalog changes use a separate `catalog_seq` log.
- **Web admin + Android UI in Blood:** `pkg/ui` web (wasm + JS host) at `/admin`; Android via `ui.android` + the C23/Vulkan/JNI `NativeActivity` host. Both are spikes first (S5/S4): Android host packaging, platform services and accessibility, and Web host maturity are the main unknowns. If S4/S5 proves irrecoverable, Rune may be used **only for that UI shell** after explicit owner approval ([ADR-016](docs/decisions.md#adr-016--blood-pkgui-first-for-web-and-android-ui-rune-only-as-gated-fallback)); server, core, sync and reader stay Blood.
- **v1 reader scope (Rune-free, Blood-native trade-off):** reflowable EPUB 2/3 with a documented text-centric style subset (paragraphs, headings, emphasis, lists, blockquotes, basic tables, images, links/footnotes; paginated/scroll; themes/typography; TOC; in-book search; bookmarks; highlights/notes) and page-faithful rasterized PDF (fit/zoom/pan, TOC, bookmarks, page-exact progress; no PDF text search/annotations/TTS). Fixed-layout EPUB, CBZ/CBR comics, PDF annotations/search/TTS and TTS/dictionaries are post-v1. No Readium/Kotlin reader.
- **Acquisition:** OpenBooks’ workflow (IRC search bot → DCC result list → chosen file via DCC) is rebuilt as an optional separate Blood helper process with explicit user configuration, verified TLS via native FFI, DCC address policy, rate limits, quarantine and staged import. Off by default; Redspine hosts no content.
- **Rust/Rune roles:** donor/port source for missing pieces (HTML parsing, text-layout/selection ideas, test oracles) and a gated UI fallback. No Rust/Rune dependency in the baseline build or runtime.

---

## Documents

### Design (the contract)

| Doc | What it settles |
|---|---|
| [01 — Product definition](docs/design/01-product.md) | Vision, Blood-first reference stack, scope/non-goals, signature flows, requirements, budgets, v1 acceptance scenarios, open product questions |
| [02 — Domain model](docs/design/02-domain-model.md) | Work / Edition / Copy / Asset, metadata evidence and locks, genres/tags/collections, reading entities, invariants, worked examples |
| [03 — Server architecture](docs/design/03-server-architecture.md) | Blood workspace and packages, stack (`pkg/http`, bsqlite, `pkg/ui`, …), gap policy, bsqlite/SQL discipline, native security boundaries, storage, jobs, testing, risks |
| [04 — Reading, progress and sync](docs/design/04-reading-sync.md) | Canonical `epub_text` / `fixed_pages` spaces, Blood-native layout → visible ranges, evidence + masks, dwell rules, per-device positions, annotations, ops log, snapshots, compaction, epoch, fuzz plan |
| [05 — Android app](docs/design/05-android-app.md) | Blood + `pkg/ui` Android host, platform bridges, local bsqlite mirror, sync engine, screens, Blood-native EPUB/PDF reader, spikes S1–S7 |
| [06 — Cataloging, metadata and acquisition](docs/design/06-cataloging-and-acquisition.md) | Fast physical add, upload/inbox pipeline, provider adapters and quotas, field precedence, classification, Calibre import, OpenBooks mechanics, safe Blood helper, legal/public-domain alternatives |
| [07 — API contract](docs/design/07-api-contract.md) | Conventions, device auth + web admin login/cookie/CSRF, catalog, scans, uploads/imports, sync wire summary, acquisition endpoints, jobs/admin, compatibility rules |
| [08 — Roadmap and verification plan](docs/design/08-roadmap.md) | Blood-first milestones M0–M6, spike-first M1 (S4/S5/S1–S3, D1/N1), stop/go gates, cross-cutting tracks, post-v1 candidates |
| [Gap register](docs/gap-register.md) | Living table of Blood gaps and how each is built, ported or wrapped (with validation and removal triggers) |
| [Decisions (ADRs)](docs/decisions.md) | Sixteen recorded decisions with context, consequences and status |

### Research (the evidence)

Notes 01–06 were written before the Blood-first pivot; they remain evidence for prior art, sync design, metadata/OpenBooks, Blood release status and Rune fallback knowledge. Note 07 is the live Blood v0.0.19 release investigation.

| Doc | What it found |
|---|---|
| [01 — Library managers](docs/research/01-library-managers.md) | Calibre/CWA/Kavita/Komga/Audiobookshelf/BookLore/Grimmory/BookOrbit, consumer catalogers and Work/Edition/Copy projects: physical books, metadata provenance and per-locator read sets are the gaps |
| [02 — Android readers](docs/research/02-android-readers.md) | Readium Kotlin 3.4.0 deep-dive, reader app UX comparison, locator/progress mechanics, PDF caveats, spike ideas. *Not the chosen engine; reader UX findings remain useful.* |
| [03 — Acquisition and metadata](docs/research/03-acquisition-and-metadata.md) | OpenBooks end-to-end mechanics and risks, legal acquisition sources, provider quotas/terms, identifier priority, subject vocabularies |
| [04 — Sync and progress](docs/research/04-sync-and-progress.md) | KOSync/OPDS Progression/CWA/Kavita/Audiobookshelf/Komga/Hardcover/StoryGraph compared; six progress models; recommended evidence + canonical intervals + masks model; protocol sketch and fuzz matrix |
| [05 — Blood readiness](docs/research/05-blood-readiness.md) | Pre-release Blood status and gate framework (historical release status superseded by notes 06/07) |
| [06 — Rune platform assessment](docs/research/06-rune-platform.md) | Rune targets, Android host/built-ins, Web target/CSP/Wasm, missing pieces — now fallback/donor knowledge only |
| [07 — Blood v0.0.19 release assessment](docs/research/07-blood-v0.0.19-release.md) | Live release investigation: source/archives/checksums, hands-on compiler/FTS5/HTTP-derive probes, package coverage (bsqlite, http, Argon2, zip/xml/pdf/ui), gap inventory, gate/security findings |
| [08 — Blood community ecosystem](docs/research/08-blood-community-ecosystem.md) | Overnight GitHub survey (2026-12-23): community Blood projects, upstream post-release fixes/issues, reusable MIT parsers/layout/PDFium donors, isolation/crash-test patterns, naming and tooling lessons |

---

## Decisions waiting on you

Blood-first and Blood `pkg/ui` as primary UI are settled by your direction. These product choices still have defaults:

| # | Question | Current default |
|---|---|---|
| 1 | Final product/repo name and Android application ID | Name: **Redspine** (chosen Dec 2026); Android application ID still placeholder `dev.luis.redspine` |
| 2 | Confirm reader v1 scope | Reflowable EPUB 2/3 (documented style subset) + rasterized PDF; fixed-layout EPUB, CBZ/CBR, PDF text annotations/search/TTS and TTS are post-v1 |
| 3 | Security boundary for v1 | Reverse-proxy TLS; audited native KDF + outbound TLS via FFI; Blood `std.crypto.Argon2` layer for tests/dev (ADR-015) — confirm this is acceptable for a Blood test project |
| 4 | UI fallback rule | Blood `pkg/ui` web/Android; if S4/S5 is irrecoverable, Rune only for that UI shell after your explicit approval (ADR-016) |
| 5 | Single owner vs household UI in v1 | Data model carries `user_id`; single-owner UI first |
| 6 | IRC downloads: auto-import? | Manual staged import by default; opt-in auto-approve per format |
| 7 | Metadata provider keys | Open Library works without a key; Google Books key and optional Hardcover token configured in server secrets |
| 8 | Existing Calibre library to import? | Read-only importer is v1 requirement SVR-15 |

More detail in [product doc §8](docs/design/01-product.md#8-open-product-questions). Open questions/risks are tracked in each doc and in the [gap register](docs/gap-register.md).

---

## Status and next steps

- **Design and research:** design docs 01–08, research notes 01–08, ADR log and gap register are written. The chosen product name is **Redspine** (research note 08 explains the rename).
- **M1 spikes (verified):** `bash spikes/run-all.sh` → **PASS=20, FAIL=0, SKIP=1** (S4 runtime skipped by default; separately verified on an Android 15 emulator); combined integration scenario prints `INTEGRATION_OK`. Evidence: [spikes/REPORT.md](spikes/REPORT.md), [docs/measurements/M1-spikes.md](docs/measurements/M1-spikes.md).
- **M2–M4 product slice (verified 2026-12-23):**
  - `packages/server`: file-backed bsqlite server with libsodium Argon2id auth, sessions/CSRF, pairing/Bearer devices, catalog + FTS5 search, work edit/delete, resumable uploads → EPUB/PDF analysis → staged import review/approve/reject → content-addressed asset blobs, asset HEAD/Range/ETag download, durable `/api/v1/sync/*` (push/pull/snapshot/catalog/status), derived work reading/annotations/overview APIs, work detail with editions/copies/assets, `/admin` hosting, OpenLibrary metadata lookup with SQLite cache (hit/miss headers), provider claims/locks/metadata review, a durable job queue (`metadata.enrich`, `cover.fetch` and background `ingest.analyze` with retry/backoff/cancel/run APIs and a 500 ms in-process worker ticker), a cover image pipeline (allowlisted provider cover fetch, content-addressed storage, ETag/304 authenticated `/api/v1/images/{id}/cover` serving, cover fields on work responses, interactive replace/remove/provider-fetch/upload endpoints, embedded EPUB/PDF cover extraction on import, and bounded `cover.fetch` retry jobs with exponential backoff), async upload analysis with conservative EPUB auto-approve, and physical copy add/edit endpoints (`POST /works/{id}/copies`, `PATCH /copies/{id}`).
  - `packages/web`: Blood wasm admin (zero imports, strict CSP) wired to the real API — Grimmory/BookOrbit-inspired shell with a persistent left sidebar (Home, Library, Imports, Jobs, Devices, user card), Home dashboard (stat cards, Continue reading shelf, Recently added cover grid, quick actions), Library cover-card grid with real fetched covers (placeholder covers when none) and search/toggleable Add book panel, setup/login cards, upload with chunked bridge, imports review/edit/approve/reject, work detail with synced reading progress/annotations, continue-reading overview, two-step delete, metadata lookup filling the Add form, a work-detail Metadata sources panel (claims with provenance, accept claim, lock/unlock, re-enrich), a work-detail Cover panel (preview, replace from allowlisted URL, fetch from providers, remove), a Jobs screen (run queued, cancel, retry), auto-approve upload toggle with awaiting-analysis polling and import job-state display, a local cover image upload picker + Upload cover file action on work detail, an Edit work metadata form on work detail (title/subtitle/authors via PATCH), physical copy add/edit (ownership, condition, location, notes, lent-to borrower with auto-clear on return) with notes on copies, and a Devices screen to create pairing codes and revoke paired readers.
  - `packages/sync-store`: strict codec for all 11 sync ops, transactional persistence, replay/conflict copies, pull paging/410, epoch 409, snapshot personal JSON.
  - `packages/egress`: OpenSSL FFI HTTPS + raw TLS stream with chain/hostname verification and no plaintext fallback (Linux x86-64).
  - `packages/metadata`: ISBN-10/13 validation + OpenLibrary search/ISBN parsing + covers, wired to `GET /api/v1/metadata/lookup`.
  - `packages/android`: product app pairs via code, stores/reuses a Keystore-encrypted Bearer token, connects over HTTPS (platform certificate + hostname verification, optional explicit CA file), renders real catalog, downloads and reads EPUBs with reflowable pagination, contents (nav/NCX/heading TOC), in-book search, page bookmarks and line-based highlight/note annotations, and reads PDFs (MVP fixed pages) with on-device PDFium rasterization + a Vulkan image pass, followed by dwell-gated evidence/position sync + resume + persistent outbox. APK builds arm64-v8a signed, no DEX, with pinned `libpdfium.so`.
- **Verification:** offline CI gate (`REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 REDSPINE_SKIP_ANDROID=1 bash scripts/verify-m2.sh`) passes **18/18**; full local run passes **21/21** (adds public metadata/TLS checks and Android tests + APK build); Android runtime suites pass **57/57** (pairing/catalog), **82/82** (EPUB reader/annotations/bookmarks/contents/search), **37/37** (PDF fixed-pages reader) and **41/41** (HTTPS/TLS + Keystore) on an API 35 emulator, with **29/29** Android core tests; Web VM tests **34/34** and real-browser smoke OK (dashboard/sidebar, library grid with covers, manual work metadata edit, physical copy add/edit, work cover replace/fetch/remove/local-upload, metadata panel + Jobs screen, auto-approve toggle + async ingest job state); server tests **17/17**, live ingest **90/90**, live sync **63/63**. Benchmark: ~118.8 EPUB ingests/s, p50 7.64 ms/book ([docs/measurements/M3-ingest.md](docs/measurements/M3-ingest.md)).
- **CI:** `.github/workflows/ci.yml` runs workspace check/tests, web build/tests, server live tests (offline gate), Android core tests + APK build, plus a non-blocking public-network smoke job, using pinned Blood v0.0.19 (`.blood-version`). `.github/workflows/preview.yml` builds, smoke-tests and uploads the downloadable `redspine-preview-bundle` (real server + Web admin + demo fixtures) for feedback.
- **Still open / not production-ready:** PDF zoom/pan/rotation, PDF TOC and text search, cross-page selection/note-edit UI, Android soft-keyboard IME polish, resized cover variants and client-side crop/resize, additional metadata providers (Google Books/Hardcover), acquisition IRC worker, sync compaction/archive, physical-device Android checks. See [docs/measurements](docs/measurements/README.md) and the gap register.

### Quick preview (server + web admin)

For fast feedback on the real server and Web admin, run:

```bash
bash scripts/preview.sh
```

It builds the Blood server if needed, serves the real Web admin at `http://127.0.0.1:8090/admin/`, seeds an EPUB, a PDF and a catalog-only work, and prints the demo login (`demo` / `redspine-demo`) and a single-use Android pairing code. Use `--reset` for a fresh library or `--smoke` for a CI-style health/admin check. The **Preview bundle** GitHub Actions workflow builds the same thing as a downloadable `redspine-preview-bundle` artifact (self-contained `redspine-server` + `web/` + fixtures + `./scripts/preview.sh`), smoke-tests it, and uploads it on every push/PR or manual dispatch; extract it and run `./scripts/preview.sh` with no Blood toolchain required. See `.github/workflows/preview.yml` and `scripts/preview.sh`.

### Backup and restore

Redspine ships a dependency-free (Python 3 stdlib) backup helper for the server data directory (`redspine.db` + `blobs/`, the layout used by `scripts/preview.sh`):

```bash
# online-consistent snapshot via SQLite's backup API; the server can stay running during backup
python3 scripts/backup.py backup --data-dir .preview/data --out .preview/backups/latest
python3 scripts/backup.py verify --backup .preview/backups/latest
# stop the server, then restore into a fresh directory (or pass --force to replace an existing one)
python3 scripts/backup.py restore --backup .preview/backups/latest --data-dir .preview/data-restored
```

The backup contains `redspine.db`, `blobs/` (uploads and covers) and a `manifest.json` with SHA-256 checksums and blob count; `verify` re-checks every checksum, SQLite `integrity_check` and unlisted files, and `restore` refuses non-empty targets without `--force` and cleans stale WAL/SHM files. `scripts/backup_test.py` covers online backup, tamper detection, restore into a fresh directory and reading back assets/covers from a restarted server (22 checks, part of `scripts/verify-m2.sh`). See [docs/measurements/M14-backup-restore.md](docs/measurements/M14-backup-restore.md).

## Repository layout (current)

```text
redspine/
├── README.md, THIRD_PARTY_NOTICES.md, .blood-version, workspace.blood, package.lock
├── .github/workflows/ci.yml         pinned Blood v0.0.19 CI (core/server/web, Android, public smoke)
├── assets/                          redspine-logo.png / -256.png / .svg
├── packages/
│   ├── server/                      redspine_server (pkg/http, bsqlite, auth, ingest, sync, reading APIs, /admin)
│   ├── web/                         redspine_web (pkg/ui + ui.web wasm admin)
│   ├── sync-store/                  redspine_sync_store (codec, persistence, replay, snapshot JSON)
│   ├── egress/                      redspine_egress (OpenSSL FFI HTTPS + TLS stream)
│   ├── metadata/                    redspine_metadata (OpenLibrary adapter)
│   └── android/                     Redspine Reader Android app + core model + copied C23/Vulkan host
├── scripts/verify-m2.sh             one-shot local verification
├── spikes/                          M1 feasibility spikes (S1+S2, S3, S4, S5, D1, N1, A1, S6) + integration + run-all.sh + REPORT.md
└── docs/
    ├── decisions.md, gap-register.md
    ├── measurements/                M1-spikes.md, M2-product.md, M3-ingest.md, M4-reader.md
    ├── design/                      01-product … 08-roadmap
    └── research/                    01-library-managers … 08-blood-community-ecosystem
```

No project license has been chosen yet. Third-party components and tooling are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).