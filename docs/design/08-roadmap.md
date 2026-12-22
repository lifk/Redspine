# 08 — Roadmap and verification plan

**Status:** working draft · 2026-12-22  
**Depends on:** all design docs. **Purpose:** order the work so the riskiest promises are tested first, each milestone has an observable exit, and no milestone depends on Blood shipping.

No calendar dates are promised. Milestones are ordered by dependency and risk. Effort labels are relative (S/M/L), not estimates in weeks. The reference stack is **Rust + Rune** (ADR-005/006/013).

---

## 1. Build order at a glance

```text
M0 Design review & owner decisions (Rust + Rune confirmed)
 │
 ├──────────────► M2 Reader + Rune platform proof (EPUB renderer/tracking, PDF, Android host, Web admin shell)
 │                     │  S1 go/no-go for the Rune-native EPUB renderer
 ▼                     ▼
M1 Rust server foundation ─► M3 Core client + sync + web admin ─► M4 Catalog, metadata & capture ─► M5 IRC helper ─► M6 Polish & v1
                                                                                                         │
Blood v0.0.19 released; B1 core-port spike can start in parallel; production review 2027-06-30 ──┘ (post-v1 port)
```

- **M1 and M2 can run in parallel** after M0. M2 depends only on `sanguine-core`/`sanguine-text`/`sanguine-reader` prototypes and Rune — not on the full server.
- **M3** is the first usable product: library, Rune-native reader, truthful offline sync, and a working Rune Web admin for catalog chores.
- **M4** adds fast capture and metadata (scanner, uploads, providers, Calibre import).
- **M5** adds OpenBooks-style acquisition through the Rust helper, after core is solid and upstream acceptance is checked.
- **M6** hardens and releases. Nothing in M1–M4/M6 depends on M5 or on Blood.

| Milestone | Effort | Primary area | Exit evidence |
|---|---|---|---|
| M0 Design review | S | owner + agents | decisions recorded; docs reviewed |
| M1 Rust server foundation | M–L | server/store | contract tests, D1 benchmark, backup/restore |
| M2 Reader + Rune platform proof | L | reader + Android + web | S1–S7 results; renderer/PDF/browser go/no-go |
| M3 Core client + sync + web admin | L | Android + web + server | acceptance 4, 5, 6, 8; convergence fuzz |
| M4 Catalog, metadata & capture | L | server + Android + web | acceptance 1, 2, 7, 9, 10; provider/ingest/scan tests |
| M5 IRC acquisition | M | server helper + UI | mock-server suite; live smoke if upstream accepts |
| M6 Polish & v1 | M | all | all v1 acceptance scenarios + measurements/known gaps |

*(S/M/L are relative: S = small, L = largest.)*

---

## 2. M0 — Design review and owner decisions

**Goal:** confirm the product and stack decisions before code.

**Already settled by owner direction (2026-12-22):** Rust workspace; Rune UI for web admin and Android app; thin Kotlin Android host; Rune-native reader for EPUB/PDF.

**Still to confirm / defaults**
- Q1 name and IDs (`Sanguine`, `dev.luis.sanguine` placeholder).
- Reader v1 scope: reflowable EPUB with documented style subset + PDF pages; FXL/CBZ/CBR/PDF text annotations/TTS post-v1. Confirm this trade-off.
- Q2 single-owner UI first, household later; Q5 manual staged import from IRC by default; Q7 stats retention; Q8 Calibre importer in v1.
- Provider keys: Google Books key, optional Hardcover token (Open Library works without a key).
- Repository visibility/licence (TBD).

**Exit**
- `docs/decisions.md` reflects owner answers; blocking questions resolved; no code required.
- The v1 scope in doc 01 is accepted as the definition of done.

---

## 3. M1 — Rust server foundation

**Goal:** a real Rust server with durable storage, auth, catalog and benchmarks — no reader or providers yet.

