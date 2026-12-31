# 23 — Architecture comparison with anomalyco Blood apps (2026-12-31)

**Date:** 2026-12-31  
**Scope:** architecture comparison pass against anomalyco's Blood apps and a focused set of other large Blood codebases, to find structural improvements for Redspine rather than additional product features. No production code was changed in this pass.  
**Baseline:** Redspine working tree at commit `4f42698` (Blood **v0.0.28**, migration 24). Survey clones live under `/tmp/opencode/arch-survey/` (shallow, blob-filtered).  
**Tags:** `[V]` locally verified in the Redspine tree or survey clone, `[C]` upstream/docs claim or code read without execution, `[I]` recommendation.

## 1. Bottom line

- The anomalyco apps share a recognizable operating system for Blood projects: pure `caps: []` cores, explicit package boundaries and compilation batches, host seams or service layers, typed contracts, deterministic test tiers, and CI architecture gates.
- Redspine is already strong on several of these axes: a platform-free shared client package (no runtime host imports), pure `redspine_sync_engine` and `redspine_epub` packages, thin Web WASM and Android ABI hosts, Landlock-confined worker subprocesses, capability and FFI declarations in `package.blood`, CI-enforced documentation/artifact freshness, and deep live/emulator verification.
- The largest gaps are structural, not functional:
  1. **The EPUB parser/flow/layout engine exists twice** — `packages/epub` and `packages/android/core` carry six near-copied production files (~1.6k lines), and they have already diverged (`xml` vs `blood_html` DOM parsing, Android-only layout decorations, EPUB-only TOC/resources).
  2. **The HTTP wire contract is hand-maintained on both ends.** The server registers 133 routes in `packages/server/src/api.blood` and handlers in 23 files repeat auth calls; the client hand-writes URL builders, JSON parsers and response dispatch across `model_parsers.blood` (3,719 lines), `model_responses.blood` (1,855 lines) and 97 `Await` states.
  3. **The shared client state/UI surface is monolithic.** `Model` has 650 fields, `Msg` has 436 variants, and `ui.blood` spans 3,709 lines with `draw` (~1,980 lines) and `on` (~980 lines). No use of `View.memo`, `ui.Rev` or `VList` was found in client or Android core sources.
  4. **Sync load still replays the full op history** in `redspine_sync_store.persist.load_server_catalog`: it reads `sync_snapshot` metadata but still queries and applies all `sync_archive` + `sync_op` rows; `state_json` is written on compaction but not hydrated on load. This is the same open backlog item recorded in [note 21](21-blood-ecosystem-improvements-2026-12-30.md).
  5. **Build/CI fitness hygiene lags anomalyco.** No Redspine package declares Blood `batches`; CI runs no `blood lint`, file-size budget, or dependency-boundary/DAG check; `redspine_egress`/`redspine_metadata` request full capability sets and mix pure policy with FFI.
- **Recommended order:** unify the reader core and introduce a shared typed protocol/route contract first; then split the client state surface and adopt memo/virtualization; then add snapshot hydration, pure egress policy + narrow capabilities, and CI/batch gates. Defer adopting `anomalyco/blood-web` itself, desktop hosts, or extra process-model changes until those foundations settle.

## 2. Survey scope and Redspine baseline

### 2.1 Anomalyco projects inspected `[V]`

- **Deep read:** `blood-web`, `blood-p2p`, `switchblade`, `bloodshot`, `crypt`, `isocast` (`blood/` companion docs), `nightmail` (Blood dashboard/site packages).
- **Repository/layout survey:** `baku`, `bleed`, `blood-discord-bot`, `blood-watch`, `bpack`, `casket`, `hex`, `thorn`.
- **Existing local surveys reused as context:** cached community clones under `/home/luis/.cache/opencode/blood-ui-survey/repos/` and ecosystem notes 21–22.

### 2.2 Redspine metrics measured for this pass `[V]`

