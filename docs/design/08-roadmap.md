# 08 — Roadmap and verification plan

**Status:** working draft · 2026-12-22  
**Depends on:** all design docs. **Purpose:** order the work so the riskiest promises are tested first, each milestone has an observable exit, and no milestone depends on Blood shipping.

No calendar dates are promised. Milestones are ordered by dependency and risk. Effort labels are relative (S/M/L), not estimates in weeks.

---

## 1. Build order at a glance

```text
M0 Design review & owner decisions
 │
 ├──────────────► M2 Reader proof (Android + Go text model + tracking spikes)  ── S1 go/no-go for EPUB engine
 │                     │
 ▼                     ▼
M1 Server foundation ─► M3 Core client + sync ─► M4 Cataloging, metadata & capture ─► M5 IRC acquisition ─► M6 Polish & v1
                                                                                                         │
Blood gates watched in parallel (review 2027-06-30) ─────────────────────────────────────────────────────┘ (post-v1 port)
```

- **M1 and M2 can run in parallel** once M0 decisions are recorded (M2 touches a small Go text-model package and a standalone Android reader shell; it does not need the full server).
- **M3** is the first usable product: library + reader + truthful offline sync.
- **M4** adds the fast-add and metadata promises (scanner, uploads, provider merge, Calibre import).
- **M5** adds OpenBooks-style acquisition, after the core is solid and upstream acceptance is checked.
- **M6** hardens and releases. Nothing in M1–M4, M6 depends on M5 or on Blood.

| Milestone | Effort | Primary owner | Exit evidence |
|---|---|---|---|
| M0 Design review | S | owner + agent(s) | decisions Q1–Q8 recorded; docs reviewed |
| M1 Server foundation | M–L | server | contract tests, D1 benchmark, backup/restore |
| M2 Reader proof | M–L | Android + server core | S1–S4 results; engine go/no-go |
| M3 Core client + sync | L | Android + server | acceptance 4, 5, 6, 8; convergence fuzz |
| M4 Catalog, metadata & capture | L | server + Android | acceptance 1, 2, 7, 9; provider/ingest/scan tests |
| M5 IRC acquisition | M | server helper + Android UI | mock-server suite; live smoke if upstream accepts |
| M6 Polish & v1 | M | all | all v1 acceptance scenarios + measurements/known gaps |

*(S/M/L are relative: S = small, L = largest.)*

---

## 2. M0 — Design review and owner decisions

**Goal:** agree on the product contract before code, and make explicit which decisions are still the owner's.

**Deliverables**
- This design set reviewed: docs 01–08, research notes 01–05, `docs/decisions.md`.
- Owner answers product doc Q1–Q8 and ADR-005 (Go reference now with gated Blood port) and ADR-006 (Readium stack, pending spikes). Defaults apply only if the owner chooses to defer.
- Repository scaffold decision: directory layout, license/visibility (not assumed here), CI target, package/app IDs.

**Exit**
- `docs/decisions.md` statuses reflect the owner's answers (accepted/superseded).
- Open questions that block nothing are listed; blocking ones (name, language path, repo hosting) are resolved.
- No code required, though a repo skeleton may be created.

**Risks to resolve here:** scope creep (audiobooks, OCR, conversion), unclear Blood expectations (doc 03 §3 and research 05 give the honest status), product naming.

---

## 3. M1 — Server foundation

**Goal:** a real Go server with durable storage, auth, catalog and a benchmark harness — no reader or providers yet.