**Scope**
- Workspace scaffold (doc 03 §2): `sanguine-core`, `sanguine-api`, `sanguine-store`, `sanguine-server` first; toolchain pinned (`rust-toolchain.toml`), lints (`clippy -D warnings`, `#![forbid(unsafe_code)]`), license/CI.
- SQLite store: migrations, WAL pragmas, single writer thread + read pool, FTS5 verification, `sanguine check`; catalog tables, identifiers, claims/locks, images, jobs, idempotency keys, sessions/devices/pairing codes/web sessions.
- `sanguine serve|backup|restore|check|admin` CLI; config + `secrets.toml`; `tracing` logs; `/healthz` and basic `/admin/status`; static `/admin` placeholder page.
- Auth: setup, device login + pairing codes, Bearer middleware, web-login session cookie + CSRF (contract-tested even before the Rune Web admin UI is finished), rate limits.
- Catalog API: works, editions, copies (physical/digital metadata), contributors, series, identifiers, genres (seeded tree), tags, images/blob serving, soft delete, merge; ETag/If-Match; Idempotency-Key.
- Durable job queue (dispatcher, workers, leases, retries, dedupe, cancellation) with tests; backup/restore + restore test.
- Contract fixtures for implemented endpoints + generated OpenAPI; D1 fixture generator and benchmark harness; first `docs/measurements/M1-foundation.md`.
- CI: format, clippy, tests, `cargo audit`/`deny`, migration checks.

**Out of M1:** reading/sync ops, uploads/ingest, metadata providers, acquisition, Android app, full Rune Web admin.

**Exit criteria**
- Auth (device + web cookie/CSRF), catalog, images and merge contract tests pass.
- Work + edition + copies + genres/tags/collections round-trip through the API with FTS and cursor pagination correct.
- D1 budgets that apply (cold start, search/list p50/p95, idle RSS, SQLite driver, backup/restore) are measured and recorded; misses have a cause/next action.
- `sanguine check` detects missing/corrupt blob and FTS inconsistency in fault tests; backup → wipe → restore reproduces DB + blobs.
- Server builds from a clean checkout with the pinned Rust toolchain; no unsafe code in our crates.

**Stop/go:** if the chosen SQLite driver/serialization misses budgets or shows contention, switch driver/locking strategy at the store boundary before building more.

---

## 4. M2 — Reader and Rune platform proof (load-bearing spikes)

**Goal:** retire the biggest technical risks — the Rune-native EPUB renderer/tracking, selection/highlights, PDF rasterization, Android host bridges and Rune Web viability — on a thin vertical slice before building the full client.

**Scope**
- **Shared logic:** `sanguine-core` interval/mask algebra, HLC, ReaderLocator, tracking controller, golden vectors in `contracts/reading/`; `sanguine-text` `epub_text_v1` parser/normalizer/manifest/hash with tests; reference token-bucket tests for later.
- **Reader prototype:** `sanguine-reader` parsing reflowable EPUB 2/3, flow tree + CSS subset, Rune text layout into pages/rows, canonical range mapping, TOC, in-book search lookup; selection/highlight geometry prototype; PDF page model + `PageRasterizer` bake-off.
- **Android shell:** `sanguine-android` bare Rune app (`android_main!`, pinned Rune rev), local EPUB/PDF pick and open, bare reader/chrome; S1–S4 spikes; Rune Android host build with NDK/SDK; Kotlin `ScanActivity`/`IntentBridge` prototypes if needed for S4.
- **Web shell:** `sanguine-web` Rune Web build (`--dual-gpu`) with a login screen calling the M1 web-login endpoint (or a fixtures server) + one catalog screen; browser matrix, CSP, startup/size measured (S5).
- **Spikes S1–S7** (doc 05 §10): each gets `docs/measurements/M2-Sx.md` with numbers and go/no-go.
- **Sync prototype:** in-memory or test-store service enough to run S6 convergence fixtures; not user-facing yet.

