# Sanguine

**Working title — provisional.** A self-hosted library of record plus a native Android reader that knows what you have actually read.

> **Status:** design phase, 2026-12-22. These are working design documents and research notes; no product code exists yet. The server is planned in Go for v1, with a gated path to [Blood](https://github.com/anomalyco/blood) when its compiler and ecosystem are publicly usable. See [ADR-005](docs/decisions.md#adr-005--go-reference-server-now-blood-port-gated).

---

## What it is

Sanguine is two programs and one library:

- **Sanguine server** — a small, efficient, self-hosted server that owns the catalog, files, metadata, reading history and an optional OpenBooks-style acquisition module. One binary, SQLite + content-addressed files, no Redis/Postgres/cloud.
- **Sanguine Reader (Android)** — an offline-first library and reader for EPUB and PDF: fast ISBN barcode scanning for physical books, share-to-import for ebooks, typography/themes/annotations, and truthful multi-device sync. A minimal server-rendered web admin handles bulk metadata, duplicate merges and imports.

### The three promises v1 must keep

1. **Adding is faster than not cataloging.** A physical book is scan → confirm → saved, with offline scanning and duplicate feedback. An ebook dropped in the inbox or shared to the app is hashed, analyzed, deduplicated, enriched in the background and made readable without typing metadata.
2. **The catalog matches reality.** Work → Edition → Copy → Asset makes physical copies, multiple printings and ebook files first-class. Owning the paperback *and* the EPUB is normal, not a duplicate.
3. **Read means read.** Progress is **evidence of content actually visible in the reader**, not the furthest place reached. Jumping from page 10 to page 300 adds no read pages. PDF/CBZ use pages; reflowable EPUB uses a render-independent text model because its “pages” change with font and screen. `finished` is always explicit.

---

## At a glance

```text
┌────────────── Android (Kotlin, Compose, Readium 3.4.x) ──────────────┐
│ Library · ISBN scanner · offline reader · highlights/notes · sync    │
└───────────────────────────────┬──────────────────────────────────────┘
                                │ HTTPS /api/v1 (JSON, resumable uploads, sync ops)
┌───────────────────────────────▼──────────────────────────────────────┐
│ Sanguine server (Go reference; Blood port gated)                     │
│ Catalog · Metadata · Ingest · Search · Reading & Sync · Jobs · Admin │
│ SQLite (WAL + FTS5)   content-addressed blobs   inbox/quarantine    │
└──────┬───────────────────────────────┬───────────────────────────────┘
       │ HTTPS                         │ local RPC, off by default
  metadata providers              ┌────▼─────────────────────────────┐
  (Open Library, Google Books,    │ sanguine acquire-worker          │
   Hardcover, …)                  │ IRC + DCC + safe extraction      │
                                  └──────────────────────────────────┘
```

- **Reading truth:** the server builds a canonical coordinate space for every readable asset at ingest — pages for PDF/CBZ/fixed-layout, a deterministic `epub_text_v1` text model for reflowable EPUB. The Android reader samples the visible canonical range, qualifies it only after a dwell threshold, and sends `read.evidence`; navigation sends only `position.update`. Evidence is append-only; explicit unread/reset masks hide older evidence; per-field LWW handles annotations and reading state; every device keeps its own resume position.
- **Sync:** a per-user append-only ops log with monotonic `seq`, idempotent batched push, cursor pull, snapshots with compaction, HLC ordering and a `log_epoch` to survive backup restores. Shared catalog changes use a separate `catalog_seq` log.
- **Acquisition:** OpenBooks’ workflow (IRC search bot → DCC result list → chosen file via DCC) is rebuilt as an optional helper process with explicit user configuration, verified TLS, DCC address policy, rate limits, quarantine and staged import. Off by default; Sanguine hosts no content.
- **Blood:** as of 2026-12-22 the compiler and standard library are still not publicly released (only five CLI tools are). Go gets v1 built now; Blood porting is gated by G1–G7 and is reviewed against a 2027-06-30 kill date. The Android app stays Kotlin (Blood has no public Android target).

---

## Documents

### Design (the contract)

| Doc | What it settles |
|---|---|
| [01 — Product definition](docs/design/01-product.md) | Vision, principles, scope/non-goals, signature flows, requirements, budgets, v1 acceptance scenarios, open product questions |
| [02 — Domain model](docs/design/02-domain-model.md) | Work / Edition / Copy / Asset, metadata evidence and locks, genres/tags/collections, reading entities, invariants, worked examples |
| [03 — Server architecture](docs/design/03-server-architecture.md) | Modular monolith, Go reference and Blood gates, SQLite/FTS5/blob storage, jobs, security, operations, testing, risks |
| [04 — Reading, progress and sync](docs/design/04-reading-sync.md) | Canonical `epub_text` / `fixed_pages` spaces, evidence + masks, dwell/tracking rules, positions, annotations, ops log, snapshots, compaction, epoch, fuzz plan |
| [05 — Android app](docs/design/05-android-app.md) | Kotlin/Compose/Readium architecture, Room mirror, sync engine, screens, reader chrome, JS bridge tracking controller, scanner/import, accessibility, spikes S1–S7 |
| [06 — Cataloging, metadata and acquisition](docs/design/06-cataloging-and-acquisition.md) | Fast physical add, upload/inbox pipeline, provider adapters and quotas, field precedence, classification, Calibre import, OpenBooks mechanics, safe helper module, legal/public-domain alternatives |
| [07 — API contract](docs/design/07-api-contract.md) | Conventions, auth/pairing, catalog, scans, uploads/imports, sync wire summary, acquisition endpoints, jobs/admin, compatibility rules |
| [08 — Roadmap and verification plan](docs/design/08-roadmap.md) | Milestones M0–M6, exit criteria, stop/go gates (S1, upstream acceptance), cross-cutting tracks, post-v1 candidates |
| [Decisions (ADRs)](docs/decisions.md) | Twelve recorded decisions with context, consequences and status |

### Research (the evidence)

Each research note tags facts as verified from primary sources, vendor claims, or inference, with links checked on 2026-12-22.

| Doc | What it found |
|---|---|
| [01 — Library managers](docs/research/01-library-managers.md) | Calibre/CWA/Kavita/Komga/Audiobookshelf/BookLore/Grimmory/BookOrbit, consumer catalogers and Work/Edition/Copy projects: physical books, metadata provenance and per-locator read sets are the gaps |
| [02 — Android readers](docs/research/02-android-readers.md) | Readium Kotlin 3.4.0 deep-dive, reader app comparison, locator/progress mechanics, PDFium caveats, recommended stack and spikes |
| [03 — Acquisition and metadata](docs/research/03-acquisition-and-metadata.md) | OpenBooks end-to-end mechanics and risks, legal acquisition sources, provider quotas/terms, identifier priority, subject vocabularies |
| [04 — Sync and progress](docs/research/04-sync-and-progress.md) | KOSync/OPDS Progression/CWA/Kavita/Audiobookshelf/Komga/Hardcover/StoryGraph compared; six progress models; recommended evidence + canonical intervals + masks model; protocol sketch and fuzz matrix |
| [05 — Blood readiness](docs/research/05-blood-readiness.md) | Blood’s actual status on 2026-12-22, what anomalyco’s own Crypt reveals, gap analysis for Sanguine, staged adoption plan, gates and kill criteria |

---

## Decisions waiting on you

The design proceeds on defaults, but these are explicitly **not yet confirmed**:

| # | Question | Current default |
|---|---|---|
| 1 | Final product/repo name and Android application ID | `Sanguine`, `dev.luis.sanguine` (placeholder) |
| 2 | Interim server language while Blood matures | **Go reference now, Blood port gated** (ADR-005) — needs your confirmation |
| 3 | Android reader stack | Kotlin + Compose + Readium 3.4.x, pending spikes S1–S3 (ADR-006) |
| 4 | Web admin acceptable? | Minimal server-rendered admin for bulk chores; no web reader (ADR-009) |
| 5 | Single owner vs household UI in v1 | Data model carries `user_id`; single-owner UI first |
| 6 | IRC downloads: auto-import? | Manual staged import by default; opt-in auto-approve per format |
| 7 | Formats beyond EPUB/PDF | EPUB + PDF mandatory; CBZ only if the spike passes; MOBI/AZW3/CBR unsupported in v1 |
| 8 | Metadata provider keys | Open Library works without a key; Google Books key and optional Hardcover token configured in server secrets |
| 9 | Calibre library to import? | Read-only importer is v1 requirement SVR-15 |

More detail in [product doc §8](docs/design/01-product.md#8-open-product-questions). Other open questions and risks are tracked in each doc (notably [Blood gates](docs/design/03-server-architecture.md#34-adoption-gates-all-must-pass-before-crossing-each-stage), [Android spikes](docs/design/05-android-app.md#10-spikes-before-committing-to-v1-reader-scope-m2), [acquisition open questions](docs/design/06-cataloging-and-acquisition.md#9-open-questions-and-risks)).

---

## Status and next steps

- **Done:** design docs 01–08, research notes 01–05, ADR log, working repo under `/home/luis/Projects/sanguine`.
- **Not started:** application code, Android project, CI.
- **Next (M0 → M1/M2):** confirm the decisions above; scaffold the Go server (contract-first, SQLite/FTS5, auth, catalog, jobs, D1 benchmarks); in parallel run the M2 reader proof (Readium 3.4 + Go `epub_text_v1` text model + JS tracking bridge, spikes S1–S4). M2’s S1 spike is the load-bearing experiment for truthful EPUB progress.

### Repository layout (current)

```text
sanguine/
├── README.md
└── docs/
    ├── decisions.md
    ├── design/      01-product … 08-roadmap
    └── research/    01-library-managers … 05-blood-readiness
```

No license has been chosen yet. The working title and package names are placeholders until confirmed.