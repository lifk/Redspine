# Decisions

Architecture decision records for Sanguine (working title). New decisions are appended; when a decision changes, add a new ADR that supersedes the old one rather than rewriting history. "Accepted for design" means the design docs rely on it; implementation has not started.

| ADR | Decision | Status |
|---|---|---|
| [001](#adr-001--work--edition--copy--asset) | Work → Edition → Copy → Asset domain model | Accepted for design |
| [002](#adr-002--reading-progress-is-evidence-not-position) | Reading progress is visibility evidence, not furthest position | Accepted for design |
| [003](#adr-003--sqlite--content-addressed-blobs--in-process-jobs) | SQLite WAL + FTS5, content-addressed blobs, in-process durable jobs | Accepted for design |
| [004](#adr-004--per-user-ops-log-snapshot--compaction-and-log-epoch) | Per-user ops log, snapshot + compaction, HLC merge, log epoch | Accepted for design |
| [005](#adr-005--go-reference-server-now-blood-port-gated) | Go reference server now; Blood port behind gates | **Proposed — needs owner confirmation** |
| [006](#adr-006--android-kotlin--compose--readium-kotlin-toolkit) | Android: Kotlin + Compose + Readium Kotlin toolkit | **Proposed — pending S1/S2/S3 spikes** |
| [007](#adr-007--openbooks-style-irc-acquisition-is-an-optional-helper-process) | OpenBooks-style IRC acquisition is optional, separate helper process, staged imports | Accepted for design |
| [008](#adr-008--uuidv7-ids-revisions-and-hybrid-logical-clocks) | UUIDv7 IDs, revisions and HLC ordering | Accepted for design |
| [009](#adr-009--minimal-server-rendered-web-admin) | Minimal server-rendered web admin, no web reader | Accepted for design |
| [010](#adr-010--contract-first-api-and-sql-schema) | Contract-first API and SQL schema, language-neutral conformance tests | Accepted for design |
| [011](#adr-011--physical-copy-lifecycle) | Physical copy lifecycle (owned/lent/borrowed/sold/lost) | Accepted for design |
| [012](#adr-012--epub-read-evidence-uses-a-render-independent-text-model) | EPUB read evidence uses a render-independent server text model, not Readium positions | Accepted for design |

---

## ADR-001 — Work → Edition → Copy → Asset

**Status:** Accepted for design · 2026-12-22  
**Context:** File-first library servers (Calibre, CWA, Kavita, Komga, BookOrbit, Audiobookshelf) model a book as one row plus files. Physical books become zero-byte dummy files or an afterthought; owning a paperback and an EPUB, or two printings, is awkward or impossible. The 2026 survey found no open system combining copies, ebook files, reading state and metadata provenance.  
**Decision:** Four layers. Work is the idea; Edition is the publication (publisher, date, language, binding, ISBN, pages); Copy is an owned instance (physical or digital, with lifecycle/location/loan fields); Asset is an immutable ebook file. Metadata attaches to the layer it describes. Reading status lives per user × work; evidence, positions and annotations live per user × asset.  
**Consequences:** Slightly more joins and a stricter creation flow (a copy needs an edition). Duplicate checks operate at edition (ISBN) and file (SHA-256) levels. Reading progress is never mapped across different editions/assets. See doc 02.

## ADR-002 — Reading progress is evidence, not position

**Status:** Accepted for design · 2026-12-22  
**Context:** Sync servers reviewed (KOSync, CWA, Kavita, Audiobookshelf, Komga) store one position or percentage; some set "pages read" to the current page, so jumping ahead implies earlier pages were read. Readers repaginate with font/screen changes, so rendered page numbers are not stable.  
**Decision:** Store three distinct things: explicit reading state (`finished` etc.), per-device positions (resume only), and append-only **evidence** of content that was actually visible for a dwell threshold. The read set is derived from evidence minus explicit unread/reset masks; coverage, contiguous frontier, furthest read and `suggested_finish` are derived. `finished` is explicit. A jump, open, TOC/search navigation or reflow emits a position and **zero evidence**. Canonical units: pages for fixed-layout assets; Unicode code points of a server-built text model for reflowable EPUB (ADR-012).  
**Consequences:** The reader needs a visible-range sampler and a dwell-aware tracking controller; the server needs evidence/mask range algebra with HLC-granular segments. UI must show read-map gaps, resume and coverage separately. This is the core differentiator and main correctness risk; it gets golden vectors, fuzzing and the S1 spike. See doc 04.

## ADR-003 — SQLite + content-addressed blobs + in-process jobs

**Status:** Accepted for design · 2026-12-22  
**Context:** Personal library scale (target D1: 5k works, 10k assets, 2M read-set intervals). The server should be efficient, easy to back up and run on a small home server without Redis, Postgres, Elasticsearch or a browser runtime.  
**Decision:** One SQLite database in WAL mode (single writer, small reader pool, FTS5 for search) plus a filesystem blob store keyed by SHA-256. Durable jobs live in a SQLite table with a dispatcher and worker pools inside the server process. One main binary (multi-call), no CGO if the pure-Go driver passes benchmarks.  
**Consequences:** No horizontal scaling (not needed). Network calls are forbidden inside transactions. Backups combine an online DB snapshot with a blob manifest, and restore is tested. Driver and FTS5 availability are M1 gates. See doc 03.

## ADR-004 — Per-user ops log, snapshot + compaction, and log epoch

**Status:** Accepted for design · 2026-12-22 (supersedes the earlier generic push/pull sketch)  
**Context:** Android must read and annotate offline, sometimes on two devices at once. A generic CRDT library is heavy for this data, while last-write-wins would lose evidence, and a single global `change_log` mixes shared catalog state with private reading data and breaks after restoring a backup.  
**Decision:** Two logs. Each user has an append-only ops log with a monotonic per-user `seq`; clients push idempotent ops (`op_id` UUID, HLC, `base_seq`) and pull by cursor. Merge rules are operation-specific: evidence unions, masks hide older evidence by HLC key, positions are per-device, annotations and reading state merge per field by HLC, sessions append idempotently, collections use per-item registers. Snapshots materialize state at `seq = S`; ops ≤ S are compacted, `min_retained_seq = S+1`; cursors behind it get `410 cursor_expired`. A random `log_epoch`, regenerated on restore/rebuild, is required on push so clients resnapshot instead of advancing across a restored log. Shared catalog changes use a separate global `catalog_seq` log; catalog writes stay REST/server-validated.  
**Consequences:** Offline first is real; the server is the total order; permanent rejects never invalidate accepted evidence. Sync has conformance fixtures and multi-device simulation. Exact wire rules: doc 04 §6. This supersedes the one-change-log and `/sync/push`/`/sync/pull` wording in the first draft.

## ADR-005 — Go reference server now, Blood port gated

**Status:** **Proposed — needs owner confirmation** · 2026-12-22  
**Context:** The owner wants Blood (anomalyco) when it is released. As of 2026-12-22 Blood has no public compiler, stdlib, docs or releases; only CLI tools are downloadable. anomalyco's Crypt is rebuilt in Blood but using unpublished SDK packages and C libraries, and public crypto is labelled pre-alpha. Waiting would block the product indefinitely; a big-bang Blood rewrite later would be expensive.  
**Decision (proposed):** Build v1 in Go as a single-binary reference implementation behind language-neutral contracts. Treat Blood as a staged port behind gates G1–G7 in doc 03 §3.4: offline helpers/pure core first, sandboxed sidecars second, edge (HTTP/TLS/auth/IRC-DCC/SQLite ownership) last. Kill Blood from the server roadmap if no official public compiler/source/Linux toolchain by 2027-06-30.  
**Consequences:** The owner's language preference stays on the roadmap with exit criteria. Some Go code may eventually be discarded; module boundaries, the SQLite schema and contract tests limit the cost. If Blood never becomes viable, Sanguine still ships. See research 05 and doc 03 §3.

## ADR-006 — Android: Kotlin + Compose + Readium Kotlin toolkit

**Status:** **Proposed — pending S1/S2/S3 spikes** · 2026-12-22  
**Context:** The reader must handle reflowable and fixed-layout EPUB and PDF, annotations, themes, navigation and locator APIs without building a rendering engine from scratch. Readium Kotlin 3.4.0 (BSD-3, minSdk 24) is the maintained permissive toolkit, but it is low-level: no read-state model, coarse `currentLocator`, text-quote-only EPUB selection anchors, and PDFium PDF lacks search/highlights/TTS. It does expose `EpubNavigatorFragment.evaluateJavascript` on reflowable resources (verified 2026-12-22), which makes a custom visible-range bridge feasible.  
**Decision (proposed):** Kotlin + Jetpack Compose (Material 3) for the app shell/library/settings; Readium Kotlin 3.4.x pinned exact, `EpubNavigatorFragment` for EPUB and `PdfNavigatorFragment` + PDFium for PDF, hosted in Fragment containers; Room + sync engine + WorkManager; CameraX + ZXing for ISBN. EPUB in-book search and highlights/notes in v1; PDF v1 is page-faithful reading with fit/zoom, TOC, bookmarks and page-exact progress, without PDF search/highlights/TTS. Pass S1 (tracking JS bridge/parity), S2 (anchors), S3 (PDFium corpus) before freezing.  
**Consequences:** We own reader chrome, typography controls, tracking, annotation UI and offline storage. Fallbacks are in doc 05 §10; if Readium's EPUB bridge or anchors fail, the primary fallback is Foliate-js in a WebView with the same server text model and protocol. Blood is not used on Android (no public Android target). See doc 05.

## ADR-007 — OpenBooks-style IRC acquisition is an optional helper process

**Status:** Accepted for design · 2026-12-22  
**Context:** The owner wants OpenBooks' search-and-download workflow inside Sanguine. OpenBooks (MIT, Go; last release v4.5.0, 2023-01-08) is a client for IRC Highway's `#ebooks` channel: it sends a query to a search bot, parses DCC-delivered results, echoes the chosen result line to request a file, receives it via DCC, and extracts a single-file archive. It disables TLS verification, trusts arbitrary DCC addresses, has no timeouts/retries/queue/auth, and the channel distributes copyrighted books. The network is volunteer-run and rate-limits/blocks abusive clients.  
**Decision:** Implement the capability as a disabled-by-default module, executed in a **separate helper process** (`sanguine acquire-worker`) with no DB or API-token access. Network, channel, search bot, nick and limits are explicit user configuration — no hardcoded upstream. The server owns API, durable search/request jobs and staging; the helper owns IRC, DCC receive and sandboxed extraction in `quarantine/`, with honest client version, ≥10 s search spacing, one search/download at a time, DCC IP/port allow-listing, timeouts, size caps and safe archive handling. Results go through normal staged import; auto-approve is opt-in per format. Android talks only to the server API. Sanguine hosts/bundles no content and does not impersonate OpenBooks.  
**Consequences:** Acquisition outages never affect reading or cataloging; the helper can be omitted, restarted or later ported independently. Legal responsibility and upstream etiquette rest on the operator; acceptance by IRC Highway of a non-OpenBooks client must be established before shipping. See doc 06 and research 03.

## ADR-008 — UUIDv7 IDs, revisions and hybrid logical clocks

**Status:** Accepted for design · 2026-12-22  
**Context:** Clients create annotations and scans offline; entities merge; REST edits race with other devices. Auto-increment IDs expose ordering and collide across clients; wall clocks are unreliable.  
**Decision:** UUIDv7 for all entity IDs (time-ordered, client-generatable); integer `revision` + ETag/If-Match for REST catalog updates; HLC strings for sync-field/evidence ordering; monotonic per-user `seq` for pull cursors and a global `catalog_seq` for catalog changes. Merges leave `merged_into_id` redirects. HLC physical time > 24 h ahead of the server is rejected retryably; smaller skew is flagged.  
**Consequences:** Slightly larger keys than integers (acceptable at this scale); clients must treat HLC/cursors as opaque; device clock skew is bounded, never fatal. See docs 02, 04 and 07.

## ADR-009 — Minimal server-rendered web admin

**Status:** Accepted for design · 2026-12-22  
**Context:** Bulk metadata editing, duplicate merges, genre tree maintenance, import review and provider configuration are unpleasant on a phone. A full SPA or web reader would add a second frontend stack and a large JavaScript toolchain.  
**Decision:** Ship a server-rendered admin console embedded in the Go binary using `html/template` and small progressive-enhancement scripts, with session cookies and CSRF protection. Android remains the only rich client and the only reader. The JSON API serves Android and contract tests; admin handlers call the same services, including the sync service for personal-state writes.  
**Consequences:** No Node toolchain in the repo. UI capabilities are intentionally narrower than the API; anything missing can be added later without changing the API. See doc 03 §1 and doc 07 §9.

## ADR-010 — Contract-first API and SQL schema

**Status:** Accepted for design · 2026-12-22  
**Context:** A planned Blood port will be incremental and must not fork behaviour; Android depends on stable wire semantics.  
**Decision:** The API contract (doc 07 + doc 04 sync section), SQLite schema and `contracts/` JSON fixtures (including `contracts/reading/` golden vectors) are the normative boundary. OpenAPI is generated/checked against them. Every server implementation, including any Blood port, runs the same fixtures. Contract fixtures are added with features, not afterwards.  
**Consequences:** Up-front discipline; less freedom to change shapes silently. Breaking changes require a new API version and migration notes. See doc 07 §11 and doc 03 §10.

## ADR-011 — Physical copy lifecycle

**Status:** Accepted for design · 2026-12-22  
**Context:** A home library includes lent, borrowed, lost and sold copies; owning a book and having it physically on the shelf are different facts. Prior art either ignores physical copies or tracks only a location string.  
**Decision:** Copies carry `ownership_status` (`owned`, `lent`, `borrowed`, `sold`, `lost`), plus optional `lent_to`/`lent_at`, `location`, `condition`, acquired date/price. Setting a loan sets `lent` in the same action; returning restores `owned`. Sold/lost copies remain for history and reading state but are excluded from the default "in my library" view.  
**Consequences:** Copy filters and counts must distinguish "catalogued" from "present". No separate loan-history table in v1; last loan fields are enough until use shows a need. See doc 02 §3.4.

## ADR-012 — EPUB read evidence uses a render-independent text model

**Status:** Accepted for design · 2026-12-22  
**Context:** Readium positions for reflowable EPUB are 1024-byte archive-entry chunks, not pages, and their numbering depends on the toolkit version (research 02, research 04). Using them as the read-set key would make history fragile across upgrades and blur what one "unit" means. Readium 3.4.0 does expose `evaluateJavascript` on reflowable resources, so the app can map the viewport to a DOM text range.  
**Decision:** At ingest the server builds `epub_text_v1`: per-spine normalized DOM text (NFC, ASCII-whitespace collapse, Unicode code points, weight ≥ 1 per spine item), a cumulative manifest and a `text_model_hash`. Canonical evidence ranges are global code-point offsets in that model. On Android a bundled JS helper computes the visible local range, validates each resource's normalized length against the manifest, and maps it to global offsets; a mismatch disables evidence with a diagnostic and never guesses. Readium locators remain the format for resume and annotation anchors. Fixed-page assets use page units. If the Readium JS bridge cannot meet the S1 criteria, the fallback is Foliate-js in a WebView (or fixing the bridge), keeping the server model and sync protocol; a degraded mode requires explicit user acceptance and a visible label.  
**Consequences:** More work at ingest (EPUB parsing/text model) and in the reader (JS index/visible-range helper), plus a parity corpus. In exchange, read history survives font/screen/rotation changes and Readium upgrades, coverage granularity is meaningful, and the server is the authority for the coordinate space. Hidden/footnote/ruby text is included in the denominator if it is DOM text; 100% coverage may need explicit finished. See doc 04 §2 and §10.