**Exit criteria**
- **S1** passes on the 10-book reflowable EPUB corpus: jump/reflow invariants, canonical coverage from layout, typographic/style coverage of the agreed subset, performance/memory targets. If it fails, narrow the supported-style contract and/or fix the renderer before M3; do not add a Kotlin WebView reader.
- **S2** passes exact canonical selection/highlight mapping, or v1 selection scope is explicitly reduced and documented.
- **S3** chooses a PDF backend and records corpus limits (max size/pages, memory, page-turn latency); if no backend passes, PDF slips to v1.1 and doc 01 is amended.
- **S4** proves Rune Android lifecycle/Keystore/SAF/intent/scanner bridges with no UI in Kotlin; **S5** proves Rune Web builds and logs in on the desktop browser matrix with CSP and acceptable startup/size.
- **S6/S7** have first-pass results (convergence, performance/accessibility) with any gaps tracked.
- Rune rev + Cargo.lock + `docs/versions.md` committed; Android APK and Web bundle build from the tagged tree.

**Stop/go:** S1 is a hard gate for the Rune-native EPUB reader. If neither S1 nor a narrowed-style variant can pass within the milestone, pause M3 reader work and present measured options to the owner (invest more in renderer vs. re-scope formats) before building the full library UI.

---

## 5. M3 — Core client, sync and web admin

**Goal:** the first genuinely useful product: a Rune Android app with library, Rune-native EPUB/PDF reader, annotations and truthful multi-device sync, plus a working Rune Web admin for catalog chores.

**Scope**
- **Server reading + sync:** per-user ops log, `sync_op`/`processed_op`/`sync_snapshot`, all doc 04 §6.2 op types, HLC/clock checks, per-device positions, evidence/mask range algebra + materialized read state, annotations with per-field merge + tombstones/conflict copies, collections, sessions, log epoch; snapshots, ops pull, compaction, catalog log + `/sync/catalog`; derived views.
- **Android (Rune):** local SQLite mirror + migrations, app entry/state/navigation, pairing/login with Rune Keystore credentials, snapshot/outbox/sync, Library/search/filter/book detail, reader using the S1–S3 path (pagination/scroll, themes/typography, TOC, search, bookmarks, selection/highlights/notes, read map), downloads (resumable, hash-verified), stats, offline flows, sync diagnostics. PDF per S3 outcome. PDF annotations/search/TTS and FXL/CBZ are not in M3.
- **Rune Web admin (functional):** login/session handling with CSRF, library browse, metadata edit/lock, genre/tag management, device/session list, basic system status. Import review, duplicate center, jobs, acquisition config can land in M4/M5 but their APIs exist.
- **Tests:** golden vectors in Rust + Rune; convergence fuzz (5 devices, duplicate/reorder/partial failure) against the real service; cursor/compaction/epoch; outbox crash matrix; reflow equivalence; annotation concurrency; Rune headless snapshot/element-tree tests for shared UI; Android device/emulator tests for lifecycle/reader/sync; web browser smoke for login + one admin flow.
- **Measurements:** `docs/measurements/M3-sync.md`, `M3-android-perf.md`, `M3-web-admin.md`.