| Area | Current shape |
|---|---|
| Workspace | 24 members in `workspace.blood` (including historical `spikes/*` and vendored `regex`/`psychoscript`); no `batches` blocks in any `package.blood` |
| Shared client | 38,158 lines under `packages/client/src`; 650 `Model` fields; 436 `Msg` variants; 97 `Await` variants; `ui.blood` 3,709 lines; `model_parsers.blood` 3,719 lines; `model_responses.blood` 1,855 lines |
| UI runtime use | `View.memo`, `ui.Rev`, `VList`: **0 matches** in `packages/client/src` and `packages/android/core` `.blood` sources |
| Server | 31,289 lines under `packages/server/src`; 133 `b.add` route registrations; auth helpers referenced in 23 server files; 24 migrations split 1–6 (`packages/store/src/schema.blood`) and 7–24 (`packages/server/src/db.blood`) |
| Reader engine | `packages/epub/src/{dom,text,flow,ranges,layout,epub}.blood` = 2,413 lines incl. selection/tracking; Android core carries near-copies of those six files (1,945 lines) with `redspine_android_core.*` namespaces and no dependency on `redspine_epub` |
| Sync/store | `packages/sync-engine` pure (no caps/deps); `packages/sync-store` 3,456 lines incl. 1,457 lines of tests; `load_server_catalog` reads snapshot metadata but replays `sync_archive` + `sync_op` rows |
| Verification | 157 client VM tests, 92 server tests, 86 live sync assertions, 120 ingest assertions, 23-step full gate, 137-check emulator QA; CI jobs = core verification, Android tests/APK, Docker smoke, non-blocking public smoke |

---

## 3. Architectural patterns in the anomalyco apps

### 3.1 Pure cores, thin hosts, explicit service seams

- **blood-p2p** splits networking into sans-I/O packages (`p2p_core`, `p2p_stun`, `p2p_dtls`, `p2p_sctp`, `p2p_ice`, `p2p_relay`, `p2p_conn`, `p2p_pair`) consumed by small host adapters (`p2p_io`, `p2p_relay_srv`, `p2p_ffi`, `p2p_verify`). `p2p_pair` declares `caps: []`; core packages declare only the minimal `.Fs` that upstream `pkg/tls` requires for trust roots; only native adapter packages depend on `crypto.awslc` with `allow_ffi: true`. Docs state zero unsafe/FFI in the pure core, generation-stamped IDs, saturating deadlines, and no external clock/network in core tests (`TestTier.Pure`, `test_caps: []`) `[C]`.
- **blood-web** keeps `pkg/web` capability-free (`caps: []`, `test_caps: []`), separates pure `web.auth` primitives (`caps: []`, Argon2id/OAuth PKCE/principals/sessions) from persistence `web.auth.sql` (`caps: [.Clock]`), and separates sync core/server from SQL store `[V]`.
- **switchblade** registers a root composition layer `AppServices` and swaps `AppLive` vs `AppDemo` at process entry; leaf modules declare only the single service they need (`needs { Http }`), and demo/headless wiring replaces network, windows, disk writes and OS services while keeping text measurement and a control socket `[V]`. It also has a WASM plugin host with deterministic entropy in demo mode `[C]`.
- **crypt** is a multi-library desktop app rather than a monolith: pure UI/editor libraries (`letter`, `paper`, `page`, `scribe` with `caps: []`), persistence `post`/`sqlite`, network `provider`/`relay`/`depot` with per-platform C/ObjC link tables, and one thin `client` entrypoint `[V]`.
- **Redspine status:** the shared client, sync engine and EPUB package already follow the pure-core rule (`redspine_client` has no caps/FFI; `redspine_epub` has no caps; `redspine_sync_engine` has no caps/deps). Weaker points: the Android reader re-implements rather than consumes the pure EPUB core; `redspine_egress` mixes URL/SSRF policy and codec with OpenSSL FFI; `redspine_egress`, `redspine_metadata`, `redspine_store` and `redspine_server` request broad capability lists (e.g. `.Process`, `.Stdio`, `.Scheduler` where some are only transitive/build needs), so the capability boundary says less than it could.