**Scope**
- Go module layout matching doc 03 §2 (`catalog`, `search`, `assets`, `auth`, `jobs`, `httpapi`, `admin` skeleton, `config`); pure core packages with no I/O.
- SQLite migrations (users, devices, pairing codes, catalog tables, identifiers, claims/locks, images, jobs, settings), WAL pragmas, single-writer discipline, FTS5 setup and consistency check.
- Config file/env/flags, `sanguine serve`, `sanguine check`, `sanguine backup`, `sanguine restore`; structured logging; `/healthz` and `/admin/status` basic.
- Setup, login, pairing codes, device tokens, revoke; auth middleware, rate limits on auth.
- Catalog REST: works, editions, copies (physical/digital metadata), contributors, series, identifiers, genres (seeded tree), tags, images/blob serving, soft delete, merge; ETag/If-Match; Idempotency-Key.
- Minimal web admin login + catalog browse/edit (enough to verify sessions/CSRF); full admin grows in M4/M6.
- Durable job queue with tests (claim, retry/backoff, dedupe, lease expiry, cancellation).
- Contract test harness + generated OpenAPI for implemented endpoints; D1 fixture generator (5k works, 10k copies, 10k assets metadata) and benchmark scripts; first `docs/measurements/M1-foundation.md`.
- CI: format, vet, staticcheck, tests, race detector (where feasible), govulncheck, migration checks.

**Out of M1:** reading/sync ops, uploads/ingest, metadata providers, acquisition, Android.

**Exit criteria**
- Auth, catalog, images and merge contract tests pass.
- A work + edition + N copies + genres/tags/collections round-trip through the API with FTS and pagination correct.
- D1 dataset loads and the budgets in doc 01 §6.2 that apply (cold start, search/list p50/p95, idle RSS, SQLite driver choice) are measured and recorded; any missed budget has a written cause and next action.
- Backup → wipe → restore reproduces the DB and blobs on the test dataset.
- `sanguine check` detects a missing/corrupt blob and an FTS inconsistency in fault tests.

**Stop/go:** if the pure-Go SQLite driver misses budgets or busy handling under the concurrent read/write benchmark, switch to CGO SQLite now (repository layer only) before building further.

---

## 4. M2 — Reader proof (the load-bearing spike)

**Goal:** prove truthful read tracking end to end on a small vertical slice before building the full client or server. This milestone retires the largest technical risk (doc 04 §10, doc 05 §10).

**Scope**
- **Server core:** Go `textmodel` package implementing `epub_text_v1` (EPUB container/OPF/spine/XHTML text extraction, normalization, weights, manifest, hash); PDF page count via chosen parser; `fixed_pages` model for PDF/FXL/CBZ; JSON fixtures + golden vectors. Pure interval/mask algebra with reference implementation, property tests, `contracts/reading/` vectors.
- **Reader shell (Android):** minimal app with local file picker, Readium Kotlin 3.4.x pinned, `EpubNavigatorFragment` and `PdfNavigatorFragment` + PDFium; bare reader screen; Settings stub. No server auth yet.
- **Tracking controller + JS bridge:** `evaluateJavascript` index/visible-range helper, normalization parity with Go, manifest validation; exposure accumulation, dwell, evidence emission in memory/Room; page-based tracking for PDF; trace logs.
- **Spikes S1–S4** (doc 05 §10): S1 canonical tracking/parity on 10 EPUBs + 3 PDFs, S2 annotation anchors, S3 PDFium corpus, S4 Compose/Fragment lifecycle. Each has a written `docs/measurements/M2-Sx.md`.
- **Minimal sync prototype** (in-memory or server test endpoint) sufficient to verify two simulated devices with S6-style scenarios; not user-facing yet.

**Exit criteria**
- S1 passes all golden invariants: jump to 90% adds zero evidence until dwell; reflow adds none; same passage under ≥ 6 layouts yields identical covered code points; no sequential holes; PDF pages exact. Go and JS produce identical per-spine weights/hashes on the parity corpus.
- S2 and S3 have explicit pass/fail with numbers and a chosen path:
  - S1 fail → choose bridge fix or Foliate-js fallback before M3; do not silently relax the invariant.
  - S2 fail → add an app-managed CFI/DOM anchor layer; highlights do not ship without the pass criterion.
  - S3 fail → choose PDF fallback/limits; PDF scope may shrink before user-facing work.
- S4 passes or reader is moved to its own activity.

