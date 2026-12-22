# Sanguine

**Working title — provisional.** A self-hosted library of record plus a native Android reader that knows what you have actually read.

> **Status:** design phase, 2026-12-22. These are design documents and research notes; no product code exists yet. The reference implementation is **Rust**, with **Rune** (Anomaly's Rust GPU UI framework) for the web admin and Android UI, and a thin Kotlin platform shell on Android. **Blood v0.0.19 was publicly released on 2026-12-22** (early pre-alpha; public compiler/std/packages, crypto/TLS unaudited). The Rust implementation remains the production baseline; a timeboxed Blood core-port spike is now unblocked — see [research 07](docs/research/07-blood-v0.0.19-release.md), [ADR-005](docs/decisions.md#adr-005--rust-reference-server-now-rune-ui-blood-port-gated) and [ADR-013](docs/decisions.md#adr-013--one-rust-workspace-with-rune-pinned-to-a-dev-rev).

---

## What it is

Sanguine is two programs and one library:

- **Sanguine server** — a small, efficient, self-hosted Rust server (tokio + axum, SQLite WAL + FTS5, content-addressed blobs, durable in-process jobs) that owns the catalog, files, metadata, reading history and an optional OpenBooks-style acquisition helper. No Redis, Postgres or cloud. The web admin is a **Rune Web** wasm app embedded and served same-origin at `/admin`.
- **Sanguine Reader (Android)** — a Rust + Rune offline-first library and reader: fast ISBN scanning for physical books, share-to-import for ebooks, and a Rune-native reader for reflowable EPUB 2/3 and PDF. It shares Rust crates (`sanguine-core`, `sanguine-text`, `sanguine-api`, `sanguine-reader`, `sanguine-ui`) with the server and web admin.

### The three promises v1 must keep

1. **Adding is faster than not cataloging.** A physical book is scan → confirm → saved, with offline scanning and duplicate feedback. An ebook dropped in the inbox or shared to the app is hashed, analyzed, deduplicated, enriched in the background and made readable without typing metadata.
2. **The catalog matches reality.** Work → Edition → Copy → Asset makes physical copies, multiple printings and ebook files first-class. Owning the paperback *and* the EPUB is normal, not a duplicate.
3. **Read means read.** Progress is **evidence of content actually visible in the reader**, not the furthest place reached. Jumping from page 10 to page 300 adds no read pages. PDF uses pages; reflowable EPUB uses a render-independent text model because its “pages” change with font and screen. `finished` is always explicit.

---

## At a glance

```text
┌──────────── Rune Android app (Rust cdylib + thin Kotlin host) ─────────────┐
│ Library · ScannerActivity · Rune-native EPUB/PDF reader · sync              │
└──────────────────────────────────┬─────────────────────────────────────────┘
                                   │ HTTPS /api/v1
┌──────────────────────────────────▼─────────────────────────────────────────┐
│ Sanguine server (Rust: tokio · axum · SQLite WAL+FTS5 · content blobs)     │
│ Catalog · Metadata · Ingest · Search · Reading & Sync · Jobs · Auth        │
│ /admin: embedded Rune Web admin (Wasm, WebGPU + WebGL2 fallback)           │
└───────┬────────────────────────────────────┬───────────────────────────────┘
        │ HTTPS                              │ local RPC, off by default
  metadata providers                   ┌─────▼────────────────────────────┐
  (Open Library, Google Books,         │ sanguine acquire-worker          │
   Hardcover, …)                       │ IRC + DCC + safe extraction      │
                                       └──────────────────────────────────┘
```

- **Rust workspace, Rune UI:** one Cargo workspace builds the server, shared core/api/text/reader crates, the Rune Web admin (`sanguine-web`) and the Rune Android app (`sanguine-android`). Rune is pre-release and pinned to one `dev` rev; bumps are gated by Android + Web builds and golden tests.
- **Reading truth:** the server and `sanguine-text` build a canonical coordinate space for every readable asset at ingest — pages for PDF, a deterministic `epub_text_v1` text model for reflowable EPUB. The **Rune-native reader** lays out EPUB text itself, so every laid-out run carries its exact canonical range; visible ranges come straight from our layout (no WebView, DOM or JS bridge). Navigations send only `position.update`; content that stays visible for a dwell threshold emits `read.evidence`. Evidence is append-only; explicit unread/reset masks hide older evidence; per-field LWW handles annotations and reading state; every device keeps its own resume position.
- **Sync:** a per-user append-only ops log with monotonic `seq`, idempotent batched push, cursor pull, snapshots with compaction, HLC ordering and a `log_epoch` that survives backup restores. Shared catalog changes use a separate `catalog_seq` log.
- **Android host:** Rune runs natively on Android through a thin Kotlin host (`RuneActivity`/`RuneView`, SurfaceView + JNI) with insets, IME, TalkBack, SAF file picking and Keystore credentials built in. A tiny Sanguine Kotlin extension adds only the APIs Rune lacks today: `ScanActivity` (CameraX + ZXing), an ebook share/open-with `IntentBridge`, and an optional `PdfRenderer` bridge. All app screens are Rune.
- **v1 reader scope (trade-off of going Rune-native):** reflowable EPUB 2/3 with a documented text-centric style subset (paragraphs, headings, emphasis, lists, blockquotes, basic tables, images, links/footnotes; paginated/scroll; themes/typography; TOC; in-book search; bookmarks; highlights/notes) and page-faithful rasterized PDF (fit/zoom/pan, TOC, bookmarks, page-exact progress; no PDF text search/annotations/TTS). Fixed-layout EPUB, CBZ/CBR comics, PDF annotations/search/TTS and TTS/dictionaries are post-v1. No Readium/Kotlin reader.
- **Acquisition:** OpenBooks’ workflow (IRC search bot → DCC result list → chosen file via DCC) is rebuilt as an optional separate Rust helper process with explicit user configuration, verified TLS, DCC address policy, rate limits, quarantine and staged import. Off by default; Sanguine hosts no content.
- **Blood:** **v0.0.19 released 2026-12-22** — public self-hosting compiler, stdlib and 87 first-party packages, including pure-Blood `bsqlite`/`sql.sqlite` (SQLite + WAL + external-content FTS5), `pkg/http` (HTTP/1.1+2, routing, typed derives), `std.crypto.Argon2`, `pkg/zip`, `pkg/xml`, `pkg/pdf`, `pkg/image` and `pkg/ui` (desktop/iOS/Android/web). We verified the Linux archive checksum, ran the compiler, built a native binary, fetched pinned packages, and passed FTS5 and HTTP-derive probes. It is **early pre-alpha**: crypto/TLS unaudited (use reverse-proxy TLS), ownership-checker gaps, no backward compatibility before 1.0, private-CI non-reproducible archives, and no HTML5/XHTML tree parser or PDF rasterizer. Rust stays the production baseline; the **B1 pure-core port spike is unblocked now**, with an optional B1.5 bsqlite/http slice; production-readiness review is 2027-06-30. UI stays Rune/Rust for now.

---

## Documents

### Design (the contract)

| Doc | What it settles |
|---|---|
| [01 — Product definition](docs/design/01-product.md) | Vision, Rust+Rune reference stack, scope/non-goals, signature flows, requirements, budgets, v1 acceptance scenarios, open product questions |
| [02 — Domain model](docs/design/02-domain-model.md) | Work / Edition / Copy / Asset, metadata evidence and locks, genres/tags/collections, reading entities, invariants, worked examples |
| [03 — Server architecture](docs/design/03-server-architecture.md) | Rust workspace and crate map, stack and Rune pin policy, Blood gates, SQLite/FTS5/blob storage, jobs, security, Rune Web admin hosting, operations, testing, risks |
| [04 — Reading, progress and sync](docs/design/04-reading-sync.md) | Canonical `epub_text` / `fixed_pages` spaces, Rune-native layout → visible ranges, evidence + masks, dwell rules, per-device positions, annotations, ops log, snapshots, compaction, epoch, fuzz plan |
| [05 — Android app](docs/design/05-android-app.md) | Rust + Rune architecture, thin Kotlin shell, local SQLite mirror, sync engine, screens, Rune-native EPUB renderer subset, selection/highlights, PDF pipeline, scanner/import, spikes S1–S7 |
| [06 — Cataloging, metadata and acquisition](docs/design/06-cataloging-and-acquisition.md) | Fast physical add, upload/inbox pipeline, provider adapters and quotas, field precedence, classification, Calibre import, OpenBooks mechanics, safe helper module, legal/public-domain alternatives |
| [07 — API contract](docs/design/07-api-contract.md) | Conventions, device auth + web admin login/cookie/CSRF, catalog, scans, uploads/imports, sync wire summary, acquisition endpoints, jobs/admin, compatibility rules |
| [08 — Roadmap and verification plan](docs/design/08-roadmap.md) | Milestones M0–M6, exit criteria, stop/go gates (S1 renderer, upstream acceptance), cross-cutting tracks, post-v1 candidates |
| [Decisions (ADRs)](docs/decisions.md) | Thirteen recorded decisions with context, consequences and status |

### Research (the evidence)

Each research note tags facts as verified from primary sources, vendor claims, or inference, with links checked on 2026-12-22. Notes 01–05 were written before the owner's Rust + Rune direction; they remain evidence for prior art, sync design, metadata/OpenBooks and Blood gates. Note 06 records the Rune platform assessment that drove the stack choice; note 07 records the live Blood v0.0.19 release investigation and updated gate status (it supersedes the release-status parts of note 05).

| Doc | What it found |
|---|---|
| [01 — Library managers](docs/research/01-library-managers.md) | Calibre/CWA/Kavita/Komga/Audiobookshelf/BookLore/Grimmory/BookOrbit, consumer catalogers and Work/Edition/Copy projects: physical books, metadata provenance and per-locator read sets are the gaps |
| [02 — Android readers](docs/research/02-android-readers.md) | Readium Kotlin 3.4.0 deep-dive, reader app UX comparison, locator/progress mechanics, PDF caveats, spike ideas. *Readium is no longer the chosen engine after the Rust + Rune decision; UX findings remain useful.* |
| [03 — Acquisition and metadata](docs/research/03-acquisition-and-metadata.md) | OpenBooks end-to-end mechanics and risks, legal acquisition sources, provider quotas/terms, identifier priority, subject vocabularies |
| [04 — Sync and progress](docs/research/04-sync-and-progress.md) | KOSync/OPDS Progression/CWA/Kavita/Audiobookshelf/Komga/Hardcover/StoryGraph compared; six progress models; recommended evidence + canonical intervals + masks model; protocol sketch and fuzz matrix |
| [05 — Blood readiness](docs/research/05-blood-readiness.md) | Blood’s actual status on 2026-12-22, what anomalyco’s own Crypt reveals, gap analysis for Sanguine, staged adoption plan, gates and kill criteria. *Post-decision: reference language is Rust; gates/kill criteria still apply.* |
| [06 — Rune platform assessment](docs/research/06-rune-platform.md) | Rune at local dev rev `b81dcab` (2026-12-19): targets, Android host and built-in APIs, Web target/CSP/Wasm, missing pieces (camera, ebook share-intent, Android native_view, EPUB/PDF engine, background scheduler), risks and Sanguine implications |
| [07 — Blood v0.0.19 release assessment](docs/research/07-blood-v0.0.19-release.md) | Live release investigation: source/archives/checksums, hands-on compiler/FTS5/HTTP-derive probes, stdlib & package coverage (bsqlite, http, Argon2, zip/xml/pdf/ui), gate-by-gate status, production conditions, B1/B1.5 port spikes and revised review points |

---

## Decisions waiting on you

The stack direction is settled (Rust workspace + Rune UI, Rune-native reader, thin Kotlin Android shell). These product choices still have defaults:

| # | Question | Current default |
|---|---|---|
| 1 | Final product/repo name and Android application ID | `Sanguine`, `dev.luis.sanguine` (placeholder) |
| 2 | Confirm reader v1 scope | Reflowable EPUB 2/3 (documented style subset) + rasterized PDF; fixed-layout EPUB, CBZ/CBR, PDF text annotations/search/TTS and TTS are post-v1 |
| 3 | Web admin | Rune Web (Wasm) console served same-origin at `/admin`; no web reader (owner-directed Rune UI) |
| 4 | Single owner vs household UI in v1 | Data model carries `user_id`; single-owner UI first |
| 5 | IRC downloads: auto-import? | Manual staged import by default; opt-in auto-approve per format |
| 6 | Metadata provider keys | Open Library works without a key; Google Books key and optional Hardcover token configured in server secrets |
| 7 | Existing Calibre library to import? | Read-only importer is v1 requirement SVR-15 |

More detail in [product doc §8](docs/design/01-product.md#8-open-product-questions). Technical open questions and risks are tracked in each doc (notably [Blood gates & status](docs/design/03-server-architecture.md#34-adoption-gates-and-current-status), [Rune spikes](docs/design/05-android-app.md#10-spikes-before-committing-to-v1-reader-scope-m2), [acquisition open questions](docs/design/06-cataloging-and-acquisition.md#9-open-questions-and-risks)).

---

## Status and next steps

- **Done:** design docs 01–08, research notes 01–07, ADR log, design repo under `/home/luis/Projects/sanguine` (Rust + Rune pivot applied; Blood v0.0.19 release assessed).
- **Not started:** application code, Rune shells, CI, Blood port spike.
- **Next (M0 → M1/M2 in parallel):**
  - **M1:** scaffold the Rust workspace (pinned toolchain, lints), SQLite store + migrations + jobs, auth (device + web cookie/CSRF), catalog API, D1 benchmarks, backup/restore.
  - **M2:** pin Rune rev; prove the Rune-native EPUB flow renderer + canonical tracking (S1), selection/highlights (S2), PDF rasterizer bake-off (S3), Rune Android host/bridges (S4) and Rune Web admin login shell (S5). S1 and S3 are the load-bearing reader gates.
  - **Blood B1 (optional, now unblocked):** timeboxed pure-core port spike (interval/mask algebra + HLC and/or `epub_text_v1`) against `contracts/reading/`; optionally a B1.5 bsqlite/FTS5 + `pkg/http` + Argon2 slice behind Caddy, benchmarked against Rust. Production stays Rust until the gates pass.

### Repository layout (current)

```text
sanguine/
├── README.md
└── docs/
    ├── decisions.md
    ├── design/      01-product … 08-roadmap
    └── research/    01-library-managers … 07-blood-v0.0.19-release
```

No license has been chosen yet. The working title, package names and Rune rev are fixed before M2.