**Exit criteria**
- Product acceptance scenarios 4, 5, 6, 8 pass on real Android device(s) + real server; the Rune Web admin login/catalog/metadata-edit portion works in a supported desktop browser. (Scenario 10's import-review flow and the scan/upload/metadata scenarios wait for M4.)
- Server and app derive identical read sets, coverage, frontier, latest-per-device positions, annotation state and collections from the same golden schedules.
- 410 snapshot and epoch-mismatch recovery pass; a device offline past compaction converges with outbox intact.
- Server sync and Android start/reader-open budgets are measured; misses recorded with cause/next action. Rune Web admin passes the browser matrix and CSP/CSRF checks.
- Backup/restore with reading/sync state passes.

**Stop/go:** no user-facing sync release until convergence fuzz and crash matrix are green. Reading UI may be used locally earlier.

---

## 6. M4 — Cataloging, metadata and capture

**Goal:** deliver fast add and enrichment: scan a stack of books, share ebooks, get good metadata, import Calibre.

**Scope**
- **Server ingest (Rust):** upload sessions, inbox watcher, staged imports, sniffing/hardening, analysis job (EPUB text model via `sanguine-text`, PDF page count, DRM/unsupported rejection, fixed-layout/CBZ rejected), approval/rejection, blob GC; auto-approve eligibility/states.
- **Metadata:** Rust provider adapters (Open Library, Google Books with key, Hardcover optional, Internet Archive public-domain metadata later/optional), file-embedded extractors; normalization, candidates, ranking/merge, claims/locks, needs_review, cover pipeline, token buckets/cache/backoff; batch enrichment.
- **Android capture (Rune + thin Kotlin):** `ScanActivity` (CameraX+ZXing, continuous), JNI result channel, Rune scan queue/Review scans/manual entry/details; `IntentBridge` for share/open-with, SAF picker via Rune; resumable upload, Imports list + review; book detail metadata edit/conflicts, genre/tag/collection actions; local SQLite ISBN checks and pending scans.
- **Rune Web admin:** bulk ISBN paste/resolve, import review, duplicate center, metadata sources/conflicts, genre tree/tag management, Calibre import dry-run/report + run, jobs page, backup status.
- **Calibre import + export:** read-only importer in Rust (SQLite metadata.db read-only/copy + library files), dry-run, idempotent re-run, provenance; CSV/JSON export.
- **Tests/measurements:** scan state machine, provider fixtures, rate-limit fake clock, malicious EPUB/PDF corpus, Calibre fixture, ingest/scan benchmarks and a ≥ 30-book real-shelf trial; `M4-catalog.md`, `M4-ingest.md`, `M4-android-capture.md`.

**Exit criteria**
- Product acceptance scenarios 1, 2, 7, 9, 10 pass on real device(s) + server + web admin. (Scenario 3 acquisition waits for M5.)
- A 30-book real shelf sample gives usable matches; conflicts are visible, never silently replacing non-empty unlocked values; locked fields survive forced re-enrichment.
- Malicious files cannot escape quarantine/write outside temp or crash the server; DRM/unsupported/fixed-layout files fail with clear stable codes.
- Calibre dry-run on a real library reports unmapped/unsupported items and re-run is idempotent; source files remain byte-identical.
- Scanner pass criteria met (first-scan success/latency on real ISBN barcodes); lookup/ingest budgets measured; provider rate limits honored in tests.

**Stop/go:** if real-shelf metadata quality is poor with Open Library + Google Books + Hardcover, tune ranking/fixtures and consider ISBNdb before calling the milestone done; do not hide conflicts with automatic overwrites.

---

## 7. M5 — IRC acquisition (optional module)

**Goal:** add OpenBooks-style search/download safely as an optional Rust helper, without risking the core.

**Precondition:** establish upstream acceptance/format with the target IRC network using a non-OpenBooks client identity. If not accepted, M5 does not ship as working; the output is the finding plus the module disabled.

**Scope**
- `sanguine acquire-worker` (same multi-call binary, separate process): JSON-line/local RPC with per-spawn token, no DB access, quarantine-only workspace; verified IRC TLS, honest CTCP VERSION, NAMES tracking, PING/PONG, search send/receive, result DCC receive/parse, download request, DCC policy (nick/IP/port/size/deadline), safe single-file archive extraction, hashing, cleanup on cancel.
- Server orchestration: config (write-only secrets), enable/disable, search/request tables + TTL, jobs with waiting-remote sub-state, queue/spacing limits, helper supervision/restart, quarantine hand-off to staged import (unverified-external marker, manual review default).
- Rune Web admin: acquisition configuration/status/queue + legal/etiquette notice; Rune Android Acquire screen: search, results, request, queue/status, staged import link, disabled/error states.
- Tests: mock IRC + mock DCC servers covering happy path, malformed results, timeouts, private/wrong IP, disallowed port/nick, oversized files, archive traversal/bomb, multi-file archive kept, cancel, helper crash/restart, upstream refusal; no live-channel test in CI. Optional manual live smoke behind an explicit flag.
- Measurements/notes: `docs/measurements/M5-acquisition.md` (mock throughput/latency; live smoke result or refusal).

**Exit criteria**
- Product acceptance scenario 3 passes against the mock IRC/DCC environment; if upstream accepted, one live smoke search+download+review does too (otherwise documented as blocked by upstream).
- Module off by default; with no config no network calls are made; adversarial peer tests cannot connect the helper to private/loopback addresses or write outside quarantine.
- Core server tests remain green with the helper absent/killed.

---

## 8. M6 — Polish and v1 release

**Goal:** everything v1 needs to be trustworthy, comfortable and supportable.

**Scope**
- **Android polish:** Material-like Rune design pass (light/dark/sepia/OLED reader themes, empty/error/loading states, tablet layout, onboarding clarity), accessibility fixes + written TalkBack script, 30-minute reading soak, storage management, release signing instructions, APK size report, Rune version bump check.
- **Rune Web admin polish:** complete remaining admin screens, keyboard/accessibility pass, Wasm size/split optimisation (`--split` if helpful), unsupported-browser fallback, CSP headers verified behind the documented reverse proxy.
- **Security review:** auth/pairing/tokens, web cookie+CSRF/CSP, upload/archive/DCC boundaries (if M5 shipped), secret handling, rate limits, dependency audit, HTTPS/self-signed setup docs, no secrets in logs/backups.
- **Ops docs:** README quick start, installation (systemd/Docker), reverse-proxy TLS example with CSP headers, backup/restore runbook, upgrade notes, privacy/no-telemetry statement, provider setup, IRC legal/etiquette notice, troubleshooting/health checks, Rune pin/bump runbook.
- **Verification:** run every acceptance scenario on a real device + clean server + supported browser; measure all doc 01 §6.2 budgets on D1 (spot-check D2); record `docs/measurements/M6-v1.md`; test migration from M1/M3 schema and Android SQLite upgrade.
- **Release artifacts:** tagged `sanguine` binaries for target Linux architectures, Android APK, Rune Web bundle embedded in the server (build id reported), OpenAPI snapshot, checksums, `docs/versions.md` with Rune rev and crate versions.

**Exit criteria**
- All eleven v1 acceptance scenarios in doc 01 §7 pass, or any unavoidable external blocker (e.g. IRC upstream refusal) is explicitly recorded with the affected scenario marked blocked, not passed.
- Every non-functional budget has a measured value or an explicit "not met + plan/decision" note.
- No open P0/P1 bugs; high/medium findings from security review fixed or explicitly accepted with rationale.
- Docs and decisions match shipped behaviour; local link/anchor checks pass.

---

## 9. Cross-cutting tracks

### 9.1 Blood watch (does not block any milestone)
- Rust modules sit behind the contracts (doc 03 §3). **Blood v0.0.19 was released on 2026-12-22** (public compiler, std, 87 packages including `bsqlite`/`sql.sqlite`, `pkg/http`, `std.crypto.Argon2`, `pkg/zip`, `pkg/xml`, `pkg/pdf`, `pkg/ui`); see [research 07](../research/07-blood-v0.0.19-release.md). It is early pre-alpha: unaudited crypto/TLS, ownership-checker gaps, no back-compat before 1.0, private-CI non-reproducible archives.
- **B1 pure-core port spike is unblocked now** (≤ 2 engineer-weeks; optionally after M1/M2 has real golden vectors): port interval/mask algebra + HLC and/or `epub_text_v1` normalization/manifest to Blood against `contracts/reading/`. No Blood in production runtime paths until production gates pass.
- Optional **B1.5 server-slice spike**: `bsqlite`/`sql.sqlite` schema/FTS5 subset + `pkg/http` API + Argon2 behind Caddy, benchmarked against the Rust implementation; this is a spike branch, not production.
- Production conditions before any port beyond spikes: audited or FFI-backed KDF, reverse-proxy TLS, ownership-checker/security track record, several stable 0.x releases, our schema/FTS5/ACID/WAL-reader benchmark passing, acceptable build provenance. Review dates: **2027-06-30** production-readiness review (if unmet, drop Blood from the production roadmap and keep it optional/experimental) and **2027-12-22** follow-up.
- If production conditions pass: B2/B3 sandboxed workers, B4 edge last. UI stays Rune/Rust; a Blood `pkg/ui` Android/web port is a separate future spike.

### 9.2 Rune pin and UI verification track
- Pin one Rune `dev` rev; record in `docs/versions.md`; bumps are dedicated commits with Android APK, Rune Web dual-GPU build, headless snapshot re-baseline and reading golden suite (doc 03 §3.5).
- Use Rune headless snapshots/element-tree/scripted-input tests for shared components and key screens; Android emulator/device tests for native bridges and rendering; real-browser tests for WebGPU/WebGL2 admin.
- Watch upstream Rune issues for Android host APIs we rely on (file picker, Keystore credentials, inspect socket) and file bugs/issues upstream rather than carrying silent forks.

### 9.3 Verification assets from day one
- `contracts/` JSON fixtures: API request/response, reading golden vectors, sync op schedules, metadata provider fixtures, ingest corpus, Calibre fixture, mock IRC/DCC.
- `docs/measurements/`: one file per milestone/spike with dataset, tool, date, numbers and pass/fail; docs cite measured values instead of guessing.
- Fault-injection harness: clock, helper kill, crash between commit and flush, missing/corrupt blobs, provider 429/500/timeouts, upload interruption, outbox crash matrix.

### 9.4 Security and privacy as release criteria
- No analytics/telemetry; network calls only to configured server/providers. Personal reading data is private per user; snapshots/pull authorize every section; web admin uses cookie+CSRF, never device tokens.
- Untrusted boundaries: uploads, archives, EPUB/PDF parsers, metadata HTML, provider payloads, IRC/DCC (optional), HTTP input. Each has a test corpus and explicit size/time limits before M6.

### 9.5 Documentation discipline
- Any change to a contract, range rule, merge rule or threshold updates the affected design doc and golden vectors in the same change.
- ADR log records supersessions; feature flags/defaults (auto-approve, acquisition off, etc.) are stated in docs and admin UI.

---

## 10. Post-v1 candidates (not scheduled)

In rough order of expected value, to be re-ranked after real use:

1. **More reading formats:** fixed-layout EPUB, CBZ comics via the page-rasterization pipeline; CBR; format support judged by the reader spike.
2. **PDF richness:** text extraction, search, highlights/notes, TTS, larger-document tuning.
3. **EPUB reader depth:** advanced CSS subset (tables/ruby/floats beyond basics), TTS via the reader engine, dictionaries/translation hand-offs, read-aloud (evidence only for visible pages).
4. **Public-domain / OPDS browsing:** Project Gutenberg OPDS/catalog, Standard Ebooks feeds, user-added OPDS catalogs → staged imports (research 03 §3, §7.3 here).
5. **Interop gateways (position-only):** KOSync endpoint for KOReader, Kobo sync state, OPDS Progression; positions only, never inferred evidence (doc 04 §7).
6. **Reading stats enrichment:** calendar/year reviews, streak details, reading goals; optional reading passes for per-reread coverage.
7. **Smart collections / saved filters, lending history/reminders, household UI, iOS/desktop clients.**
8. **Blood port stages B1–B4** if and when gates pass.
9. **Background sync/upload scheduler** via thin Kotlin bridge (WorkManager/foreground service) if in-app resumable sync proves insufficient.