**Stop/go:** S1 is a hard gate for the canonical EPUB model. If neither Readium+JS nor Foliate-js can pass S1 within the milestone, pause M3, present the measured options to the owner, and decide (including the option of a clearly labelled degraded mode) before building the full library/sync UI.

---

## 5. M3 — Core client and sync

**Goal:** the first genuinely useful product: catalog library on the phone, offline EPUB/PDF reading, annotations and truthful multi-device sync.

**Scope**
- **Server reading + sync:** per-user ops log, `sync_op`/`processed_op`/`sync_snapshot`, ops service with all doc 04 §6.2 types, HLC/clock checks, per-device positions, evidence/mask range algebra and materialized read state, annotations with per-field merge + tombstones/conflict copies, collections, sessions, log epoch; snapshots, ops pull, compaction job, catalog log + `/sync/catalog`; sync status/read endpoints.
- **Android:** setup/login/pairing + Keystore token; Room schema + migrations; snapshot install, ops/catalog pull, outbox, WorkManager sync, diagnostics; library (search/filter/sort/continue reading/book detail with read map), downloads (resumable, hash-verified, remove), reader chrome (TOC, scrubber overlay, settings/themes/typography, EPUB search, bookmarks, highlights/notes via S2 path), stats; offline flows. PDF scope per S3; CBZ only if its spike passes (otherwise deferred).
- **Tests:** golden vectors in Go + Android; randomized convergence fuzz (5 devices, duplicate/reorder/partial failure) against the real service; cursor/compaction/epoch tests; outbox crash matrix; reflow equivalence; annotation concurrency; Android instrumentation against the reference/test server; Macrobenchmarks for cold start/reader open/jank.
- **Measurements:** `docs/measurements/M3-sync.md`, `M3-android-perf.md`.

**Exit criteria**
- Product acceptance scenarios 4, 5, 6, 8 pass on real Android device(s) against the server. (Scenarios needing scan/upload/metadata wait for M4.)
- Server and Android derive identical read sets, coverage, frontier, latest-per-device positions, annotation state and collections from the same golden op schedules.
- 410 snapshot and epoch-mismatch recovery tests pass; a device offline past compaction converges with outbox intact.
- Performance budgets for server sync and Android cold start/reader open are measured; misses recorded with cause/next action.
- Backup/restore with reading/sync state passes.

**Stop/go:** no user-facing sync release until convergence fuzz and crash matrix are green. Reading UI may be used locally earlier.

---

## 6. M4 — Cataloging, metadata and capture

**Goal:** deliver the fast-add and enrichment promises: scan stacks of books, share ebooks, get good metadata, import Calibre.

**Scope**
- **Server ingest:** upload sessions, inbox watcher, staged imports, sniffing/hardening, analysis job (EPUB text model + manifest, PDF/cbz page counts, DRM rejection), archive safety, approval/rejection, blob GC; auto-approve eligibility and import states.
- **Metadata:** provider adapters for Open Library, Google Books (key configured), Hardcover (token, optional), Internet Archive metadata/public-domain (optional), file-embedded extractors; normalization, provider-neutral candidates, ranking/merge, claims/locks, needs_review, covers pipeline (fetch, validate, derivative sizes, selection, provenance); token buckets/cache/backoff; batch enrichment.
- **Capture:** `POST /scans/resolve` with outcomes + idempotency; Android scanner (CameraX+ZXing, continuous, local duplicate check, pending queue, Review scans, manual entry/details); share/open-with import, resumable foreground upload, imports list + review; generic book detail metadata edit, genre/tag/collection actions (collections via ops); bulk ISBN paste + duplicate center + metadata conflict UI in web admin; Calibre read-only importer + dry-run report + CSV/JSON export.
- **Genres:** seeded editable hierarchy, admin CRUD, subject suggestions workflow, tag merge.
- **Tests/measurements:** scan state machine, provider fixtures, rate-limit fake clock, malicious EPUB/PDF corpus, Calibre fixture, ingestion benchmarks and small real-shelf trial (≥ 30 books); `docs/measurements/M4-catalog.md` and `M4-ingest.md`.