### 3.2 Declared compilation DAGs, batches and size discipline

- **bloodshot** organizes `src/` into five batches `core < scene < verify < host < leaf`; each batch may only name itself or earlier batches, and `scripts/bloodshot dag` checks every cross-folder edge against `blood map src --deps` plus prefix-only type-checks `[V]`. Tests live in `.Leaf` marks/folders so they do not invalidate production batches.
- **blood-p2p** gives every package separate production and test batches (`Batch { name: "p2p_conn", include: [...], exclude: ["*_tests.blood"] }`, tests `{ marks: [.Leaf], ... }`) and keeps production files `<= 680` lines; `AGENTS.md` documents that test edits should not invalidate main batches `[V]`.
- **switchblade**'s root manifest uses `batches` with a `.Leaf` tests batch and says so explicitly: *".Leaf so test edits never invalidate main batches"* `[V]`.
- **Redspine status:** no `batches` anywhere; large production files and a 5,526-line `model_tests.blood` share package builds with app code. There is no file-size or layer-direction rule comparable to blood-p2p's `<= 680` or bloodshot's DAG proof.

### 3.3 Typed contracts, auth primitives and generated surfaces

- **blood-web** defines typed `Endpoint` / `Mutation` / `RpcError`, auth/session primitives, and sync room/server packages, so the route, wire shape and auth requirement live together rather than in parallel client/server string tables `[C]`. **nightmail** (not a Blood app, but an anomalyco reference for contract discipline) keeps one public API contract shared by dashboard/SDK/MCP and regenerates its OpenAPI/SDK rather than hand-editing duplicate definitions `[V]`.
- **Redspine status:** every HTTP operation requires coordinated edits across: server route constant + `b.add` registration in `api.blood`, route dispatch if-chain, handler in a domain file, auth helper call in that handler, request body cap plan, security-header classification, client URL builder and JSON encoder in `model_parsers.blood`, request state in `Await`/`Model`, response parser in `model_responses.blood`, and UI message/arm. Auth is repeated in handlers across 23 files (`authenticate_any`/`authenticate_bearer`/`authenticate_session`), and CSP/cache classification in `on_send` manually enumerates route IDs. This is the largest maintainability/security-drift surface in the repo.

### 3.4 Client state decomposition and UI runtime

- **blood-web** exposes `View.memo` and a pure `ViewCore`/`App` core; **switchblade** has a dedicated `libs/ui` with an engine test suite that includes `engine_memo_tests.blood`, `live_box_tests.blood` and motion tests. Both organize code by component/reducer boundaries with explicit memo invalidation `[V]`.
- **blood-p2p** and **isocast** keep verification models and fault simulation packages separate from shipping directories (`p2p_verify`; isocast `verify/` formal models and `sdk/` zero-FFI client) `[V]`.
- **Redspine status:** the UI layer already has design tokens and reusable component helpers, but state is a single flat `Model` and all commands are a single 436-variant `Msg` enum routed through a 980-line `on`. A change to any feature touches the same struct/enum/match; incremental memoization is impossible because no stable memoized subtrees or revision stamps exist. The previous note 21 recommendation to adopt `VList`/`View.memo`/`ui.Rev` is still open and now backed by concrete monolith measurements.

### 3.5 Test tiers and verification models

