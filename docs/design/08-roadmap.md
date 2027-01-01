# 08 — Roadmap and verification plan (Blood-first)

**Status:** historical milestone and verification plan (older 2026-12-27 snapshot; originally drafted 2026-12-22). Current prioritized status and the single TODO list live in [design 15](15-unified-roadmap.md) and [DEVELOPMENT Status and verification](../DEVELOPMENT.md#status-and-verification). The milestone text below is kept for ordering/rationale history; strings/numbers in old status snapshots are frozen and not current verification.  
**Depends on:** all design docs. **Purpose:** test Blood by building the real product in it, while retiring the risky unknowns (Android/web UI hosts, reader engine, bsqlite fit, native security boundaries) before committing to full feature work.

No calendar dates are promised. Milestones are ordered by dependency and risk. Effort labels are relative (S/M/L), not estimates in weeks. The reference stack is **Blood-first** (ADR-005/006/009/013/014/015/016); Rust/Rune are donor/fallback only.

### Where current status lives (superseding this snapshot)

> **This page is historical.** See [`15-unified-roadmap.md`](15-unified-roadmap.md) for the current prioritized **Done / TODO** gap list across all four pillars (**Grimmory + OpenBooks + Mihon + LNReader**), and [DEVELOPMENT Status and verification](../DEVELOPMENT.md#status-and-verification) for current verification commands and evidence links.
>
> The original milestone plan below is kept as the ordering/rationale record; the product has progressed through **M0–M6** plus later phases beyond this snapshot. Verify current counts by running `bash scripts/verify-m2.sh` and checking the measurements/CI — do not treat older numbers on this page as current.

- **Toolchain:** Blood **v0.0.28** pinned in `.blood-version`/`workspace.blood` (upgraded 2026-12-30, [M60](../measurements/M60-blood-0.0.28-upgrade-community.md); previous v0.0.26 in [M42](../measurements/M42-blood-0.0.26-upgrade.md), v0.0.25 in [M41](../measurements/M41-blood-0.0.25-upgrade.md); see [research 19](../research/19-blood-ecosystem-2026-12-30.md) and design 15 item 4.6).
- **Server + storage:** root Blood workspace with `packages/server`, `client`, `web`, `sync-store`, `egress`, `metadata`, `cli`, `android`; `sql.sqlite` WAL + FTS5 (migrations 1–23), Argon2id/OpenSSL egress FFI, durable Landlock-confined worker subprocess jobs, resumable uploads/ingest, staged imports/auto-approve, covers, metadata providers (Open Library/Google Books/Hardcover + optional Amazon/Goodreads), reading/annotations/sync + archive compaction, libraries/shelves/facets/ratings, CBZ ingest + `media_kind`/`work_chapter`, declarative source plugins, IRC acquisition with quarantine/retention, options, `/view`, backup/restore/GC and Calibre import scripts.
- **Shared client + Android:** `redspine_client` shared UI is the Android main shell and Web UI (Phases 1–5 of [design 09](09-shared-client-parity.md)); native Android keeps pairing, offline EPUB/PDF reader (PDFium FFI), Keystore/TLS, reading outbox/sync, media bridges, JobScheduler background refresh/offline downloads and in-app APK update download/install. Designs 10–13 UI work and designs 14–17 manga/LN/source/parity work supersede the older snapshot descriptions below.
- **Verification:** current checks, commands and measurement links are in [DEVELOPMENT Status and verification](../DEVELOPMENT.md#status-and-verification); milestone records through M62 live in [measurements](../measurements/README.md).
- **Still open / post-v1 (current list in [design 15](15-unified-roadmap.md)):** full hardware v1 acceptance/TalkBack; PDF rotation/pinch zoom and PDF text highlights/notes/TTS; fixed-layout EPUB and CBR; camera ISBN scan queue, full offline catalog mirror; cover crop/extra sizes; extra metadata providers and edition-level re-enrichment; IRC SASL/public-network verification. See [design 13 §6](13-screen-catalog.md#6-deliberate-deferrals-and-current-limits) for current deferrals.

---

## 1. Build order at a glance

```text
M0 Design + Blood pin + gap register + owner decisions
 │
 ▼
M1 Platform & feasibility spikes (timeboxed, parallel)
   S4 Blood Android host/APK + platform bridges     S5 Blood Web admin host
   S1 Blood-native EPUB renderer + tracking          S2 selection/highlights
   S3 PDF rasterization (FFI PDFium vs JNI PdfRenderer)
   D1 bsqlite schema/FTS5/WAL/ACID/perf              N1 pkg/http + native KDF/TLS slice behind Caddy
   A1 IRC/DCC/OpenSSL-FFI mock (optional in M1)
 │
 ▼
M2 Blood server foundation ─► M3 Core client + sync + Blood Web admin + reader ─► M4 Catalog, metadata & capture ─► M5 IRC helper ─► M6 Polish & v1
```

- **M1 was spike-heavy on purpose.** Blood v0.0.19 (the initial pin; now v0.0.28) had the pieces, but Android/web UI hosts, the reader, bsqlite fit and native security boundaries were unproven for Redspine; the feasibility spikes have since completed and the stack is built/verified.
- **M2** can start on the pure core/store while M1 UI/reader spikes finish; **M3** starts only after S4/S5/S1/S3 have go/no-go decisions.
- **M4/M5/M6** follow the same order as before, implemented in Blood.
- Rust/Rune appear only in donor/adapter roles or as an explicit owner-approved fallback UI after a failed spike (ADR-016).

| Milestone | Effort | Primary area | Exit evidence |
|---|---|---|---|
| M0 Design + pin + gap register | S | owner + agents | decisions recorded, pinned Blood version, gap register v0 |
| M1 Platform & feasibility spikes | L | Blood/UI/reader/data/security | S1–S5 + D1/N1 results with go/no-go; A1 optional |
| M2 Blood server foundation | L | server/store | contract tests, D1 benchmark, backup/restore |
| M3 Core client + sync + web admin + reader | L | Android + web + server | acceptance 4, 5, 6, 8; convergence fuzz |
| M4 Catalog, metadata & capture | L | server + Android + web | acceptance 1, 2, 7, 9, 10; provider/ingest/scan tests |
| M5 IRC acquisition | M | Blood helper + UI | mock-server suite; live smoke if upstream accepts |
| M6 Polish & v1 | M | all | all v1 acceptance scenarios + measurements/known gaps |

*(S/M/L are relative: S = small, L = largest.)*

---

## 2. M0 — Design review, Blood pin and gap register

**Goal:** lock the Blood-first plan and the few product/security choices that shape implementation.

**Already settled by owner direction (2026-12-22):** Blood is the first choice for server, web admin and Android app; missing pieces are built in Blood or ported from Rust/other languages; Rust/Rune are donor/fallback only.

**Decisions to record**
- Pin Blood in `.blood-version`/`workspace.blood` (M0 pinned **v0.0.19**; current pin is **v0.0.30** after M69, upgraded 2027-01-01; v0.0.29 was M63, v0.0.28 M60 on 2026-12-30); installation via checksum-verified archive or self-build; no auto-update.
- Product scope (original 2026-12-22 snapshot; later superseded by designs 14–15): Q1 name/IDs (`Redspine`, `dev.luis.redspine` placeholder); reader v1 = reflowable EPUB 2/3 (documented style subset) + rasterized PDF; fixed-layout EPUB, CBZ/CBR, PDF text annotations/search/TTS and TTS/dictionaries post-v1 — later updates implemented PDF outline/search/zoom, CBZ ingest + manga/LN chapter readers, and Google Books/Hardcover keys, while fixed-layout EPUB/CBR/PDF annotations/rotation/pinch zoom remain open in design 15; manual staged import from IRC default; Calibre importer in v1; provider keys (Google Books key, optional Hardcover token).
- Security boundary: reverse-proxy TLS (Caddy/nginx); inbound/outbound TLS and KDF via audited native libraries through FFI (`std.crypto.Argon2` layer for tests); no Blood TLS in production paths; per-FFI ADR.
- UI fallback policy (ADR-016): Blood `pkg/ui` web/Android first; Rune fallback only after a failed spike and explicit owner approval, and only for the UI shell while server/core/reader stay Blood.
- Create [`docs/gap-register.md`](../gap-register.md) v0 with the initial gaps: XHTML/CSS parser, FTS5 BM25 ranking, native TLS egress, audited KDF FFI, PDFium rasterizer, Blood Web host, Blood Android platform services (camera/SAF/share/Keystore/background), Android a11y, HTTP edge features (range/compression/multipart/CSRF), IPv6 dialer if needed.
- Repository scaffolding: Blood workspace layout (doc 03 §2), branch/CI conventions, contracts directory, licence/visibility decision.

**Exit:** decisions recorded in ADRs; gap register v0 reviewed; no production code required.

---

## 3. M1 — Platform and feasibility spikes (timeboxed, parallel)

**Goal:** prove or disprove the Blood-first path on the riskiest pieces before committing to full feature work. Each spike writes `docs/measurements/M1-<id>.md` with numbers and a go/no-go; each gap discovered gets a register entry and owner.

### S4 — Blood Android host + platform bridges (run first)
Build the stock `pkg/ui/android` C23/Vulkan/JNI NDK host with a minimal Blood `ui.android` cdylib, package/sign/install an APK, and exercise lifecycle/rotation/insets/Back, IME + text field, touch scroll, text rendering, clipboard, performance and accessibility inspection. Prototype minimal platform bridges (Keystore, SAF/open file, share-in intent, camera/barcode hook) to size the native shell.

**Pass:** APK installs and runs on a reference device/emulator; text input/IME/lifecycle work; basic scroll 60 fps [target]; host + bridge gaps have concrete build/port plans and no app screens in Java/Kotlin.
**If it fails:** fix/extend Blood host in `android/` + Blood packages (preferred; report upstream). If irrecoverable within the timebox, present measured options; Rune fallback only by explicit owner decision (ADR-016).

### S5 — Blood Web admin host
Build a minimal `pkg/ui` web app (wasm + `pkg/ui/web` JS host), serve it same-origin at `/admin` via `pkg/http`, load in the target browser matrix, call login/catalog endpoints, measure startup/size, verify CSP (`wasm-unsafe-eval` or host requirement), keyboard focus/ARIA and text input.

**Pass:** loads/logs in on supported desktop browsers; first interactive ≤2.5 s LAN warm [target]; bundle sizes recorded; input/a11y usable.
**If it fails:** fall back to Blood `pkg/http` server-rendered HTML + small progressive JS, still Blood-first; keep Blood Web as an experimental path.

### S1 — Blood-native EPUB flow renderer + tracking
(Historical spike names; as built the parser/layout live in `packages/android/core`/vendored `blood_html` and server ingest uses `spike_reader`.) Build `redspine-xhtml` (XHTML + CSS subset → flow tree with canonical ranges), `redspine-reader` layout/pagination using `pkg/ui` text primitives (port Rune-text/Parley-style layout ideas into Blood if the public UI API is insufficient), headless `pkg/ui` tests, and the tracking controller. Run a 10-book reflowable EPUB corpus with jumps/TOC/search/links/backward, font/rotation/scroll changes, process kill, large chapter, images/table.

**Pass:** golden invariants (jump to 90% adds zero evidence until dwell; reflow adds none; same passage under ≥6 layouts gives identical covered code points; no sequential holes), corpus pages render correctly within supported styles, first page ≤300 ms [target], page turn ≤16 ms [target], bounded memory.
**If it fails:** narrow the supported-style contract, optimize/port text layout, or revisit format scope with the owner; no Kotlin/Rust WebView reader.

### S2 — Selection, highlights and notes
Exact canonical selection/highlight mapping over Blood-laid-out text for word/line/cross-page/cross-paragraph/CJK/emoji, drag handles, cross-layout stability, conflict copies, 60 fps drag [target].
**If it fails:** simplify v1 selection (word/sentence/paragraph-level) or improve hit-testing; highlights don't ship until exact mapping passes.

### S3 — PDF rasterization
Bake off PDFium via Blood FFI vs platform `PdfRenderer` via JNI on 20+ real PDFs (textbook, scanned, two-column, CJK/RTL, 100 MB+, 500+ pages). Choose one backend; validate page count vs server `coord_total`, zoom/pan/rotation/scroll/cutouts, encrypted PDF rejection, memory/latency, APK size.
**If it fails:** lower documented limits, use the other backend, or defer PDF to v1.1.

### D1 — Data layer on bsqlite
Prototype Redspine's schema subset (works/editions/copies, identifiers, FTS5 external-content + triggers, sync ops/read sets, jobs) on bsqlite/sql.sqlite; run file-backed WAL writer + reader pool, `synchronous=FULL`, FK ON, migrations, backup/checkpoint/restore, crash/kill loops and the `pkg/bsqlite/oracle` ACID harness; confirm needed queries fit the supported SQL subset; build/port BM25 ranking in Blood; benchmark D1 targets (5k works/10k assets; search/list; op apply).

**Pass:** schema/query/migration/ACID/backup tests green; D1-relevant operations meet doc 01 §6.2 budgets or have written cause/plan; no unsupported SQL needed.
**If it fails:** adjust schema/queries within the supported subset, contribute fixes upstream, or (explicit ADR) wrap native SQLite for the missing piece; bsqlite stays first choice.

### N1 — HTTP/auth slice behind a reverse proxy
Minimal Blood `pkg/http` server behind Caddy/nginx: setup/login (Argon2id via native FFI; test Blood Argon2 layer too), session cookie + CSRF, device token, a JSON catalog route reading bsqlite, catalog change log; native TLS egress layer for provider HTTPS; rate limits; malformed-request/load tests.

**Pass:** auth/cookie/CSRF/session/route contract tests pass; load and malformed-request tests acceptable; outbound native TLS works; reverse-proxy TLS setup documented; Blood TLS unused in production.
**If it fails:** fix/extend Blood `pkg/http`/middleware (or port missing pieces), keep the slice behind the proxy; no fallback to a Rust server.

### A1 — Acquisition helper skeleton (optional in M1)
Mock IRC + DCC servers; Blood IRC parser/search/results/DCC logic; OpenSSL FFI for IRC TLS; `pkg/zip` + `std.compress` extraction in quarantine. Validate DCC IP/port/nick/size/deadline policy and mock end-to-end flow.
**Pass:** mock suite passes; no live-network dependency in CI.

**M1 exit:** S4, S5, S1, S2, S3, D1, N1 each have a written go/no-go and measurements; UI fallback decision (if any) recorded; gap register updated; initial contracts/fixtures committed; Blood version pin and build commands documented.

---

## 4. M2 — Blood server foundation

**Goal:** a real Blood server with durable storage, auth, catalog and benchmarks — usable core behind the proxy.

**Scope**
- Blood workspace/packages (`core`, `api`, `store`, `text`, `xhtml`, `metadata` skeleton, `server`, `cli`, `ffi`), pinned Blood + `package.lock`; build scripts for server/web/Android.
- `store`: bsqlite/sql.sqlite schema + migrations (user, device, pairing, web_session, catalog, identifiers, claims/locks, images, jobs, idempotency, server_meta), `synchronous=FULL`, FK ON, clock set, reader pool, FTS5 + triggers; backup/restore/check commands; ACID/WAL tests.
- `pkg/http` API: setup/login/pairing/web-login/logout, auth middleware (Bearer + cookie/CSRF), catalog CRUD (works/editions/copies/contributors/series/identifiers/genres/tags), images/blob endpoints with Range/ETag, cursor pagination, idempotency keys, problem+json errors; `/admin` static hosting; `/healthz` + admin status.
- Durable jobs queue (dispatcher, workers, leases, retries, dedupe, cancel) built on Blood tasks/channels/schedule; original CLI sketch `redspine serve|acquire-worker|backup|restore|check|admin` (as built: single `redspine_server` binary + `scripts/backup.py`, `scripts/calibre_import.py`; no separate acquire-worker/check CLI).
- Search: FTS5 query builder + Blood BM25/weighted ranking + filters (genre/tag/collection/status/format/ownership) within bsqlite SQL subset.
- Minimal Blood Web admin shell (login + catalog list/edit) if S5 passed; otherwise Blood server-rendered admin fallback.
- Contract fixture harness + generated OpenAPI; D1 dataset + benchmarks; first `docs/measurements/M2-foundation.md`; Blood-native tests (`blood test`, property tests, deterministic layers); CI (`blood check/lint/test`, builds, benchmark).
- Security: native KDF + TLS egress layers wired via `ffi`; secrets file; rate limits; audit of FFI wrappers.

**Out of M2 (original plan):** reading/sync ops, uploads/ingest, metadata providers, acquisition, Android app UI.

**Historical status snapshot 2026-12-23 (superseded by §Current status above):** M2 foundation and durable personal sync routes are implemented and verified early in `packages/server` + `packages/sync-store` + `packages/web` + `packages/egress` (`bash scripts/verify-m2.sh` → PASS=20 FAIL=0; see `docs/measurements/M2-product.md`). Also wired early: `packages/metadata` OpenLibrary lookup over TLS egress and `packages/android` pairing/auth/catalog/sync-status against the real server (56/56 emulator runtime checks; plain HTTP dev only, no TLS/Keystore/IME yet). Basic upload/ingest-to-asset is now wired and verified early (`docs/measurements/M3-ingest.md`; 47/47 ingest checks, sync suite 59/59 on a real uploaded EPUB). Now also wired: derived reading/annotations/overview APIs, work detail/delete, asset Range/HEAD/304, Android EPUB reader with dwell-gated evidence/position sync/resume/outbox (`47/47` reader runtime), and Web admin upload/import review/approve/reject/work detail/metadata lookup. Android PDF fixed-pages reading is now also wired (PDFium raster + Vulkan image pass, fixed-pages evidence/position sync/resume; 37/37 emulator checks, 2026-12-23). Android HTTPS/TLS egress and Keystore-encrypted token storage are wired and verified (41/41 TLS runtime, 2026-12-23); EPUB contents/search (72/72 runtime) and the Web admin Devices & pairing screen (real browser smoke OK) are now also done. PDF remains MVP. Remaining: ingest job queue/cover extraction/auto-approve/broader metadata, metadata claims/cache/jobs, acquisition worker, Android PDF zoom/pan/TOC/search + soft-IME polish, and the original M2 search-filter breadth and backup/restore jobs.

**Exit criteria**
- Auth (device + web cookie/CSRF), catalog, images, search, merge contract tests pass on Blood.
- Work + edition + copies + genres/tags/collections round-trip with FTS filters and cursor pagination correct.
- D1 budgets that apply (cold start, search/list p50/p95, idle RSS, op apply, backup/restore) measured on Blood and recorded; misses have cause/plan.
- Backup → wipe → restore reproduces DB + blobs; `scripts/backup.py` verification catches missing/corrupt blob and checksum faults in fault tests (no `redspine check` CLI).
- Release binary builds from pinned Blood toolchain and `package.lock`; no Rust/Rune runtime dependency.

**Stop/go:** if bsqlite or pkg/http shows a blocking defect for core flows, fix/patch upstream or implement the missing piece in Blood; only an explicit ADR may wrap native SQLite/HTTP for that gap.

---

## 5. M3 — Core client, sync, web admin and reader

**Goal:** the first genuinely useful product: Blood Android app with library, Blood-native EPUB/PDF reader, annotations and truthful multi-device sync; working Blood Web admin for catalog chores.

**Status 2026-12-27: delivered (with documented deviations).** Server `/api/v1/sync/*` (ops/snapshot/catalog/compact/archive) + `packages/sync-store` verified; native Android EPUB/PDF reader, outbox/sync, Keystore/TLS verified; shared `redspine_client` shell is both Web and Android main UI (design 09 Phases 1–5, design 10–13). Remaining (tracked in design 15): PDF rotation/pinch zoom and PDF text annotations/highlights, cross-page selection/note edit, physical-device testing/TalkBack, older emulator scripts still targeting retired UI.

**Scope**
- **Server reading + sync:** per-user ops log, `sync_op`/`processed_op`/`sync_snapshot`, all doc 04 §6.2 op types, HLC/clock checks, per-device positions, evidence/mask range algebra + materialized read state, annotations with per-field merge/tombstones/conflict copies, collections, sessions, log epoch; snapshots, ops pull, compaction, catalog log + `/sync/catalog`; derived views.
- **Android (Blood + pkg/ui android):** local bsqlite mirror + migrations, app entry/state/navigation, pairing/login with Keystore bridge, snapshot/outbox/sync, Library/search/filter/book detail, reader using S1–S3 path (pagination/scroll, themes/typography, TOC, search, bookmarks, highlights/notes, read map), downloads (resumable, hash-verified via native TLS egress), stats, offline flows, sync diagnostics. PDF per S3; FXL/CBZ/PDF annotations/search/TTS not in M3.
- **Web admin (Blood pkg/ui web or fallback):** login/CSRF, library browse, metadata edit/lock, genre/tag management, device/session list, basic system health; import review/duplicate center/jobs/acquisition config land in M4/M5 as APIs become ready.
- **Tests/measurements:** golden vectors in Blood; convergence fuzz (5 simulated devices, duplicate/reorder/partial failure) against the real service; cursor/compaction/epoch; outbox crash matrix; reflow equivalence; annotation concurrency; headless Blood UI tests; Android device/emulator tests; browser smoke for web admin; `docs/measurements/M3-sync.md`, `M3-android-perf.md`, `M3-web-admin.md`.

**Exit criteria**
- Product acceptance scenarios 4, 5, 6, 8 pass on real Android device(s) + real server; Blood Web admin login/catalog/metadata-edit portion works in a supported desktop browser.
- Server and app derive identical read sets, coverage, frontier, latest-per-device positions, annotation state and collections from the same schedules.
- 410/epoch recovery passes; a device offline past compaction converges with outbox intact.
- Budgets for server sync, Android start/reader open and web admin measured; misses recorded.
- Backup/restore with reading/sync state passes.

**Stop/go:** no user-facing sync release until convergence fuzz and crash matrix are green. Reading UI may be used locally earlier.

---

## 6. M4 — Cataloging, metadata and capture

**Goal:** deliver fast add and enrichment: scan a stack of books, share ebooks, get good metadata, import Calibre — all in Blood.

**Status 2026-12-27: delivered / partial.** Delivered: chunked uploads/EPUB-PDF analysis, staged imports/approve/reject/edit/auto-approve toggle, embedded covers + cover fetch/upload/variants, metadata lookup/re-enrich/claims/locks (Open Library, Google Books, Hardcover, optional Amazon/Goodreads scrapers), libraries/shelves/facets/ratings, physical copies/lending, backup script, Calibre script, sync compaction. Not delivered yet: camera ISBN scanner/scan queue/Review scans, watched inbox, Duplicate Center/merge, provider token-bucket persistence, CSV/JSON export, normalized genre-tree/tag admin; the scanner/offline mirror items in the scope below remain future work. **Later update:** CBZ ingest, manga/LN chapter readers, watched inbox staging, CSV/JSON catalog export, genre/tag admin, Duplicate Center, Reading stats, and acquisition worker isolation/retention shipped separately (designs 14–16); the "CBZ rejection" wording in the original scope below is historical.

**Scope**
- **Ingest:** upload sessions (Blood HTTP handlers streaming to temp/blob), inbox watcher (`pkg/watch`/polling), staged imports, sniffing/hardening, analysis job (EPUB `redspine-text` model via `pkg/zip` + `redspine-xhtml`; PDF via `pkg/pdf`; DRM/fixed-layout/CBZ rejection), approval/rejection, blob GC; auto-approve eligibility/states.
- **Metadata:** Blood provider adapters over `pkg/http` + native TLS egress (Open Library, Google Books with key, Hardcover optional, Internet Archive public-domain metadata later/optional); embedded extractors; normalization, candidates, ranking/merge, claims/locks, needs_review; cover pipeline via `pkg/image` + native TLS fetch; token buckets/cache/backoff using `pkg/ratelimit`/`pkg/schedule`; batch enrichment.
- **Android capture:** native scanner bridge + Blood scan queue/Review scans/manual entry/details; share/open-with + SAF bridges, resumable upload, Imports list/review; book detail metadata edit/conflicts, genre/tag/collection actions (ops), local bsqlite ISBN index and pending scans.
- **Web admin:** bulk ISBN paste/resolve, import review, duplicate center, metadata sources/conflicts, genre tree/tag management, Calibre import dry-run/report/run, jobs page, backup status.
- **Calibre import + export:** read-only importer in Blood (copy DB to temp with `std.sys.Fs`, read via bsqlite or typed SQL reader; copy library files), dry-run, idempotent re-run, provenance; CSV/JSON export.
- **Tests/measurements:** scan state machine, provider fixtures, rate-limit fake clock, malicious EPUB/PDF/XHTML corpus, Calibre fixture, ingest/scan benchmarks and ≥30-book real-shelf trial; `M4-catalog.md`, `M4-ingest.md`, `M4-android-capture.md`.

**Exit criteria**
- Product acceptance scenarios 1, 2, 7, 9, 10 pass on real device(s) + server + web admin. (Scenario 3 waits for M5.)
- 30-book real shelf sample gives usable matches; conflicts visible, never silently replacing non-empty unlocked values; locked fields survive forced re-enrichment.
- Malicious files cannot escape quarantine/write outside temp or crash the server; DRM/unsupported/fixed-layout files fail with clear stable codes.
- Calibre dry-run on a real library reports unmapped/unsupported items; re-run idempotent; source byte-identical.
- Scanner pass criteria met; lookup/ingest budgets measured; provider rate limits honored in tests.

---

## 7. M5 — IRC acquisition (optional Blood helper)

**Goal:** add OpenBooks-style search/download safely as an optional Blood helper, without risking the core.

**Status 2026-12-29: delivered as an in-process job deviation.** Implemented `acquire.irc` durable job inside `packages/server` (not the separate `redspine acquire-worker` RPC process), config via Options/DB/env with editable prefilled defaults, two-step search → result selection (`awaiting_selection`) → DCC download → safe extraction → `ingest.analyze` staged import for review, DCC policy, mock TLS IRC/DCC suite + live smoke coverage. JOIN settle delay default 8000 ms (`REDSPINE_IRC_JOIN_DELAY_MS`) and CP1252/BOM result decoding are implemented; IRC TLS certificate/hostname verification is strict by default (`REDSPINE_IRC_VERIFY_TLS`). Remaining: separate-worker isolation/least-privilege security, cleanup/retention TTL, IRC SASL/auth, public-network verification and richer queue limits/config UI. The scope below is the original plan.

**Precondition:** establish upstream acceptance/format with the target IRC network using a non-OpenBooks client identity. If not accepted, M5 doesn't ship as working; output is the finding plus the module disabled.

**Scope**
- Original plan: `redspine acquire-worker` (separate process, JSON-line/local RPC, per-spawn token, no DB access, quarantine-only workspace). **As built:** `acquire.irc` durable job inside `redspine_server` (`packages/server/src/acquire.blood` + protocol/extract modules), IRC TLS via `packages/egress`, honest CTCP VERSION, NAMES tracking, PING/PONG, search send/receive, DCC result receive/parse, two-step result selection, download request, DCC policy (nick/IP/port/size/deadline), safe single-file extraction, hashing, cleanup on cancel; separate process isolation remains future hardening.
- Server orchestration: config (write-only secrets), enable/disable, search/request tables + TTL, jobs with waiting-remote sub-state, queue/spacing limits, helper supervision/restart, quarantine hand-off to staged import (unverified-external marker, manual review default).
- Web admin: acquisition config/status/queue + legal/etiquette notice. Android Acquire screen: search, results, request, queue/status, staged import link, disabled/error states.
- Tests: mock IRC + mock DCC servers covering happy path, malformed results, timeouts, private/wrong IP, disallowed port/nick, oversized files, archive traversal/bomb, multi-file archive kept, cancel, helper crash/restart, upstream refusal; no live-channel test in CI; optional manual live smoke behind a flag.
- Measurements/notes: `docs/measurements/M5-acquisition.md`.

**Exit criteria**
- Product acceptance scenario 3 passes against mock IRC/DCC; if upstream accepted, one live smoke search+download+review does too (otherwise recorded blocked by upstream).
- Module off by default; no config → no network calls; adversarial peer tests cannot connect helper to private/loopback addresses or write outside quarantine.
- Core server tests stay green with helper absent/killed.

---

## 8. M6 — Polish and v1 release

**Goal:** everything v1 needs to be trustworthy, comfortable and supportable.

**Status 2026-12-29: partial / ongoing.** Delivered: shared-client parity and polish (designs 09–13), dark phone UI phases A–D, Obsidian & Crimson phases 1–4, CBZ ingest + chapter model + declarative source plugins + online manga/webtoon/light-novel chapter readers (designs 14–15), in-app APK update download/install, CI/preview/release workflows (`update.json` on edge/tags), Docker/release bundles/preview smoke, and the current verification gate in [DEVELOPMENT](../DEVELOPMENT.md#status-and-verification). Still open (see design 15): full v1 acceptance matrix on hardware devices, written TalkBack sign-off, final security review incl. acquisition worker isolation/retention, CBR/fixed-layout EPUB, remaining PDF polish, offline chapter downloads/paged manga, scanner, older emulator UX script refresh, and the budgets/acceptance items below.

**Scope**
- **Android polish:** Blood UI design pass (themes/empty/error/loading, tablet, onboarding), accessibility fixes + written TalkBack script, 30-minute reading soak, storage management, release signing instructions, APK size/perf report; native bridge hardenings.
- **Web admin polish:** remaining screens, keyboard/a11y pass, wasm size optimisation, unsupported-browser fallback, CSP/security headers behind documented proxy.
- **Security review:** auth/pairing/tokens, web cookie+CSRF/CSP, native KDF/TLS/FFI boundaries, upload/archive/XHTML/PDF/DCC boundaries, secret handling, rate limits, dependency/gap-register audit, HTTPS/self-signed setup docs, no secrets in logs/backups.
- **Ops docs:** README quick start (Blood toolchain install), systemd/Docker deployment, reverse-proxy TLS example, backup/restore runbook, upgrade notes (Blood version bumps, schema migrations), privacy/no-telemetry statement, provider setup, IRC legal/etiquette notice, troubleshooting/health checks, gap register status.
- **Verification:** every acceptance scenario on real device(s) + clean server + supported browser; all doc 01 §6.2 budgets on D1 (spot-check D2); `docs/measurements/M6-v1.md`; migration tests from M2/M3 schema and Android DB upgrade; Blood version upgrade dry-run.
- **Release artifacts:** tagged Blood source workspace + `package.lock` + pinned compiler version (`.blood-version`/`workspace.blood`), Linux server binary, Android APK, Web wasm bundle, `update.json`/checksums, `docs/gap-register.md` final for v1 (no `docs/versions.md`; toolchain version lives in the pin files).

**Exit criteria**
- All eleven v1 acceptance scenarios in doc 01 §7 pass, or any unavoidable external blocker (e.g. IRC upstream refusal) is recorded with the affected scenario marked blocked, not passed.
- Every non-functional budget has a measured value or explicit "not met + plan/decision" note.
- No open P0/P1 bugs; high/medium security findings fixed or explicitly accepted with rationale.
- Docs and decisions match shipped behaviour; local link/anchor checks pass.

---

## 9. Cross-cutting tracks

### 9.1 Blood toolchain tracking
- Pin the compiler version (currently **v0.0.28** in `.blood-version`/`workspace.blood`, upgraded 2026-12-30/M60; earlier upgrades M25/M35/M41/M42 recorded in measurements/research); upgrade only in dedicated commits with `blood check`/tests, server/web/Android builds, fixtures and measurements review. Since 0.x has no backward compatibility, budget upgrade work each release.
- Report compiler/stdlib/UI bugs upstream through GitHub issues; keep Redspine workarounds in `gap-register` with removal triggers rather than forking Blood. Keep an eye on `std.crypto`/TLS audits, ownership-checker soundness, bsqlite FTS5/SQL coverage, `pkg/ui` Android/web maturity.
- Releases are checksum-verified archives; for reproducible release builds, self-build the pinned compiler from tagged source if needed.

### 9.2 Gap and FFI register
- `docs/gap-register.md` is a living table: capability, status (built/ported/wrapped/pending), package, source/licence, tests, removal trigger. Every FFI use (libsodium/argon2, native TLS egress, PDFium, Android platform bridges) has an ADR line and minimal ABI wrapper.
- Donor code from Rust (html5ever-style parsing, Rune/Parley text layout ideas, npm-free utilities) is ported with attribution and differential fixtures; donor code never ships as a runtime dependency in the Blood baseline.

### 9.3 Verification assets from day one
- Fixtures/golden vectors live in package fixtures (`packages/*/fixtures`, `spikes/*`, `packages/server/mock_irc_tls.py`, server/client test suites and live-test scripts); there is no root `contracts/` directory. Coverage includes API request/response, reading/sync schedules, metadata provider fixtures, ingest corpus, Calibre fixture and mock IRC/DCC.
- `docs/measurements/`: one file per milestone/spike with dataset, tool, date, numbers and pass/fail; docs cite measured values.
- Fault-injection harness: deterministic clock/tasks layers, worker/helper kill, crash between commit and flush, missing/corrupt blobs, provider 429/500/timeouts, upload interruption, outbox crash matrix, bsqlite crash/ACID harness.

### 9.4 Security and privacy as release criteria
- No analytics/telemetry; network calls only to configured server/providers. Personal reading data private per user; snapshots/pull authorize every section; web admin cookie+CSRF, never device tokens.
- Untrusted boundaries: uploads, archives, EPUB/PDF/XHTML/CSS, metadata HTML, provider payloads, IRC/DCC (optional), HTTP input. Each has a test corpus and size/time limits before M6. Blood's pre-alpha ownership checker is an accepted test risk; native security-critical pieces use FFI audited libraries; reverse proxy mandatory for TLS.

### 9.5 Documentation discipline
- Any change to a contract, range rule, merge rule, threshold or FFI boundary updates the affected design doc, gap register and golden vectors in the same change.
- ADR log records supersessions (Go → Rust/Rune → Blood-first is already recorded); feature flags/defaults are stated in docs and admin UI.

---

## 10. Post-v1 candidates (not scheduled)

In rough order of expected value, to be re-ranked after real use:

1. **More reading formats:** fixed-layout EPUB and CBR archives remain post-v1; CBZ ingest and online manga/webtoon/LN chapter readers have shipped (see designs 14–15).
2. **PDF richness:** remaining rotation/pinch zoom, highlights/notes, TTS and larger-document tuning; outline/TOC, text search, fit/zoom/pan controls are already implemented (see README Current limits and design 15).
3. **EPUB reader depth:** advanced CSS subset, TTS, dictionaries/translation, read-along (evidence only for visible pages).
4. **Public-domain / OPDS browsing:** built-in Project Gutenberg (Gutendex) source shipped (design 15 item 4.3); OPDS catalogs, Standard Ebooks feeds and user-added OPDS → staged imports remain.
5. **Interop gateways (position-only):** KOSync, Kobo sync state, OPDS Progression; never inferred evidence.
6. **Reading stats enrichment:** calendar/year reviews, streaks, goals; optional per-reread coverage.
7. **Smart collections/saved filters, lending history/reminders, household UI, iOS/desktop clients** (Blood `pkg/ui` already targets iOS/desktop, so these are natural Blood extensions).
8. **Background sync/upload scheduler** via a minimal Android platform service.
9. **Contribute Blood fixes back upstream:** Android host packaging, a11y, text layout/selection APIs, FTS ranking, native TLS/KDF audit status, XHTML parser if generalized.
10. **Manga, webtoons & light novels:** largely implemented 2026-12-28 (designs 14–15): `media_kind` + ordered `work_chapter`, CBZ ingest, infinite-scrolling manga/webtoon and light-novel text chapter readers, declarative JSON/HTML source plugins. Remaining items (offline chapters, paged RTL/LTR mode, optional PsychoScript escape hatch, and the other Tier 1–4 gaps) are tracked in [design 15](15-unified-roadmap.md), not here; architecture reference is [design 14](14-manga-and-light-novels.md).