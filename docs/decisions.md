# Decisions

Architecture decision records for Redspine (working title). New decisions are appended; when a decision changes, add a new ADR that supersedes the old one rather than rewriting history. "Accepted for design" means the design docs rely on it; implementation has not started unless noted.

| ADR | Decision | Status |
|---|---|---|
| [001](#adr-001--work--edition--copy--asset) | Work → Edition → Copy → Asset domain model | Accepted for design |
| [002](#adr-002--reading-progress-is-evidence-not-position) | Reading progress is visibility evidence, not furthest position | Accepted for design |
| [003](#adr-003--bsqlite--content-addressed-blobs--in-process-jobs) | bsqlite (pure-Blood SQLite) + content-addressed blobs + in-process durable jobs | Accepted for design — blob store/backup CLI and confined worker jobs shipped (note 2027-01-01) |
| [004](#adr-004--per-user-ops-log--snapshot-compaction-and-log-epoch) | Per-user ops log, snapshot + compaction, HLC merge, log epoch | Accepted for design |
| [005](#adr-005--blood-first-reference-implementation-rustrune-are-donorfallback-only) | Blood-first reference implementation for server, web and app; Rust/Rune are donor/fallback only | **Accepted — owner-directed 2026-12-22** |
| [006](#adr-006--android-blood--pkgui-android-with-a-blood-native-reader) | Android: Blood + `pkg/ui` Android with a Blood-native reader; Rune only as gated fallback | Accepted for design — S4/S1 completed (note 2026-12-29) |
| [007](#adr-007--openbooks-style-irc-acquisition-is-an-optional-blood-helper-process) | OpenBooks-style IRC acquisition is an optional separate Blood helper process, staged imports | Accepted for design — shipped as detached Landlock-confined `acquire.irc` worker jobs (notes 2026-12-29, 2027-01-01) |
| [008](#adr-008--uuidv7-ids-revisions-and-hybrid-logical-clocks) | UUIDv7 IDs, revisions and HLC ordering | Accepted for design |
| [009](#adr-009--blood-web-admin-on-pkgui-web-with-a-server-rendered-fallback) | Blood WebView on `pkg/ui` web, with a Blood server-rendered HTML fallback | Accepted for design — S5 completed; `/view` shipped (note 2026-12-29) |
| [010](#adr-010--contract-first-api-and-sql-schema) | Contract-first API and SQL schema, golden fixtures, Blood-native test harness | Accepted for design |
| [011](#adr-011--physical-copy-lifecycle) | Physical copy lifecycle (owned/lent/borrowed/sold/lost) | Accepted for design |
| [012](#adr-012--epub-read-evidence-uses-a-render-independent-text-model) | EPUB read evidence uses a render-independent text model mapped from Blood-native layout | Accepted for design |
| [013](#adr-013--one-blood-workspace-with-a-pinned-compiler) | One Blood workspace; compiler pinned (v0.0.19 first); package.lock; no Rust/Rune baseline | Accepted — currently pinned v0.0.30 |
| [014](#adr-014--gap-policy-build-in-blood--port--audited-ffi) | Gap policy: build in Blood → port from Rust/others → audited FFI only when necessary | Accepted for design |
| [015](#adr-015--security-boundary-reverse-proxy-tls--native-audited-kdftls-egress) | Reverse-proxy TLS + audited native KDF/TLS egress via FFI; no Blood TLS in production | Accepted — implemented with backup-secret note (2026-12-29) |
| [016](#adr-016--blood-pkgui-first-for-web-and-android-ui-rune-only-as-gated-fallback) | Blood `pkg/ui` first for web + Android UI; Rune only as an explicit owner-approved fallback | Accepted — owner-directed 2026-12-22 |

---

## ADR-001 — Work → Edition → Copy → Asset

**Status:** Accepted for design · 2026-12-22  
**Context:** File-first library servers (Calibre, CWA, Kavita, Komga, BookOrbit, Audiobookshelf) model a book as one row plus files. Physical books become zero-byte dummy files or an afterthought; owning a paperback and an EPUB, or two printings, is awkward or impossible. The 2026 survey found no open system combining copies, ebook files, reading state and metadata provenance.  
**Decision:** Four layers. Work is the idea; Edition is the publication (publisher, date, language, binding, ISBN, pages); Copy is an owned instance (physical or digital, with lifecycle/location/loan fields); Asset is an immutable ebook file. Metadata attaches to the layer it describes. Reading status lives per user × work; evidence, positions and annotations live per user × asset.  
**Consequences:** Slightly more joins and a stricter creation flow (a copy needs an edition). Duplicate checks operate at edition (ISBN) and file (SHA-256) levels. Reading progress is never mapped across different editions/assets. See doc 02.

## ADR-002 — Reading progress is evidence, not position

**Status:** Accepted for design · 2026-12-22  
**Context:** Sync servers reviewed (KOSync, CWA, Kavita, Audiobookshelf, Komga) store one position or percentage; some set "pages read" to the current page, so jumping ahead implies earlier pages were read. Readers repaginate with font/screen changes, so rendered page numbers are not stable.  
**Decision:** Store explicit reading state (`finished` etc.), per-device positions (resume only), and append-only **evidence** of content that was actually visible for a dwell threshold. The read set is derived from evidence minus explicit unread/reset masks; coverage, contiguous frontier, furthest read and `suggested_finish` are derived. `finished` is explicit. A jump, open, TOC/search navigation or reflow emits a position and **zero evidence**. Canonical units: pages for fixed-layout assets (PDF in v1); Unicode code points of a text model for reflowable EPUB (ADR-012).  
**Consequences:** The reader's layout-driven tracking controller emits visible ranges after dwell; the server needs evidence/mask range algebra with HLC-granular segments. UI shows read-map gaps, resume and coverage separately. This is the core differentiator and main correctness risk; it gets golden vectors, property tests and spike S1. See doc 04.

## ADR-003 — bsqlite + content-addressed blobs + in-process jobs

**Status:** Accepted for design · 2026-12-22 (supersedes the Rust/rusqlite SQLite driver choice; the data design is unchanged) · **Update 2027-01-01:** schema/migrations live in `packages/store`; backup/verify/restore/GC is the native `redspine-backup` CLI; background and explicit jobs run in detached Landlock-confined worker subprocesses with per-job quarantine and retention cleanup.

**Context:** Personal library scale (target D1: 5k works, 10k assets, 2M read-set intervals). The project exists to test Blood, and Blood v0.0.19 ships `bsqlite`/`sql`/`sql.sqlite`: a pure-Blood SQLite 3 reader/writer with WAL, transactions, savepoints, triggers, views, typed SQL, reader pool, prepared-statement cache and external-content FTS5.  
**Decision:** Use `bsqlite` + `sql.sqlite` as the database engine (file DB, WAL, single writer + small reader pool, `synchronous=FULL`, FK ON, explicit wall clock), external-content FTS5 with `unicode61` for search and Blood-side ranking, content-addressed blob files on disk, and a durable job table with Blood tasks/channels/schedule. No Rust/CGO SQLite in the baseline. Native SQLite wrapping is only a documented gap escape hatch.  
**Consequences:** We stay within bsqlite's SQL subset (no recursive CTE, RIGHT/FULL/NATURAL joins, GLOB/REGEXP/MATCH, custom collations, non-FTS5 virtual tables, UTF-16, general correlated subqueries, virtual columns); our schema/queries are tested on the ACID oracle and WAL reader pool. FTS5 ranking (BM25) is built in Blood (gap G-FTS-RANK). Backups checkpoint/copy DB + blobs with manifest, restore tested. See doc 03 §4 and research 07.

## ADR-004 — Per-user ops log, snapshot + compaction, and log epoch

**Status:** Accepted for design · 2026-12-22 (supersedes the earlier generic push/pull sketch)  
**Context:** Android must read and annotate offline, sometimes on two devices at once. A generic CRDT library is heavy, last-write-wins would lose evidence, and a single global change log mixes shared catalog state with private reading data and breaks after restoring a backup.  
**Decision:** Two logs. Each user has an append-only ops log with monotonic per-user `seq`; clients push idempotent ops (`op_id` UUID, HLC, `base_seq`) and pull by cursor. Merge rules are operation-specific: evidence unions, masks hide older evidence by HLC key, positions are per-device, annotations and reading state merge per field by HLC, sessions append idempotently, collections use per-item registers. Snapshots materialize state at `S`; ops ≤ S are compacted, `min_retained_seq = S+1`; cursors behind it get `410 cursor_expired`. A random `log_epoch`, regenerated on restore/rebuild, is required on push so clients resnapshot instead of advancing across a restored log. Shared catalog changes use a separate global `catalog_seq` log; catalog writes stay REST/server-validated.  
**Consequences:** Offline first is real; the server is the total order; permanent rejects never invalidate accepted evidence. Sync has golden fixtures, Blood property tests and multi-device simulation. Exact wire rules: doc 04 §6.

## ADR-005 — Blood-first reference implementation; Rust/Rune are donor/fallback only

**Status:** **Accepted — owner-directed 2026-12-22** (supersedes the Go proposal and the Rust + Rune baseline; Blood v0.0.19 released 2026-12-22, research 07)  
**Context:** The purpose of Redspine is to test Blood. Earlier choices (Go, then Rust + Rune) treated Blood as a future port target because no compiler was public. Blood v0.0.19 is now public and usable as early pre-alpha, with a self-hosting compiler, stdlib and first-party packages covering SQLite/FTS5, HTTP, crypto, ZIP/XML/PDF/image and UI — plus known gaps (no HTML5/XHTML builder, no PDF rasterizer, unaudited crypto/TLS, pre-alpha ownership checker, manual Android host). The owner directed that Blood be the first choice and that missing pieces be built in Blood or ported from Rust/other languages.  
**Decision:** Build the server, shared core/domain/text packages, WebView, Android app, reader and acquisition helper in **Blood**. For every gap use the order in ADR-014 (build in Blood → port from Rust/others → wrap an audited native library via FFI only when necessary). Rust/Rune are donor implementations and a gated UI fallback only (ADR-016); they are not part of the baseline build or runtime. Blood's compiler is pinned (v0.0.19 first) and upgraded deliberately.  
**Consequences:** The product is a real, demanding Blood test: server, web wasm, Android NDK UI, reader, SQLite/FTS5, HTTP, sync, acquisition. We accept pre-alpha compiler/ownership-checker risk (mitigated by pinning, tests, fuzzing, proxy/FFI boundaries, backups) and invest in missing pieces (XHTML/CSS parser, Blood ranking, Android platform bridges). Rust/Rune knowledge and code remain valuable as port sources and for differential tests, but no Rust/Rune runtime is required to ship v1. See docs 03, 05, 08 and research 07.

## ADR-006 — Android: Blood + `pkg/ui` Android with a Blood-native reader

**Status:** Accepted for design — pending spikes S4/S1 · 2026-12-22 (supersedes Kotlin/Compose/Readium and Rust/Rune proposals) · **Update 2026-12-29:** S4/S1/S2/S3 completed; Android app ships with the shared `redspine_client` shell + native Blood EPUB/PDF reader, Rune fallback unused.  
**Context:** Blood v0.0.19 ships `pkg/ui` (retained GPU UI), `ui.android` (pure-Blood surface driver), a C23/Vulkan/JNI `ANativeActivity` host, and compiler Android target/NDK code paths. It is not turnkey: host sources must be manually compiled with the NDK, app packaging is manual, platform services (camera, SAF, share, Keystore, background) and TalkBack bridging are not documented as built-in, and there is no Blood EPUB/PDF engine.  
**Decision:** Native Android app = Blood `android` package + `pkg/ui`/`ui.android` + the C23 host, producing a zero-Java `NativeActivity` APK; all UI/app logic in Blood. Reader = Blood `redspine-reader` (reflowable EPUB 2/3 subset using `redspine-xhtml` + `pkg/ui` text, rasterized PDF via `PageRasterizer`). Platform services = minimal C/JNI or Java shims only where an Android API has no NDK path, each in the gap register. v1 reader scope: reflowable EPUB + PDF pages; FXL/CBZ/CBR, PDF annotations/search/TTS, TTS/dictionaries post-v1.  
**Consequences:** Spikes S4/S1/S2/S3 are hard gates; missing text-layout/selection/a11y/packaging pieces get built or ported in Blood. If S4/S1 proves irrecoverable within the timebox, the owner may explicitly approve Rune only for the UI shell (ADR-016) while server/core/reader/sync remain Blood. See doc 05.

## ADR-007 — OpenBooks-style IRC acquisition is an optional Blood helper process

**Status:** Accepted for design · 2026-12-22 · **Update 2026-12-29:** shipped as the durable `acquire.irc` job inside `redspine_server` rather than a separate helper binary · **Update 2027-01-01:** background/explicit jobs now execute in detached Landlock-confined worker subprocesses with per-job quarantine and acquisition retention TTL cleanup (design 16).

**Context:** The owner wants OpenBooks' search-and-download workflow. OpenBooks (MIT, Go; v4.5.0, 2023-01-08) is a client for IRC Highway's `#ebooks`: search bot query, DCC-delivered result list, selected result echoed to request a file, DCC file receive, single-file archive extraction. It disables TLS verification, trusts arbitrary DCC addresses, has no timeouts/retries/queue/auth, and the channel distributes copyrighted books; the network is volunteer-run and rate-limits abusive clients.  
**Decision:** Disabled-by-default module in a separate Blood helper process (`redspine acquire-worker`) with no DB/API-token access. Explicit user config for network/channel/search bot/nick/limits — no hardcoded upstream. IRC TLS via audited OpenSSL FFI (not Blood `pkg/tls`), honest client version, ≥10 s search spacing, one search/download at a time, DCC nick/IP/port/size/deadline policy, `pkg/zip`/`std.compress` safe extraction in `quarantine/`. Results go through staged import; auto-approve opt-in per format. Android talks only to the server API. Redspine hosts/bundles no content and doesn't impersonate OpenBooks.  
**Consequences:** Acquisition outages never affect reading/cataloging; helper can be omitted/restarted. Legal responsibility/upstream etiquette rest on the operator; upstream acceptance of a non-OpenBooks client must be established before shipping. See doc 06 and research 03.

## ADR-008 — UUIDv7 IDs, revisions and hybrid logical clocks

**Status:** Accepted for design · 2026-12-22  
**Context:** Clients create annotations and scans offline; entities merge; REST edits race with other devices. Auto-increment IDs expose ordering and collide across clients; wall clocks are unreliable.  
**Decision:** UUIDv7 for all entity IDs (time-ordered, client-generatable; generator in Blood `core` if `std.uuid` lacks it); integer `revision` + ETag/If-Match for REST catalog updates; HLC strings for sync-field/evidence ordering; monotonic per-user `seq` for pull cursors and a global `catalog_seq` for catalog changes. Merges leave `merged_into_id` redirects. HLC physical time > 24 h ahead of server is rejected retryably; smaller skew is flagged.  
**Consequences:** Slightly larger keys than integers (acceptable at this scale); clients treat HLC/cursors as opaque; device clock skew is bounded, never fatal. See docs 02, 04 and 07.

## ADR-009 — Blood WebView on `pkg/ui` web, with a server-rendered fallback

**Status:** Accepted for design — pending spike S5 · 2026-12-22 (supersedes the Rust/Rune WebView and the earlier server-rendered-only admin) · **Update 2026-12-29:** S5 completed; Blood WebView ships at `/view` on `pkg/ui` web (wasm + JS host), so the server-rendered fallback was not needed.  
**Context:** Blood v0.0.19 has `pkg/ui` and `pkg/ui/web` (browser host: wasm window loader, quad/label renderer, DOM editor bridge, accessibility projection). It is early and unproven for an admin console; Blood's `pkg/http` server can also render HTML directly. Rune is no longer the baseline UI.  
**Decision:** WebView is a Blood UI app targeting the browser via `pkg/ui` web (wasm + JS host), served same-origin at `/view` from the server's embedded bundle, sharing `packages/ui` and typed API contracts with the Android app. If S5 fails, fallback is Blood `pkg/http` server-rendered HTML + small progressive JS. Neither fallback uses Rune or Node. Auth: `/api/v1/auth/web-login` sets HttpOnly, Secure-when-HTTPS, SameSite=Strict session cookie and returns a CSRF token kept only in app memory; unsafe requests send `X-CSRF-Token`; device Bearer tokens are never used in the browser. Strict CSP allowing only same-origin scripts and whatever wasm execution requires (`wasm-unsafe-eval`), fallback page for unsupported browsers.  
**Consequences:** No Node/SPA framework; the admin is another Blood test surface. Browser/GPU/wasm compatibility, startup, size and keyboard/a11y are S5 gates. See docs 03, 07 §2.4 and research 07.

## ADR-010 — Contract-first API and SQL schema

**Status:** Accepted for design · 2026-12-22  
**Context:** The server, WebView, Android app, reader and donor/port code must not fork behaviour; Blood is pre-alpha and APIs may change between releases.  
**Decision:** The API contract (doc 07 + doc 04 sync section), SQLite schema and `contracts/` golden fixtures (including `contracts/reading/` vectors, provider/ingest corpora, mock IRC/DCC) are the normative boundary. DTOs/routes live in the Blood `api` package; OpenAPI/route tables are generated or checked from them. Every component and any donor implementation is verified against the same fixtures with Blood-native tests (`blood test`, property tests/shrinking, `pkg/verify` where useful). Contract fixtures are added with features, not afterwards.  
**Consequences:** Up-front discipline; less freedom to change shapes silently. Breaking changes require an API version and migration notes. See doc 07 §11 and doc 03 §8.

## ADR-011 — Physical copy lifecycle

**Status:** Accepted for design · 2026-12-22  
**Context:** A home library includes lent, borrowed, lost and sold copies; owning a book and having it physically on the shelf are different facts. Prior art either ignores physical copies or tracks only a location string.  
**Decision:** Copies carry `ownership_status` (`owned`, `lent`, `borrowed`, `sold`, `lost`), plus optional `lent_to`/`lent_at`, `location`, `condition`, acquired date/price. Setting a loan sets `lent` in the same action; returning restores `owned`. Sold/lost copies remain for history and reading state but are excluded from the default "in my library" view.  
**Consequences:** Copy filters/counts distinguish "catalogued" from "present". No separate loan-history table in v1. See doc 02 §3.4.

## ADR-012 — EPUB read evidence uses a render-independent text model

**Status:** Accepted for design · 2026-12-22  
**Context:** Rendered page numbers change with font, margins and screen; third-party synthetic positions depend on toolkit internals. The Blood-native reader owns layout, so canonical ranges can be carried by our own laid-out text runs.  
**Decision:** At ingest the server and app verifier build `epub_text_v1` via the shared Blood `text` package: per-spine normalized DOM text (NFC, ASCII-whitespace collapse, Unicode code points, weight ≥1 per spine item), cumulative manifest and `text_model_hash`. Evidence ranges are global code-point offsets. The Blood reader maps its laid-out runs directly to those offsets for visible-range evidence, selection, highlights and in-book search; it validates the manifest before tracking and disables evidence with a diagnostic on mismatch. Redspine's own `ReaderLocator` (`epub_flow` or `fixed_pages`) is used for resume/navigation, never as the union key. Fixed-page assets use page units. A layout or compiler/UI change cannot alter what was read.  
**Consequences:** Requires a Blood XHTML/CSS parser and long-form layout (gaps G-XHTML/S1). In exchange, read history survives reflow and UI upgrades, highlight anchors are exact without quote matching, and no DOM/JS bridge is needed. Hidden/footnote/ruby DOM text is in the model if included; explicit finished remains authoritative. See doc 04 §2 and §10.

## ADR-013 — One Blood workspace with a pinned compiler

**Status:** Accepted for design · 2026-12-22 (supersedes the Rust Cargo workspace ADR) · **Update 2027-01-01:** pin has progressed from v0.0.19 through v0.0.26 (M41–M42) to **v0.0.30** (M63 → M69); root workspace layout is summarized in design 03/codebase-map.

**Context:** Server, shared logic, reader, Android app and WebView must not drift, and Blood has no backward compatibility before 1.0.  
**Decision:** A single Blood workspace (`workspace.blood` + `package.lock`) holds `core`, `text`, `xhtml`, `api`, `store`, `metadata`, `ingest`, `acquire`, `reader`, `ui`, `web`, `android`, `server`, `cli`, `ffi`. Pin Blood **v0.0.19** initially (later tagged releases via deliberate upgrade commits); all first-party packages come from the matching Blood repo tag via `package.lock`; no floating refs. Pure packages (`core`, `text`, `xhtml`, `api`) have `caps: []` and no FFI. UI packages are the only target-specific entries (wasm/android). Upgrades run `blood check`, `blood test`, `blood lint`, server/web/Android builds, golden vectors, benchmarks and smoke tests.  
**Consequences:** Shared types/validation/text/layout/UI in one language, maximal Blood testing surface. Costs: pre-alpha compiler changes every release, manual Android/web host work, and gap investments (ADR-014). Rust/Rune are not in the baseline. See doc 03 §2.

## ADR-014 — Gap policy: build in Blood → port → audited FFI

**Status:** Accepted for design · 2026-12-22  
**Context:** Blood v0.0.19 covers much of Redspine but lacks an HTML5/XHTML tree parser, long-form reader layout/selection, FTS5 BM25 ranking, native TLS/provider egress, an audited KDF in production, PDF rasterization, and Android camera/SAF/share/Keystore/background/a11y bridges. The owner's rule: Blood first; whatever is missing gets built or ported from other languages like Rust.  
**Decision:** For each gap, in order: (1) **build in Blood** in a small tested package; (2) **port** the algorithm/data model/tests from a permissively licensed Rust/other implementation with attribution and differential fixtures (initial candidates: HTML5/XHTML parser subset from html5ever-style logic, CSS/selector subset, BM25, Rune/Parley text-layout and selection ideas, URL helpers); (3) **wrap an audited/necessary native library via FFI** only when building/porting is impractical or security demands it (libsodium/argon2, OpenSSL/libcurl for egress TLS, PDFium, platform JNI bridges). Every wrapped gap gets an entry in `docs/gap-register.md` (version, licence, ABI, granted capabilities, tests, removal trigger) and an ADR line. No Rust/Rune runtime dependency in the baseline; donor code may be used in spike branches to generate vectors/compare behavior.  
**Consequences:** Keeps the project honest about what is Blood vs borrowed. Gap work is planned and budgeted (M1 spikes, M4/M5 gaps), not hidden. FFI surface stays small and auditable. See doc 03 §3.2.

## ADR-015 — Security boundary: reverse-proxy TLS + native audited KDF/TLS egress

**Status:** Accepted for design · 2026-12-22  
**Context:** Blood v0.0.19 explicitly warns that `std.crypto` and `pkg/tls` are early pre-alpha/unaudited; TLS 1.3 only, no OCSP/CRL/resumption; Argon2 is outside constant-time checks; `std.Map` is unseeded; the ownership checker has known gaps. The server handles passwords, bearer tokens and untrusted files.  
**Decision:** Inbound TLS terminates at Caddy/nginx/HAProxy (or equivalent audited proxy); Blood listens on loopback and never uses `pkg/tls` in production. Outbound TLS (metadata providers, IRC helper) uses an audited native TLS library (OpenSSL/BoringSSL/libcurl) through the `ffi` package; password KDF and token HMAC/constant-time helpers use audited native libsodium/argon2 via FFI (`std.crypto.Argon2` stays as a tested alternate/dev layer so Blood crypto is exercised). Use `std.SecureMap` for untrusted keys. No fetched package except vetted first-party `ffi` wrappers gets `allow_ffi`. Operational secrets/settings (e.g. metadata provider API keys and IRC options) are stored in SQLite `app_setting` (never returned to the browser or written to logs) and are therefore **included in database backups**; backups must be kept private and protected/encrypted by the operator.  
**Consequences:** Blood still owns HTTP parsing, routing, storage, business logic, UI and crypto call-sites, while security-critical primitives have an auditable native boundary until Blood's crypto/TLS mature and are audited. Any production use of Blood-native crypto/TLS requires a new ADR after audit. Risk of pre-alpha ownership-checker bugs remains accepted for this test project, mitigated by pinning, tests, fuzzing and the proxy. **Update (2026-12-29):** native egress/KDF boundaries are implemented (`packages/egress`, libsodium), and IRC TLS certificate/hostname verification is opt-in/off by default for legacy servers; backup confidentiality now depends on protecting/encrypting backups because `app_setting` secrets are included. See doc 03 §6 and research 07.

## ADR-016 — Blood `pkg/ui` first for web and Android UI; Rune only as gated fallback

**Status:** **Accepted — owner-directed 2026-12-22** (supersedes Rune-as-baseline ADR-006/009)  
**Context:** The owner's earlier Rust + Rune direction aimed to make a later Blood port easier. With Blood v0.0.19's release, `pkg/ui` now targets desktop, iOS, Android and web; the project's purpose is testing Blood, so using Rune would test Rust instead. Rune is more mature on Android/web today and remains available as a fallback/donor.  
**Decision:** Blood `pkg/ui` (+ `ui.web`, `ui.android`, C23/Vulkan/JNI NDK host) is the primary UI stack for the WebView and Android app, sharing `packages/ui`. Rune is removed from the baseline build. If spike S4 (Android host/packaging/text/IME/a11y) or S5 (web host/browser matrix) fails irrecoverably within its timebox, Rune may be used **only for that UI shell** after an explicit owner decision, while the server, domain, sync, reader and storage remain Blood; the fallback is recorded in the gap register and revisited each Blood release.  
**Consequences:** We test Blood end-to-end: server, wasm web UI, Android NDK UI, reader, SQLite. More native host/porting work in M1–M3; risk of Blood UI gaps blocking app progress. Rune/Rust capabilities (research 06) remain documented as fallback/donor knowledge. See docs 05 and 08.