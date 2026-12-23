# Redspine

<p align="center">
  <img src="assets/redspine-logo-256.png" alt="Redspine logo: a book with a crimson spine" width="170">
</p>

> [!WARNING]
> **Personal test project — no guarantees.** Redspine is a random experiment built to try **Blood**; it is not production software. There is no guarantee of maintenance, compatibility, security or fitness for any purpose, and the project may be changed, paused or abandoned at any time. Use at your own risk.

**Redspine** is a self-hosted library of record plus a native Android reader that knows what you have actually read — built as a real-world test of **Blood**.

> **Naming note:** Redspine is the chosen name (Dec 2026). Many code identifiers, package names, docs and examples still use the earlier placeholder `Sanguine` / `sanguine` until the rename is completed.

> **Status:** design phase, 2026-12-22. These are design documents and research notes; no product code exists yet. **Blood is the first choice for the server, web admin and Android app** (`pkg/http`, `bsqlite`/`sql.sqlite`, `pkg/ui` web + Android, `pkg/zip`, `pkg/image`, …), pinned initially to **Blood v0.0.19** (released 2026-12-22, early pre-alpha). Whatever Blood lacks is **built in Blood or ported** from Rust/other languages; Rust and Rune remain donor code and a gated UI fallback only — not a runtime baseline. See [ADR-005](docs/decisions.md#adr-005--blood-first-reference-implementation-rustrune-are-donorfallback-only), [ADR-014](docs/decisions.md#adr-014--gap-policy-build-in-blood--port--audited-ffi) and [ADR-016](docs/decisions.md#adr-016--blood-pkgui-first-for-web-and-android-ui-rune-only-as-gated-fallback).

---

## What it is

Sanguine is two programs and one library, all in Blood:

- **Sanguine server** — a small, efficient, self-hosted Blood server: `pkg/http` for the JSON API, `bsqlite`/`sql.sqlite` (pure-Blood SQLite 3 with WAL, transactions and external-content FTS5) for storage, content-addressed blobs, durable in-process jobs, and an embedded **Blood Web** admin built with `pkg/ui`/`ui.web`. It runs behind Caddy/nginx for TLS.
- **Sanguine Reader (Android)** — a Blood app using Blood's own retained GPU UI (`pkg/ui` + `ui.android` + C23/Vulkan/JNI NDK host): offline library, ISBN scanning for physical books, share-to-import for ebooks, and a Blood-native reader for reflowable EPUB 2/3 and rasterized PDF.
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
│ Sanguine server (Blood: pkg/http · bsqlite WAL+FTS5 · content blobs)   │
│ Catalog · Metadata · Ingest · Search · Reading & Sync · Jobs · Auth    │
│ /admin: Blood Web admin (pkg/ui web wasm; Server-HTML fallback)        │
└───────┬────────────────────────────────────┬──────────────────────────┘
        │ HTTPS via native TLS FFI           │ local RPC, off by default
  metadata providers                   ┌─────▼─────────────────────────┐
  (Open Library, Google Books,         │ sanguine acquire-worker       │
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
- **Acquisition:** OpenBooks’ workflow (IRC search bot → DCC result list → chosen file via DCC) is rebuilt as an optional separate Blood helper process with explicit user configuration, verified TLS via native FFI, DCC address policy, rate limits, quarantine and staged import. Off by default; Sanguine hosts no content.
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
| 1 | Final product/repo name and Android application ID | Name: **Redspine** (chosen Dec 2026); Android application ID still placeholder `dev.luis.sanguine` |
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

- **Done:** design docs 01–08, research notes 01–07, ADR log, gap register v0; **all eight M1 spikes implemented in parallel and combined** in a root Blood workspace (`workspace.blood`, 18 pinned deps) with a headless integration package.
- **M1 result (verified):** `bash spikes/run-all.sh` → **PASS=20, FAIL=0, SKIP=1** (run-all skips Android runtime by default); combined scenario prints `INTEGRATION_OK`. The S4 APK runtime was verified separately on an Android 15 API 35 emulator (see M2 progress). Full evidence: [spikes/REPORT.md](spikes/REPORT.md) and [docs/measurements/M1-spikes.md](docs/measurements/M1-spikes.md).
  - Headlines: N1 HTTP/auth 9 tests + 28 live checks, ~18k req/s sequential at ~7.3 MB RSS; D1 5k works/10k copies seeded in 3.75 s, search p95 22.4 ms (target ≤50 ms); S4 signed 1.02 MB arm64 NativeActivity APK with no DEX (runtime untested); S5 Blood wasm admin ran login→catalog→sign-out in headless Firefox + fallback smoke; S3 PDFium FFI rendered real PDFs (595×842 RGBA, ~0.32 ms warm); S1+S2 31 tests (704-code-point EPUB, jump-to-end zero evidence, reflow/selection goldens); S6 21 tests with 8-seed × 5-device convergence; A1 23 tests + mock IRC/DCC E2E.
- **Not yet done / blocked:** Android on-device runtime + platform bridges (IME/a11y/Keystore/SAF/share/camera), WebGPU/headed browser + real API wiring for the wasm admin, live TLS proxy/egress FFI, D1+N1+S6 product wiring, reader `pkg/ui` shaping/fonts/NFC/CSS/corpus, PDF on Android, live IRC.
- **M2–M4 progress (verified 2026-12-23):** file-backed bsqlite server with libsodium Argon2id auth, catalog/FTS5, pairing/devices, upload→EPUB/PDF ingest→staged review→approve→asset pipeline (content-addressed blobs, Range/HEAD asset download), durable `/api/v1/sync/*`, derived reading/annotations/overview APIs, OpenLibrary metadata lookup over OpenSSL TLS egress, and the wired Blood wasm admin (setup/login, catalog add/search, upload, imports review/approve/reject, work detail, metadata lookup fill). Android app pairs with the real server, renders the real catalog, downloads and reads uploaded EPUBs with reflowable pagination, dwell-gated evidence/position sync, resume and offline outbox retry. One-shot checks: `bash scripts/verify-m2.sh` → **M2_CHECKS PASS=20 FAIL=0** (10 sync-store, 14 server, 3 egress, 3 metadata, 25 web VM, 24 Android core tests; 24–26 TLS live, 78 server contract, 62 ingest live, 63 sync live, 11 metadata live checks; real-server browser smoke; Android APK build). Android runtime separately: existing suite **56/56**, reader/annotations suite **65/65** on API 35 emulator. Docs: [M2-product.md](docs/measurements/M2-product.md), [M3-ingest.md](docs/measurements/M3-ingest.md), [M4-reader.md](docs/measurements/M4-reader.md).
- **Still open:** Android PDF viewer (EPUB only), cross-page selection/note-edit UI, Android TLS bridge + Keystore token storage + soft IME, ingest job queue/cover extraction/auto-approve and broader metadata, metadata cache/claims/jobs and more providers, acquisition TLS worker, sync compaction, physical-device Android checks.

### Repository layout (current)

```text
sanguine/
├── README.md
├── workspace.blood / package.lock     root Blood workspace (7 product spikes + integration, 18 pinned deps)
├── spikes/                           S1+S2, S3, S4, S5, D1, N1, A1, S6 + integration + run-all.sh + REPORT.md
└── docs/
    ├── decisions.md
    ├── gap-register.md
    ├── measurements/                  M1-spikes.md, per-spike links
    ├── design/      01-product … 08-roadmap
    └── research/    01-library-managers … 07-blood-v0.0.19-release
```

No license has been chosen yet. The working title and package names are placeholders until confirmed.