# Decisions

Architecture decision records for Sanguine (working title). New decisions are appended; when a decision changes, add a new ADR that supersedes the old one rather than rewriting history. "Accepted for design" means the design docs rely on it; implementation has not started unless noted.

| ADR | Decision | Status |
|---|---|---|
| [001](#adr-001--work--edition--copy--asset) | Work → Edition → Copy → Asset domain model | Accepted for design |
| [002](#adr-002--reading-progress-is-evidence-not-position) | Reading progress is visibility evidence, not furthest position | Accepted for design |
| [003](#adr-003--sqlite--content-addressed-blobs--in-process-jobs) | SQLite WAL + FTS5, content-addressed blobs, in-process durable jobs (Rust) | Accepted for design |
| [004](#adr-004--per-user-ops-log--snapshot-compaction-and-log-epoch) | Per-user ops log, snapshot + compaction, HLC merge, log epoch | Accepted for design |
| [005](#adr-005--rust-reference-server-now-rune-ui-blood-port-gated) | Rust reference implementation now (server + Rune UI); Blood port gated | **Accepted — owner-directed 2026-12-22** |
| [006](#adr-006--android-rust--rune-ui-with-thin-kotlin-host-and-rune-native-reader) | Android: Rust + Rune UI, thin Kotlin host, Rune-native reader | Accepted for design — pending reader spikes S1–S3 |
| [007](#adr-007--openbooks-style-irc-acquisition-is-an-optional-helper-process) | OpenBooks-style IRC acquisition is optional, separate Rust helper process, staged imports | Accepted for design |
| [008](#adr-008--uuidv7-ids-revisions-and-hybrid-logical-clocks) | UUIDv7 IDs, revisions and HLC ordering | Accepted for design |
| [009](#adr-009--rune-web-admin-served-same-origin) | Rune Web admin served same-origin, cookie + CSRF auth (no server-rendered admin) | Accepted for design |
| [010](#adr-010--contract-first-api-and-sql-schema) | Contract-first API and SQL schema, language-neutral conformance tests | Accepted for design |
| [011](#adr-011--physical-copy-lifecycle) | Physical copy lifecycle (owned/lent/borrowed/sold/lost) | Accepted for design |
| [012](#adr-012--epub-read-evidence-uses-a-render-independent-text-model) | EPUB read evidence uses a render-independent text model, mapped from Rune-native layout | Accepted for design |
| [013](#adr-013--one-rust-workspace-with-rune-pinned-to-a-dev-rev) | One Rust workspace; Rune pinned to a `dev` rev; shared core/api/ui/reader crates | Accepted for design |

---

## ADR-001 — Work → Edition → Copy → Asset

**Status:** Accepted for design · 2026-12-22  
**Context:** File-first library servers (Calibre, CWA, Kavita, Komga, BookOrbit, Audiobookshelf) model a book as one row plus files. Physical books become zero-byte dummy files or an afterthought; owning a paperback and an EPUB, or two printings, is awkward or impossible. The 2026 survey found no open system combining copies, ebook files, reading state and metadata provenance.  
**Decision:** Four layers. Work is the idea; Edition is the publication (publisher, date, language, binding, ISBN, pages); Copy is an owned instance (physical or digital, with lifecycle/location/loan fields); Asset is an immutable ebook file. Metadata attaches to the layer it describes. Reading status lives per user × work; evidence, positions and annotations live per user × asset.  
**Consequences:** Slightly more joins and a stricter creation flow (a copy needs an edition). Duplicate checks operate at edition (ISBN) and file (SHA-256) levels. Reading progress is never mapped across different editions/assets. See doc 02.

## ADR-002 — Reading progress is evidence, not position

**Status:** Accepted for design · 2026-12-22  
**Context:** Sync servers reviewed (KOSync, CWA, Kavita, Audiobookshelf, Komga) store one position or percentage; some set "pages read" to the current page, so jumping ahead implies earlier pages were read. Readers repaginate with font/screen changes, so rendered page numbers are not stable.  
**Decision:** Store three distinct things: explicit reading state (`finished` etc.), per-device positions (resume only), and append-only **evidence** of content that was actually visible for a dwell threshold. The read set is derived from evidence minus explicit unread/reset masks; coverage, contiguous frontier, furthest read and `suggested_finish` are derived. `finished` is explicit. A jump, open, TOC/search navigation or reflow emits a position and **zero evidence**. Canonical units: pages for fixed-layout assets (PDF in v1); Unicode code points of a text model for reflowable EPUB (ADR-012).  
**Consequences:** The reader needs a dwell-aware tracking controller driven by exact visible ranges; the server needs evidence/mask range algebra with HLC-granular segments. UI shows read-map gaps, resume and coverage separately. This is the core differentiator and main correctness risk; it gets golden vectors, fuzzing and spike S1. See doc 04.

## ADR-003 — SQLite + content-addressed blobs + in-process jobs

**Status:** Accepted for design · 2026-12-22  
**Context:** Personal library scale (target D1: 5k works, 10k assets, 2M read-set intervals). The server should be efficient, easy to back up and run on a small home server without Redis, Postgres, Elasticsearch, Node or a browser runtime. The reference implementation is Rust (ADR-005).  
**Decision:** One SQLite database in WAL mode (one writer thread, small read pool, FTS5 for search) plus a filesystem blob store keyed by SHA-256. Durable jobs live in a SQLite table with a dispatcher and bounded tokio worker pools inside the `sanguine` process. `rusqlite` (bundled SQLite) is the starter driver; SQLite FFI is isolated in `sanguine-store`. One multi-call binary: `serve`, `acquire-worker`, `backup`, `restore`, `check`.  
**Consequences:** No horizontal scaling (not needed). Network calls are forbidden inside transactions. Backups combine an online DB snapshot with a blob manifest, and restore is tested. Driver/FTS5/p99 behaviour is measured in M1. See doc 03.

## ADR-004 — Per-user ops log, snapshot + compaction, and log epoch

**Status:** Accepted for design · 2026-12-22 (supersedes the earlier generic push/pull sketch)  
**Context:** Android must read and annotate offline, sometimes on two devices at once. A generic CRDT library is heavy for this data, while last-write-wins would lose evidence, and a single global `change_log` mixes shared catalog state with private reading data and breaks after restoring a backup.  
**Decision:** Two logs. Each user has an append-only ops log with a monotonic per-user `seq`; clients push idempotent ops (`op_id` UUID, HLC, `base_seq`) and pull by cursor. Merge rules are operation-specific: evidence unions, masks hide older evidence by HLC key, positions are per-device, annotations and reading state merge per field by HLC, sessions append idempotently, collections use per-item registers. Snapshots materialize state at `seq = S`; ops ≤ S are compacted, `min_retained_seq = S+1`; cursors behind it get `410 cursor_expired`. A random `log_epoch`, regenerated on restore/rebuild, is required on push so clients resnapshot instead of advancing across a restored log. Shared catalog changes use a separate global `catalog_seq` log; catalog writes stay REST/server-validated.  
**Consequences:** Offline first is real; the server is the total order; permanent rejects never invalidate accepted evidence. Sync has conformance fixtures and multi-device simulation. Exact wire rules: doc 04 §6. This supersedes the one-change-log and `/sync/push`/`/sync/pull` wording in the first draft.

## ADR-005 — Rust reference server now (Rune UI); Blood port gated

**Status:** **Accepted — owner-directed 2026-12-22** (supersedes the earlier Go proposal). **Update 2026-12-22:** Blood **v0.0.19 was publicly released** later the same day (public compiler/std/packages, MIT; early pre-alpha, crypto/TLS unaudited). The B1 pure-core port spike is now unblocked; production stays Rust until the production gates pass. See [research 07](research/07-blood-v0.0.19-release.md).  
**Context:** The owner wants Blood (anomalyco) when it is released, and directed that the reference implementation for server, web and app use **Rust**, with **Rune** as the UI framework, because Rust maps more directly onto Blood. At decision time Blood had no public compiler/stdlib/releases; it shipped v0.0.19 hours later. Waiting would block the product; a big-bang rewrite later would be expensive.  
**Decision:** Build the reference implementation in Rust in one workspace. Rune (Anomaly's Rust UI framework) provides the web admin and Android UI; pure logic lives in shared Rust crates (`sanguine-core`, `sanguine-text`, `sanguine-api`, range/HLC/sync rules). Treat Blood as a staged port behind gates G1–G7 (doc 03 §3.4): pure core crates first (B1, now unblocked; optional B1.5 bsqlite/http server-slice spike), sandboxed workers (B2/B3), HTTP/TLS/auth/IRC-DCC/SQLite edge last (B4). Production-ready conditions: audited/FFI-backed KDF, reverse-proxy TLS, ownership-checker/security track record, several stable 0.x releases, and our bsqlite/FTS5/ACID/WAL benchmark passing. Production-readiness review by 2027-06-30; if unmet, drop Blood from the production roadmap and keep it optional/experimental. UI stays Rune/Rust for now.  
**Consequences:** One language across server, shared core, reader logic, Android app and web admin. Rust's ownership/value semantics, no GC and native compilation make pure crates the natural Blood-porting layer. Costs: Rust compile times, a pre-release UI dependency (Rune pinned to a dev rev), and building our own EPUB/PDF reader layer instead of using Readium. If Blood never becomes viable, the Rust implementation remains the product. See research 05/06 and doc 03 §3.

## ADR-006 — Android: Rust + Rune UI, thin Kotlin host, Rune-native reader

**Status:** Accepted for design — pending reader spikes S1–S3 · 2026-12-22 (supersedes the Kotlin/Compose/Readium proposal)  
**Context:** The owner directed Rust + Rune UI for the app. Rune runs natively on Android through a thin Kotlin host (`RuneActivity`/`RuneView`, SurfaceView + JNI) and provides insets, IME, TalkBack, file pickers, Keystore credentials, links and haptics (research 06). Rune has **no** EPUB/PDF renderer, camera, or `native_view` on Android; therefore Readium (Kotlin WebView) cannot be embedded under Rune UI and a Kotlin reader screen would break the Rune direction.  
**Decision:** Android app = `sanguine-android` (Rust cdylib, Rune views via `rune::android_main!`), sharing `sanguine-ui`, `sanguine-api`, `sanguine-core`, `sanguine-text` and a new Rune-native `sanguine-reader`. Thin Kotlin shell under `android/`: stock Rune host plus `ScanActivity` (CameraX + ZXing, no Play Services), `IntentBridge` for shared/opened ebook content URIs, and optionally a `PdfRenderer` bridge. v1 reader: reflowable EPUB 2/3 with a documented text-centric style subset (paginated/scroll, themes/typography, TOC, in-book search, selection/highlights/notes) + PDF page-faithful rasterized pages (fit/zoom/pan, TOC, bookmarks, page-exact progress). Fixed-layout EPUB, CBZ/CBR, PDF text annotations/search/TTS, TTS and dictionaries are post-v1. Canonical visible ranges come directly from our layout, so tracking needs no DOM/JS bridge.  
**Consequences:** We own the EPUB layout subset and PDF page layer; these are the main M2 spikes. In exchange, visible ranges/highlights/search share one canonical model, UI is Rune everywhere, and shared logic is Blood-portable. Rune is pre-release and pinned; UI code stays Rust even if Blood lands. See doc 05 and research 06.

## ADR-007 — OpenBooks-style IRC acquisition is an optional helper process

**Status:** Accepted for design · 2026-12-22  
**Context:** The owner wants OpenBooks' search-and-download workflow inside Sanguine. OpenBooks (MIT, Go; last release v4.5.0, 2023-01-08) is a client for IRC Highway's `#ebooks` channel: it sends a query to a search bot, parses DCC-delivered results, echoes the chosen result line to request a file, receives it via DCC, and extracts a single-file archive. It disables TLS verification, trusts arbitrary DCC addresses, has no timeouts/retries/queue/auth, and the channel distributes copyrighted books. The network is volunteer-run and rate-limits/blocks abusive clients.  
**Decision:** Disabled-by-default module executed in a separate Rust helper process (`sanguine acquire-worker`) with no DB or API-token access. Network, channel, search bot, nick and limits are explicit user configuration — no hardcoded upstream. The server owns API, durable search/request jobs and staging; the helper owns IRC, DCC receive and safe extraction in `quarantine/`, with honest client version, ≥10 s search spacing, one search/download at a time, DCC IP/port/nick policy, deadlines, size caps and hardened archive handling. Results go through normal staged import; auto-approve is opt-in per format. Android talks only to the server API. Sanguine hosts/bundles no content and does not impersonate OpenBooks.  
**Consequences:** Acquisition outages never affect reading or cataloging; the helper can be omitted, restarted or later ported independently. Legal responsibility and upstream etiquette rest on the operator; acceptance by IRC Highway of a non-OpenBooks client must be established before shipping. See doc 06 and research 03.

## ADR-008 — UUIDv7 IDs, revisions and hybrid logical clocks

**Status:** Accepted for design · 2026-12-22  
**Context:** Clients create annotations and scans offline; entities merge; REST edits race with other devices. Auto-increment IDs expose ordering and collide across clients; wall clocks are unreliable.  
**Decision:** UUIDv7 for all entity IDs (time-ordered, client-generatable); integer `revision` + ETag/If-Match for REST catalog updates; HLC strings for sync-field/evidence ordering; monotonic per-user `seq` for pull cursors and a global `catalog_seq` for catalog changes. Merges leave `merged_into_id` redirects. HLC physical time > 24 h ahead of the server is rejected retryably; smaller skew is flagged.  
**Consequences:** Slightly larger keys than integers (acceptable at this scale); clients must treat HLC/cursors as opaque; device clock skew is bounded, never fatal. See docs 02, 04 and 07.

## ADR-009 — Rune Web admin served same-origin

**Status:** Accepted for design · 2026-12-22 (supersedes the server-rendered `html/template` admin)  
**Context:** The owner directed Rune as the UI framework for web and app. Rune Web compiles Rust views to a wasm app drawing into a canvas (WebGPU primary, WebGL2 fallback) with no Node.js runtime; it needs `'wasm-unsafe-eval'` in CSP and browser Wasm/GPU support (research 06 §3). Bulk metadata work, imports review, duplicate merging, jobs and acquisition configuration belong on a desktop browser, not a phone.  
**Decision:** The web admin is `sanguine-web`, a Rune Web app served by the Rust server at `/admin` from an embedded, content-hashed static bundle (dual WebGPU/WebGL2 build), sharing `sanguine-ui`/`sanguine-api` with the Android app. It is not a web reader. Auth is same-origin: `POST /api/v1/auth/web-login` sets an HttpOnly, Secure-when-HTTPS, SameSite=Strict session cookie and returns a CSRF token held only in wasm memory; unsafe requests send `X-CSRF-Token`. Device Bearer tokens are never used or stored in the browser. Strict CSP allows only `'self'` scripts plus `'wasm-unsafe-eval'`; unsupported browsers get a static fallback page.  
**Consequences:** No Node toolchain, no server-side HTML templates, no second frontend stack. Admin UI depends on Rune Web (experimental) and on browser WebGPU/WebGL2; spike S5 tests the browser matrix, CSP, startup and keyboard/accessibility. The API remains the only data boundary. See docs 03, 07 §2.4 and research 06.

## ADR-010 — Contract-first API and SQL schema

**Status:** Accepted for design · 2026-12-22  
**Context:** The planned Blood port will be incremental and must not fork behaviour; Android and web admin depend on stable wire semantics.  
**Decision:** The API contract (doc 07 + doc 04 sync section), SQLite schema and `contracts/` JSON fixtures (including `contracts/reading/` golden vectors) are the normative boundary. DTOs live in `sanguine-api`; OpenAPI is generated/checked against them. Every server implementation, including any Blood port, runs the same fixtures. Contract fixtures are added with features, not afterwards.  
**Consequences:** Up-front discipline; less freedom to change shapes silently. Breaking changes require a new API version and migration notes. See doc 07 §11 and doc 03 §10.

## ADR-011 — Physical copy lifecycle

**Status:** Accepted for design · 2026-12-22  
**Context:** A home library includes lent, borrowed, lost and sold copies; owning a book and having it physically on the shelf are different facts. Prior art either ignores physical copies or tracks only a location string.  
**Decision:** Copies carry `ownership_status` (`owned`, `lent`, `borrowed`, `sold`, `lost`), plus optional `lent_to`/`lent_at`, `location`, `condition`, acquired date/price. Setting a loan sets `lent` in the same action; returning restores `owned`. Sold/lost copies remain for history and reading state but are excluded from the default "in my library" view.  
**Consequences:** Copy filters and counts must distinguish "catalogued" from "present". No separate loan-history table in v1; last loan fields are enough until use shows a need. See doc 02 §3.4.

## ADR-012 — EPUB read evidence uses a render-independent text model

**Status:** Accepted for design · 2026-12-22  
**Context:** Rendered page numbers change with font, margins and screen; third-party synthetic positions depend on toolkit internals and cannot be embedded in Rune on Android anyway (research 06). A truthful, durable read set must be independent of layout. With a Rune-native reader we control layout, so canonical ranges can be carried by our own laid-out text runs.  
**Decision:** At ingest the server (and app verifier) build `epub_text_v1` via the shared `sanguine-text` crate: per-spine normalized DOM text (NFC, ASCII-whitespace collapse, Unicode code points, weight ≥ 1 per spine item), a cumulative manifest and `text_model_hash`. Evidence ranges are global code-point offsets. `sanguine-reader` maps its Rune layout runs directly to those offsets for visible-range evidence, selection, highlights and in-book search; it validates the manifest before tracking and disables evidence with a diagnostic on mismatch. Sanguine's own `ReaderLocator` (epub_flow or fixed_pages) is used for resume/navigation, never as the union key. Fixed-page assets use page units. A Rune-upgrade or layout change cannot alter what was read.  
**Consequences:** More work at ingest and in the Rune reader, plus a parity/corpus suite. In exchange, read history survives reflow and UI upgrades, highlight anchors are exact without text-quote matching, and no cross-language DOM/JS parity is needed. Hidden/footnote/ruby text is included in the model if it is DOM text; explicit finished remains authoritative. See doc 04 §2 and §10.

## ADR-013 — One Rust workspace with Rune pinned to a `dev` rev

**Status:** Accepted for design · 2026-12-22  
**Context:** Server, shared logic, reader, Android app and web admin must not drift; Rune is pre-release and consumed by pinning a `dev` revision, with API churn expected (research 06).  
**Decision:** A single Cargo workspace holds `sanguine-core`, `sanguine-text`, `sanguine-api`, `sanguine-store`, `sanguine-metadata`, `sanguine-ingest`, `sanguine-acquire`, `sanguine-reader`, `sanguine-ui`, `sanguine-server`, `sanguine-web` and `sanguine-android`. Every Rune/Rune-kit dependency uses one git URL and one exact `rev`; `Cargo.lock` and `docs/versions.md` record it. Pure crates have no I/O/aspect dependencies and forbid unsafe code; UI entry crates are the only target-specific code. Rune bumps are dedicated commits with Android APK + web admin builds, headless snapshot re-baseline and the reading golden suite.  
**Consequences:** Shared types/validation/text model/range logic and one UI toolkit across Android and web. Rust compile times and Rune's pre-release churn are accepted costs; the module boundaries keep a Rune regression from touching server/domain logic and keep pure crates ready for a Blood port. See doc 03 §2/§3.5.