- **blood-p2p** has dedicated `p2p_verify` with model tests, codec fuzz tests, conformance tests and mutation gates, plus `verify` as a package dependency `[V]`.
- **isocast** keeps a `verify/` package with exhaustive BFS safety, SCC liveness, mutation breaks, and `SimFs`/`SimNet` fault simulations, plus separate read-only QA verifiers `[V]`.
- **bloodshot** makes a frame a pure function of `t_ns`, verifies picture/audio/scene rules on CPU, and treats deterministic verification as an architectural boundary rather than an afterthought `[V]`.
- **Redspine status:** excellent integration/end-to-end coverage (client/server/Android unit suites, full live gate, emulator QA, soak), but pure-engine verification is mostly example-based. There are no property/model/mutation tests for sync canonical ranges/merge/compaction, EPUB range/layout invariants, or route schema/codec compatibility. The `verify`/`property` package and deterministic fake clock/net adapters recommended in note 21 remain unadopted.

### 3.6 Dev loop and introspection

- **switchblade** exposes a control socket with headless `ctl inspect`/JSON/search/screenshot and a hot-reload dev ABI; **blood-web** has a `web.dev` hot-reload path; **isocast** ships `isocast-ctl` and verification CLIs `[C]`.
- **Redspine status:** has useful equivalents already — `api_screen()` WASM export, Web smoke scripts, Android emulator QA and evidence capture — but no uniform machine-readable screen/state snapshot contract shared by Web and Android tests. This is a lower-priority opportunity compared with the structural items above.

---

## 4. Prioritized recommendations

| # | Finding | Evidence | Recommendation | Priority / effort / risk |
|---|---|---|---|---|
| 1 | Two diverging EPUB reader engines | `packages/epub/src/{dom,text,flow,ranges,layout,epub}.blood` vs near-copies in `packages/android/core`; DOM differs (`xml` vs `blood_html`), Android layout adds bold/italic/block_kind, EPUB adds TOC/resources | Extract/consume one shared pure reader-core package; make Android core depend on it and keep only display/host adapters local | **P0** / M / medium |
| 2 | Hand-duplicated HTTP route + wire contract | 133 routes in `api.blood`, auth calls in 23 files, 3,719-line client parsers, 97 `Await` states, manual CSP/cache route lists | Add pure `packages/protocol` with route metadata (method/path/auth/body/CSP) and shared request/response codecs; make server dispatch/auth default-deny from metadata and client derive paths/parsers from it | **P0** / L / medium |
| 3 | Monolithic client state and no UI memoization | `Model` 650 fields, `Msg` 436 variants, `draw`+`on` ~3k lines, 0 `View.memo`/`ui.Rev`/`VList` uses | Split state into domain slices/reducers; wrap shell/chrome/lists in `View.memo`+`ui.Rev`; evaluate `VList` for long chapter/catalog lists | **P1** / L / medium-high |
| 4 | Sync load ignores snapshot state | `persist.blood` `load_server_catalog` reads `snapshot_seq` but replays `sync_archive`+`sync_op`; `replay_state_json_through` only used by compaction/tests | Hydrate `state_json`/`daily_stats_json` from `sync_snapshot`, replay only `seq > snapshot_seq`, defer derived rebuilds; validate against live sync assertions | **P1** / M / medium |
| 5 | Network policy mixed with host FFI; broad caps | `packages/egress/src/http.blood` 750 lines combines URL/SSRF/redirect policy and OpenSSL FFI; egress/metadata declare full cap sets and `allow_ffi` | Extract pure URL/redirect/SSRF/DNS-policy + codec package (`caps: []`, fake resolver/transport); keep narrow TLS host adapter; audit `.Process`/`.Stdio`/`.Scheduler` grants | **P1** / M / low-medium |
| 6 | No Blood batches or architecture gates in CI | No `batches` in any `package.blood`; CI has doc/artifact check + verification but no `blood lint`, file-size budget, or dependency-DAG check | Add production/test `batches` (`.Leaf` tests) to big packages; add `blood lint`, source-size budget with exceptions, forbidden-edge/DAG check, and duplicate-engine check | **P1** / S-M / low |
| 7 | Little property/model verification for pure engines | Sync/EPUB tests are example-based; no `verify` deps or mutation/conformance tier | Add `verify` property/model tests for sync canonical/merge/compaction and EPUB ranges/layout; add deterministic fake net/clock doubles | **P2** / M / low |
| 8 | Migration ownership split and stale package docs | Migrations 1–6 in `packages/store/src/schema.blood`, 7–24 in `packages/server/src/db.blood`; store manifest still says "migrations 1-6" | Move to one migration owner/registry (or package all under store) and update drift checker/docs | **P2** / S-M / low |
| 9 | No uniform headless inspection/debug surface | Web `api_screen` vs Android adb/QA scripts; switchblade has `ctl`/ControlSocket | Standardize a tiny screen/state/timing JSON snapshot API across Web and Android hosts for QA/automation; keep scope small | **P2** / S-M / low |