**Exit criteria**
- Product acceptance scenarios 1, 2, 7, 9 pass on real device(s) + server. (Scenario 3 acquisition waits for M5.)
- A 30-book real shelf sample yields usable matches; any metadata conflict is visible as a conflict rather than silently replacing a value; locked fields survive forced re-enrichment.
- Malicious file corpus cannot escape quarantine/write outside temp or crash the server; DRM/unsupported files fail with clear stable codes.
- Calibre dry-run on a real library reports unmapped/unsupported items and re-run is idempotent; original Calibre files remain byte-identical.
- Lookup/ingest budgets measured; provider rate limits honored in tests.

**Stop/go:** if real-shelf metadata quality is poor with Open Library + Google Books + Hardcover, tune ranking/fixtures and consider ISBNdb before calling the milestone done; do not hide conflicts with automatic overwrites.

---

## 7. M5 — IRC acquisition (optional module)

**Goal:** add OpenBooks-style search/download safely, as an optional helper, without risking the core.

**Precondition:** establish upstream acceptance/format with the target IRC network using a non-OpenBooks client identity. If not accepted, M5 does not ship as working; the milestone output is the finding plus the module disabled.

**Scope**
- `sanguine acquire-worker` helper (multi-call binary) with JSON-line RPC, per-spawn token, no DB access, quarantine-only workspace; IRC TLS verified, honest CTCP VERSION, NAMES tracking, PING/PONG, search send/receive, result DCC receive/parse, download request, DCC receive policy (IP/port/nick/size/deadline), safe single-file archive extraction, hashing, cleanup on cancel.
- Server orchestration: config (write-only secrets), enable/disable, search/request tables + TTL, jobs with `waiting_remote` sub-state, queue/spacing limits, worker supervision/restart, quarantine hand-off to staged import (unverified-external marker, manual review default), admin page for config/status/queue/legal notice.
- Android Acquire screen: search, results, request, queue/status, link to staged import review; disabled/error states.
- Tests: mock IRC server + mock DCC servers covering happy path, malformed results, timeouts, wrong/private IP, disallowed port/nick, oversized files, archive traversal/bomb, multi-file archive kept, cancel, worker crash/restart, upstream refusal; no live-channel test in CI. Optional manual live smoke test behind an explicit flag if upstream accepts.
- Measurements/notes: `docs/measurements/M5-acquisition.md` (mock throughput/latency; live smoke result or refusal).

**Exit criteria**
- Product acceptance scenario 3 passes against the mockIRC/DCC environment; if upstream accepted, one live smoke search+download+review does too (otherwise documented as blocked by upstream).
- Module is off by default; with no config, no network calls are made; malformed/adversarial peer tests cannot connect the worker to private/loopback addresses or write outside quarantine.
- Core server tests remain green with the helper absent/killed.

---

## 8. M6 — Polish and v1 release

**Goal:** everything a personal v1 needs to be trustworthy, comfortable and supportable.

**Scope**
- Complete web admin: import review, duplicate center, metadata conflicts, genre/tag management, Calibre import, jobs, devices, backup status, acquisition config/status, sync/system health.
- Android polish: design pass (Material 3, light/dark properly), empty/error/loading states, tablet layout, onboarding clarity, accessibility fixes (S5 + written TalkBack script), crash-free soak reading, storage management, backup exclusion settings, release build/signing instructions.
- PDF scope finalized per S3; CBZ included only if the CBZ spike passes; otherwise UI says unsupported (not half-working). EPUB scroll mode included only if S1 validated it.
- Security review: auth/pairing/token storage, upload/archive/DCC boundaries (if M5 shipped), CSRF/CSP, secret handling, rate limits, dependency audit, self-signed/HTTPS setup docs.
- Ops docs: README quick start, installation (binary/systemd/Docker), reverse-proxy TLS example, backup/restore runbook, upgrade notes, privacy/no-telemetry statement, provider setup, IRC legal/etiquette notice, troubleshooting/health checks.
- Verification: run every acceptance scenario on a real device + clean server; measure all doc 01 §6.2 budgets on D1 (and spot-check D2); record `docs/measurements/M6-v1.md`; test migration from M1/M3 schema and Android Room upgrade.
- Release artifacts: tagged server binaries for target Linux architectures, Android APK with release notes and version pin list; OpenAPI snapshot; checksums.