### 4.1 R1 — One shared pure EPUB/reader core

**Why this is P0:** this is the clearest case of architectural duplication in the repo and it is already drifting. `packages/android/core/dom.blood` parses XHTML with `blood_html`, while `packages/epub/src/dom.blood` uses the `xml` package; `layout.blood` in Android adds `block_kind`/`is_bold`/`is_italic` fields; Android `epub.blood` adds `EpubTocItem`/`EpubResource`. Every layout/text/flow fix currently has to be ported by hand, and tests on one side give no assurance for the other.

**Concrete target:** define one pure reader-core package (either expand `redspine_epub` or add `redspine_reader_core`) exposing parser → DOM → flow → layout/text/ranges with no UI/host types; have `redspine_android_core` depend on it and map its richer display fields (`is_bold`/`is_italic`/`block_kind`) from the shared flow/style data in an Android adapter. Pick one XHTML parsing path behind the shared DOM interface. Keep Android's reader state machine, PDF handling and platform display code in `android/core`; keep server EPUB analysis using the same core package.

**Execution guard:** add a golden-file/equivalence test that runs representative EPUB chapters and asserts identical canonical ranges and line/layout geometry across server and Android fixtures before removing copies. Update `codebase-map.md` and artifact freshness inputs when `android/core` starts depending on `redspine_epub` (the APK freshness list in `scripts/check_agent_docs.py` already watches `packages/android/core` and `packages/client/src`; add `packages/epub` if it becomes a build input).

### 4.2 R2 — Pure protocol package and metadata-driven routes

**Why this is P0:** Redspine's contract surface is its highest-traffic change area. Today adding or changing one endpoint requires synchronized edits in multiple server files and multiple client files, and auth/security classification is a hand-maintained property of route IDs in `api.blood`. Blood-web demonstrates the alternative: typed endpoints/mutations with errors and separate auth/persistence packages; even without adopting its framework, we can adopt the structure.

**Staged path:**
1. Create `packages/protocol` with `caps: []`, `test_caps: []`, and a declarative route metadata table: stable route key, method, path template, auth requirement (none/web/bearer/device-or-web/admin), body limit/plan kind, cache/CSP class, and request/response DTO types. `api.blood` builds its `RouterBuilder` and `on_send` classification from that table, and dispatch validates the auth requirement before entering handlers (removing repeated `authenticate_any` calls from domain handlers, leaving only per-object ownership checks).
2. Move client URL builders and request JSON encoders into pure functions beside the DTO definitions, and share response decoders between server tests and client parsing where practical. The server can also use shared response structs for `/api/v1` rather than maintaining parallel JSON field lists.
3. Keep the protocol package pure Blood with no host dependencies, and make it the single source for route/contract tests (e.g., every route has an auth class, a body limit, and a contract parse test).

This does not require adopting `anomalyco/blood-web` (experimental, no tags as of note 22); it borrows its typed contract boundary `[C]`.

### 4.3 R3 — Split client state and adopt memoization/virtualization

**Why P1:** the shared client is already modularized by file (9 model + 7 UI files), but not by state boundary. All model files share one namespace and one flat `Model`, one `Msg` enum and one pair of `draw`/`on` routers, so features cannot be changed or optimized independently. This also blocks the mtime/scroll performance work that `View.memo`/`ui.Rev` enable.

**Concrete path:**
- Group `Model` fields into nested domain structs (shell/nav, catalog/work-detail, reader, sources, uploads/imports, options/prefs, jobs, offline, notices) with small pure update functions per domain. Keep a thin top-level `Model` for compatibility and migrate one domain at a time, using `model_tests.blood` to lock behavior.
- Replace the global 436-variant `Msg` with domain message enums wrapped in a small top-level envelope (or keep top-level variants temporarily while dispatching by domain helper) so each screen owns its actions.
- Move per-screen `draw` and `on` blocks out of `ui.blood` into the existing feature UI files, keeping `ui.blood` as shell + orchestration. Target: no production client file above ~1,000–1,500 lines without an explicit exception.
- Adopt `ui.View.memo` + `ui.Rev` for stable chrome (desktop sidebar, bottom nav, tab bars) and row/card lists; evaluate `VList` for the chapter drawer/reader, catalog grid and history/updates lists. Add a small UI test or frame-invalidations check so memoized subtrees actually skip rebuilds.
- Keep cross-host consistency: do the same domain boundary in Android core where it duplicates reader state, so Web and Android do not drift again.

### 4.4 R4 — Snapshot-first sync hydration

**Why P1:** `load_server_catalog` currently loads all archived and active rows into memory and applies each through `srv.state.apply`, even when `snapshot_seq` is already populated by compaction; the `state_json` field is maintained but not read back for hydration. Long-lived accounts will pay increasing startup/push latency. The fix path is already scoped in note 21: implement snapshot JSON load/validation, apply only rows above `snapshot_seq`, rebuild derived daily stats once, and add equivalence tests comparing full replay vs snapshot+tail replay. Keep an explicit fsck/repair fallback when snapshot JSON fails validation or is older than schema.

### 4.5 R5 — Pure egress policy + narrower capabilities

**Why P1:** security-sensitive URL parsing, redirect handling, SSRF/DNS pinning policy and request/response codecs are currently embedded in the OpenSSL FFI module. This makes pure unit testing harder and forces any package that only needs a codec/validation to inherit broad host capability sets. Split into:
- pure `redspine_netpolicy` (or submodule/package) with `caps: []` for URL normalization, redirect rules, host/IP classification, header stripping, and policy decisions driven by a resolver/transport interface;
- host adapter in `redspine_egress` that still owns the audited TLS/FFI and system CA/DNS access, with only the caps it truly uses.
Add deterministic `SimNet`-style tests for redirect/SSRF edge cases and audit capability declarations in `packages/egress/package.blood`, `packages/metadata/package.blood`, and `packages/store/package.blood` against actual `std.sys.*` usage (keeping `test_caps` minimal where possible, as in blood-p2p).

### 4.6 R6 — Batches and architecture fitness gates

**Why P1, low effort:** cheap CI/compile-time guardrails that make R1–R3 durable. Add to each large package manifest:
```text
batches: [
  Batch { name: "main", include: ["src/*.blood"], exclude: ["src/*_tests.blood"] }
  Batch { name: "tests", marks: [.Leaf], include: ["src/*tests.blood"] }
]
```
(Use the exact per-package globs matching Blood v0.0.28 batching syntax as in blood-p2p/switchblade; keep test files matched by test batch only.) Split `model_tests.blood` into a handful of domain test files before/while batching so test edits do not rebuild production batches. Add CI steps for `blood lint` (verify subcommand availability on 0.0.28 first), a source-size budget report with an explicit allowlist, and a Python/Blood architecture check that fails on forbidden edges (e.g. `android/core` duplicating EPUB files after R1, client importing host/server modules, production files over budget). Prefer a `blood map`-based DAG check if cheap to write; otherwise a small dependency parser over `package.blood` is enough for Redspine's scale.