**Exit criteria**
- All ten v1 acceptance scenarios in doc 01 §7 pass, or any unavoidable external blocker (e.g. IRC upstream refusal) is explicitly recorded with the affected scenario marked blocked, not passed.
- Every non-functional budget has a measured value or an explicit "not met + plan/decision" note.
- No open P0/P1 bugs; high/medium findings from security review fixed or explicitly accepted with rationale.
- Docs and decisions match the shipped behaviour; docs link check passes.

---

## 9. Cross-cutting tracks

### 9.1 Blood watch (does not block any milestone)
- Keep server modules behind contracts; no Blood code in runtime paths until gates G1–G7 pass (doc 03 §3.4, research 05).
- Review dates: **2027-06-30** (no public compiler/source/Linux toolchain → drop Blood from server roadmap) and **2027-12-22** (SQLite/TLS/HTTP still undocumented or crypto unaudited → keep Blood to offline tools at most).
- If gates pass: run the timeboxed B1 offline-helper spike (≤ 2 engineer-weeks) against `contracts/reading/` and ISBN/catalogue export vectors; then B2 sidecars; edge last. Android remains Kotlin regardless.

### 9.2 Verification assets from day one
- `contracts/` JSON fixtures: API request/response, reading golden vectors, sync op schedules, metadata provider fixtures, ingest corpus, Calibre fixture, mock IRC/DCC.
- `docs/measurements/`: one file per milestone/spike with dataset, tool, date, numbers and pass/fail; docs cite measured values instead of guessing.
- Fault-injection harness: clock, worker kill, crash between commit and flush, corrupted SQLite page? (at least DB integrity + backup restore), missing/corrupt blobs, provider 429/500/timeouts.

### 9.3 Security and privacy as release criteria
- No analytics/telemetry; network calls only to configured server/providers. Personal reading data is private to each user; snapshots/pull authorize every section.
- Untrusted boundaries: uploads, archives, EPUB/PDF parsers, metadata HTML, provider payloads, IRC/DCC (optional), HTTP input. Each has a test corpus and explicit size/time limits before M6.

### 9.4 Documentation discipline
- Any change to a contract, range rule, merge rule or threshold updates the affected design doc and golden vectors in the same change.
- ADR log records supersessions; feature flags/defaults (auto-approve, acquisition off, etc.) are stated in docs and admin UI.

---

## 10. Post-v1 candidates (not scheduled)

In rough order of expected value, to be re-ranked after real use:

1. **Public-domain / OPDS browsing:** Project Gutenberg OPDS/catalog, Standard Ebooks new-releases Atom (membership OPDS with user's credentials), user-added OPDS catalogs, all feeding staged imports (research 03 §3, §7.3 here).
2. **Interop gateways (position-only):** KOSync endpoint for KOReader, Kobo sync state, OPDS Progression; import positions only, never infer evidence (doc 04 §7).
3. **PDF annotations/search:** secondary text/annotation layer or alternative engine; CBR/comics if CBZ works.
4. **TTS, dictionaries, translation hand-offs** in the Android reader; read-aloud can count evidence only if the visible page is actually displayed under the same policy.
5. **Reading stats enrichment:** calendar/year reviews, streak details, reading goals; optional reading passes for true per-reread coverage.
6. **Smart collections / saved filters** (Magic-Shelf-like rules), bulk editing enhancements, lending history/reminders.
7. **Blood port stages B1–B4** if and when gates pass.
8. **Household accounts UI, sharing features, iOS/desktop clients** if the owner wants them; avoid audiobook/AI/recommendation scope unless it becomes the product.