### 4.7 R7–R9 — Follow-on improvements

- **R7:** add `verify` property/model tests for sync (canonical intervals, HLC ordering, merge/compaction equivalence, snapshot+tail equivalence) and EPUB ranges/layout. This pairs with R4/R1 and gives fast feedback for two pure engines that already avoid caps.
- **R8:** consolidate schema/migration ownership so migrations 1–6 and 7–24 do not live in different packages with different docs; update `packages/store/package.blood` and `docs/agents/codebase-map.md` to match. This is a small clean-up, not a blocker.
- **R9:** if QA automation needs it, standardize a tiny JSON snapshot API from `web.blood`/`abi.blood` (screen, focus, dirty bits, selected entity, render timing) modeled on switchblade's `ctl inspect`, instead of adding browser/ADB-specific inspection. Defer hot-reload or desktop hosts until core refactors are complete.
---

## 5. What to adopt now, later, or not

**Adopt now (pattern-level, ordered):**
1. Shared pure reader core + golden equivalence tests (R1).
2. Pure protocol package / metadata-driven routes + default-deny auth enforcement (R2).
3. Domain-sliced client state, per-feature `draw`/`on`, `View.memo`/`ui.Rev` first (R3).
4. Snapshot-first sync hydration (R4).
5. Pure network policy split + capability audit (R5).
6. Batches, `blood lint`, size/DAG gates in CI (R6).

**Evaluate later:** property/model verification tier for pure engines (R7), migration ownership cleanup (R8), standard headless inspection API (R9).

**Do not adopt as-is:**
- **`anomalyco/blood-web` as a dependency/framework:** experimental, no tags, and Redspine already has a working shared client + WASM/Android host; borrow its typed contract, auth separation and `View.memo` patterns instead (consistent with note 22).
- **Crypt's per-profile local service model:** crypt is a local desktop app fronting a loopback service; Redspine is a self-hosted multi-client server, so only its package/FFI split and narrow principals ideas transfer.
- **Switchblade's plugin runtime:** Redspine already has confined PsychoScript JS plugins and Landlock worker isolation; revisit a WASM plugin host only if untrusted native-style plugins become a requirement.
- **isocast/bloodshot media pipeline artifacts:** valuable verification discipline (pure `t_ns -> Frame`, formal models, separate QA binaries) but not applicable code.

## 6. Follow-up checklist (target files)

- [ ] **R1** — extract shared EPUB reader core; make `packages/android/core` consume it; remove copied `dom/text/flow/ranges/layout/epub` files; add cross-platform golden tests; update `docs/agents/codebase-map.md`.
- [ ] **R2** — add `packages/protocol` route metadata + shared DTO/codecs; generate `api.blood` route table and `on_send` classification from it; enforce required auth centrally; migrate domain handlers off repeated auth helpers; migrate `model_parsers.blood` path/JSON builders incrementally.
- [ ] **R3** — introduce domain state structs in `packages/client/src/model.blood`; split `Msg`/`draw`/`on` by screen; add memoized shell/lists and measure invalidation; evaluate `VList` for long lists.
- [ ] **R4** — hydrate `state_json`/`daily_stats_json` in `packages/sync-store/src/persist.blood`; replay tail only; add equivalence/repair tests; rerun sync live suite.
- [ ] **R5** — split `packages/egress/src/http.blood` policy/codec into a pure package; shrink `caps` in `packages/egress/package.blood`, `packages/metadata/package.blood`, `packages/store/package.blood`; add pure policy tests.
- [ ] **R6** — add `batches` (`.Leaf` tests) to `packages/client`, `packages/server`, `packages/android/core`, `packages/sync-store`, `packages/epub`; add lint/size/DAG checks to `scripts/verify-m2.sh` and `.github/workflows/ci.yml`.
- [ ] **R7** — add `verify` property tests for sync/EPUB; wire a fast pure test tier.
- [ ] **R8** — unify migration ownership across `packages/store` and `packages/server/src/db.blood`; fix store manifest comment and drift docs.
- [ ] **R9** — define a small JSON inspection snapshot shared by Web and Android hosts if QA needs it.

---

## 7. Implementation status (2026-12-31)

The primary architecture recommendations (R1–R7) were implemented as a follow-up pass:

- **R1 shared reader core — done (commit `f905868`):** `packages/android/core` now depends on `redspine_epub`; the six duplicated parser/flow/layout/text/ranges/epub files were removed. `redspine_epub` now owns the tolerant `blood_html` XHTML front-end, incremental parser/TOC/resources, word-aware layout and cover extraction. Android core 57/57 and server 92/92 tests pass.
- **R2 protocol contract — done (commit `a16bfa0`):** new pure `packages/protocol` (`caps: []`) holds all 133 route specs (id, method, path, auth class, body flag, response surface). Server route registration, default-deny credential precheck and CSP/cache surface classification derive from it; protocol invariant tests cover uniqueness and public-route closure. Client now uses protocol path helpers for boot/setup/login endpoints (incremental migration of remaining path builders).
- **R3 state slices + memoization — done (commit `154d906`, extended after):** `NoticesState`, `UploadState`, `OfflineState`, `AuthState`, `ReaderPrefsState` and `OptionsState` (93 fields total) are nested domain slices in `model_state.blood` with references migrated across client/Android hosts; desktop nav, phone bottom nav, phone topbar and fold rail use `begin_memo`/`end_memo` with explicit stamps covering screen, unread count, filter/locale, panel state and app-shell inputs.
- **R4 snapshot hydration — done (commit `662c1ee`):** full-fidelity versioned `state_snapshot` JSON (LWW keys, evidence, masks, history, tombstones, item/collection/session/daily state) hydrates `load_server_catalog`; only ops above `snapshot_seq` replay, with legacy public-JSON fallback and tests proving archived rows can be absent.
- **R5 pure egress policy — done (commit `72af41b`):** `redspine_egress` is pure `caps: []` (HTTP wire, URL/SSRF/allowlist/redirect policy, header sanitization, 8 policy/wire tests); OpenSSL FFI moved to narrow `redspine_egress_tls` (`caps: [.Env, .Stdio]`). `redspine_metadata` and `redspine_store` caps were narrowed accordingly.
- **R6 build/CI fitness gates — done:** production/test `batches` with `.Leaf` test batches added to client, server, Android core, sync-store, epub, egress, egress_tls, protocol and metadata; `scripts/check_architecture.py` enforces pure-package caps/FFI bans, forbidden dependency edges, shared reader core, batches and 4,000-line production budget; root `blood-lint.json` allows existing legacy warning classes while `blood lint` catches new ones; `verify-m2.sh` `root_check` runs `blood check`, architecture check, protocol/epub tests and `blood lint`.
- **R7 property/model tests — done:** `verify` test dependency added to `redspine_epub` and `redspine_sync_store`; property tests cover range normalization invariants, deterministic layout/page-range invariants and arbitrary full-state snapshot roundtrips.

- **R8 single migration ownership — done (follow-up):** all 24 migrations now live in `packages/store/src/{schema.blood,product_migrations.blood}` (base 1–6 + product 7–24, combined `redspine_store.migrations()`); `packages/server/src/db.blood` only delegates; drift checker validates the single owner.
- **Protocol client path migration — done (follow-up):** `redspine_protocol.build_path` expands route templates; all client production `/api/v1` path literals were replaced with protocol `path_of`/`build_path` calls (tests retain literal assertions).

Still open from the comparison: R9 uniform headless inspection API, full client DTO/codec migration into `packages/protocol`, further state-slice extraction (reader/options/session), broader `VList` adoption, and splitting the large leaf test files.




