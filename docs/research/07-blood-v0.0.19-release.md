# 07 — Blood v0.0.19 release assessment (live investigation)

> **Post-decision note (owner, 2026-12-22):** the purpose of Sanguine is to test Blood, so **Blood is the first choice for the server, web admin and Android app**; whatever is missing gets built in Blood or ported from Rust/other languages. This note's recommendation to keep Rust + Rune as the production baseline is therefore superseded. Its release facts, probes and gate findings remain valid as the **production-hardening checklist** and gap inventory; the Rust/Rune stack becomes donor code and a gated fallback, not the baseline. See design docs 03/05/08, ADR-005/006/009/013/014/015/016.

**Investigated:** 2026-12-22 (after the release appeared on GitHub).  
**Scope:** what actually shipped in the first public Blood release, hands-on verification in `/tmp/opencode`, and what it changes for Sanguine's gated Blood port.  
**Tags:** `[V]` verified from release artifacts/source or by running the compiler here · `[C]` vendor/README claim, not independently verified at scale · `[I]` inference/recommendation.  
**Supersedes:** the release-status parts of [05-blood-readiness](05-blood-readiness.md) (that note's gates, risks and evidence framework remain the baseline; its "no public compiler" status is now history).

---

## 1. Bottom line

**Blood is real and usable today — as an early pre-alpha language, not as a production security boundary.**

- `anomalyco/blood` now has public source, a tagged **v0.0.19** release (2026-12-22T20:38:16Z), prebuilt compilers, docs, a comprehensive stdlib and first-party packages, and large working applications.
- Three previously missing Sanguine building blocks now exist in public, mostly pure-Blood form: **`bsqlite`/`sql.sqlite`** (SQLite 3 reader/writer with WAL, transactions and external-content FTS5), **`pkg/http`** (HTTP/1.1 + HTTP/2 client/server, routing, cookies, SSE, typed derives), and **`std.crypto.Argon2`** (RFC 9106) — plus **`pkg/ui`** (desktop, iOS, Android, web), `pkg/zip`, `pkg/xml`, `pkg/pdf`, `pkg/image`.
- It is explicitly **not production-ready**: early pre-alpha, no backward compatibility before 1.0, the ownership checker has known gaps, `std.crypto`/TLS are unaudited, release archives are built by private CI and are not byte-reproducible, and there is only one public release so far. The release notes themselves say to terminate TLS in front of Blood (Caddy/nginx/HAProxy/Cloudflare) or link an audited native library, and not to use the crypto/TLS in production.
- **Recommendation for Sanguine:** keep the **Rust + Rune** implementation as the production reference, and **start the timeboxed B1 core-port spike now** against the golden vectors. A small B1.5 server-slice spike (bsqlite + FTS5 + `pkg/http` + Argon2 behind a reverse proxy) is also justified. Do not replace the production Rust server with Blood until the production gates in §7 pass.

---

## 2. What shipped (verified)

| Item | Evidence |
|---|---|
| Repository | `github.com/anomalyco/blood`, default branch `dev`, MIT, created 2026-12-12. ~2,977 stars / 45 forks / 51 open issues at check time; contributors are asked to file issues, not PRs. `[V]` |
| Release | Single public release **v0.0.19**, published 2026-12-22T20:38:16Z; tag commit `2d107f137191b2c89b36998034017627a48fbf34` ("Release Blood 0.0.19", 11:47:54 -0800). `dev` was one commit ahead at check time (`ffbc467`, a bsqlite CLI help fix). `[V]` |
| Archives | Linux x86-64 (120 MB), Linux arm64 (123 MB), macOS arm64 (122 MB); each contains `blood`, `blood-dev`, precompiled `std-store`, `share/`. No official Windows archive; Windows is documented as experimental from source. `[V]` |
| Integrity | Downloaded `blood-0.0.19-linux-x86_64.tar.gz`; SHA-256 `1ed9c1a2…a1b9c8` matched `SHA256SUMS.txt` on the release. Build provenance: built by anomalyco's **private CI**, **not byte-for-byte reproducible**; public Stage-2 self-hosting checks cover Linux x86-64 and macOS arm64. `[V]` |
| Platforms & prerequisites | Linux x86-64 needs **x86-64-v3** (AVX2/BMI2: Intel Haswell or AMD Zen or newer), glibc 2.27+, Clang 16+; Linux arm64 needs glibc 2.27+, Clang 16+, Graviton2/RPi5-class CPU; macOS 15+ Apple Silicon; musl/Alpine unsupported. `[V: README, UPGRADE.md, docs/blood-defaults.md]` |
| Source tree | 5,764 `.blood` files / ~3.66M lines; `compiler/` 2,109 files / ~1.39M lines; `std/` 600 files; 87 `pkg/` directories; 24 applications under `apps/` (bgrep, bfd, bdu, bjq, bawk, bsqlite, bgit-like tools, bterm, bwc, …). `[V: local clone]` |
| Toolchain | Self-hosting compiler; `blood new/check/test/build/run/lint/map/show/profile/bench/pkg/toolchain/guide/lsp/daemon/update`; property tests, model checking (`verify`), `@derive` JSON/CLI/HTTP/SQL, `needs`/`fails` effects, `provide`/`layer` test doubles, C FFI, WASM and native targets. `[V: CLI help, docs]` |
| Docs | README rewritten for the release; `docs/guide/*` (language, ownership, effects, bytes, packages, concurrency, testing, ui, perf, ffi, style, naming, traps); `docs/features/ownership-spec.md`; `skills/blood/SKILL.md`; `blood guide`; API signatures. `[V]` |
| Known warnings | Early pre-alpha; no backward compatibility before 1.0; ownership checker "still accepts some unsafe programs"; `std.crypto`, BLAKE3 in `std.hash`, `pkg/tls`, `pkg/tls/io`, `pkg/http/tls`, `pkg/jwt`, `pkg/bls`, `pkg/kzg`, `pkg/merkle`, `pkg/secp256k1` unaudited; `std.Map`/`Set` unseeded (use `std.SecureMap` for untrusted keys); Argon2 is outside constant-time checks; `--dev` builds lack constant-time checks; Windows experimental. `[V: SECURITY.md, README, std/crypto/README.md]` |

**Release-notes highlights `[V: UPGRADE.md]`:** self-hosting compiler and std written in Blood; incremental checks; explicit effects/tests; value semantics without GC or lifetime annotations; bundled std/pkg/docs/skill; command logging off unless `BLOOD_CALLS` is set; package names lower-case dotted and scoped; native dependencies need `allow_ffi: true`; new live defaults for Clock/Net/Poll; explicit-only `blood update`; one known language bug: in `f(p, g(mut p))`, `f` can receive `p` after `g` changes it — copy with `let`/`.clone()` when needed.

---

## 3. Hands-on verification (this machine)

Environment: Linux x86-64, AMD Ryzen AI MAX+ 395 (AVX2/BMI2/AVX-512), glibc 2.44, Clang 23.1.5. Used the official archive extracted under `/tmp/opencode/blood-bin/v0.0.19`; no installer script was run.

| Check | Result | Notes |
|---|---|---|
| `blood --version` | `blood 0.0.19 (#5e13f0cd, store vintage #c0ae8ad1)` | Binary starts with bundled `std-store` (177 MB) beside it. `[V]` |
| `blood new hello` | created package in ~2 ms | Files: `package.blood`, `main.blood`, `AGENTS.md`, `.gitignore`. `[V]` |
| `blood test` (hello) | 1/1 passed in **0.38 s** (cold) | `blood check` 0.03 s; re-run fast. `[V]` |
| `blood build hello.main -o hello-bin` | **0.37 s**, native binary **99 KB**, prints `hello from hello` | No runtime/server dependency for the trivial program. `[V]` |
| `blood pkg lock` for `sql.sqlite` | 3 verified dependencies (`bsqlite`, `sql`, `sql.sqlite`) fetched from public GitHub at tag `v0.0.19`, commit-pinned with BLAKE3 hashes | Works without private repos; requires explicit `caps`/`grants` (the dry-run tells you exactly which). `[V]` |
| Pure-Blood FTS5 probe | Passed | `sql.sqlite.Memory`; created `works` + `CREATE VIRTUAL TABLE works_fts USING fts5(title, content='works', content_rowid='id')`, inserted rows, `MATCH` joined to `works`; 1 result returned. Whole probe package test 0.38 s. `[V]` |
| `pkg/http` typed-API probe | Passed | `@derive(http.Api)` GET with `{id}`, `Users.Client` called through `http.Call.Loopback`; one test passed; package fetch+compile+test cold ≈ 2.3 s (10.5 s user CPU). `[V]` |
| HTTP server socket / load / TLS | Not tested here | Docs and 86 http test modules cover HTTP/1.1/2 server/client; production claims unverified. `[V: docs]` / open |
| Disk WAL / ACID / concurrency in bsqlite | Not benchmarked here | Source + docs describe WAL writer, concurrent WAL readers, ACID oracle harness and 99 bsqlite test modules; treat as strong claim needing our own benchmark. `[V: source docs]/[C]` |
| Android UI / WASM UI / Rune replacement | Not built here | `pkg/ui/android` requires manual C23 NDK/Vulkan host compilation; compiler has Android target/NDK code paths; Android is not in the README's supported host-platform table. `[V: source/docs]` / open |

Actual wall-clock observations are from a fast desktop CPU with a warm local cache for some steps; they show the tool is usable, not server performance.

---

## 4. Language and stdlib relevant to Sanguine

- **Ownership/value semantics without GC or lifetimes:** owned values, views, `mut`/`move` at call sites, 16 documented ownership rules (15 built? the spec says rule 15 is a design that isn't built), linear types, `Shared`/channels for sharing. Known checker gaps are acknowledged. `[V: docs/features/ownership-spec.md, SECURITY.md]`
- **Typed effects and errors:** `fn f(...) -> U needs { S } fails { E }`; services, layers and `provide` allow production/test swaps (e.g., `std.sys.MemFs`, `Clock.Fixed`, `Tasks.Deterministic`); `?`, `??`, typed catch, `defer`/`errdefer`. This maps well onto Sanguine's module boundaries (pure core vs `Fs`/`Net`/`Clock`/`Tasks`). `[V: docs/guide/effects.md]`
- **Refinement types now exist:** e.g. `type Month = u8 where self >= 1 && self <= 12`, `Month.check(n)`, guard narrowing, niche layout (`Option<Month>` is 1 byte per site example). Earlier research correctly called them undocumented pre-release; they are now a documented/example feature (still pre-alpha). `[V: blood-lang.org/refinements.blood.txt]`
- **Testing:** inline/property tests with shrinking (`std.Tape`, seeds, `--fuzz`, `--replay`), model checking and simulation in `pkg/verify`; deterministic task/clock/FS providers; `@budget(max_steps, max_heap_allocs, max_buffer_copies)` contracts. `[V: SKILL.md, README, pkg/verify/README.md]`
- **Concurrency:** structured `Tasks`/`PoolTasks`, `race`, channels/sinks, `Mutex`, atomics, cancellation/timeouts; no async/await syntax observed. `[V: docs/guide/concurrency.md, README]`
- **Packages:** `package.blood`/`workspace.blood`, `blood pkg add/lock/fetch`, Git deps pinned by tag/commit with `package.lock` BLAKE3 hashes, capability grants for transitive deps, no central registry, fetched packages get no host access unless granted, `allow_ffi` is trusted native code. First-party packages are fetched from the Blood repo at the matching compiler version. `[V: docs/guide/packages.md, hands-on lock]`
- **Targets:** native Linux x86-64/arm64, macOS arm64, Windows experimental, WebAssembly, iOS and Android code paths in compiler/UI packages; official prebuilt host archives are only Linux x86-64, Linux arm64, macOS arm64. `[V: README, UPGRADE.md, compiler target tests, pkg/ui docs]`

---

## 5. Sanguine needs vs Blood 0.0.19

| Sanguine need | What exists in v0.0.19 | Verdict / caveats |
|---|---|---|
| HTTP JSON API, auth middleware, streaming, cookies | **`pkg/http`**: HTTP/1.1 + HTTP/2 clients and servers, routing, forms, RFC 6265 cookies (HttpOnly/Secure/SameSite), SSE, WebSockets, HPACK, bounded parsers, timeouts, `@derive(http.Api)` with OpenAPI, loopback test client | **Present and usable behind a reverse proxy.** TLS/crypto in-process is unaudited; client dialer is IPv4-only; no transparent decompression; it is a young API. Our derive probe passed. |
| SQLite WAL + FTS5 + transactions + readers | **`bsqlite`** (180k lines, pure Blood; real SQLite-3 files, rollback/WAL writer, WAL frame reads, savepoints, triggers, views, upsert, FKs, window functions, JSON1, external-content FTS5 with `unicode61`), **`sql`** (typed rows, migrations, tx) and **`sql.sqlite`** (`Open` WAL + reader pool + prepared-statement LRU, `Memory`) | **Present and close to Sanguine's design.** Verified FTS5 `MATCH`+JOIN in memory. Limits: no recursive CTE, right/full/natural joins, GLOB/REGEXP/MATCH, custom collations, virtual tables other than external-content FTS5, UTF-16, general correlated subqueries, virtual columns. `PRAGMA foreign_keys` defaults OFF on raw connections (`sql.sqlite.Open` sets ON); frozen default wall clock must be overridden; WAL `synchronous=NORMAL` can lose recent commits (use FULL for Sanguine). Needs our schema/query/ACID/perf test. |
| Password hashing / KDF | **`std.crypto` Argon2id/i/d** (RFC 9106 vectors, pure Blood, zero FFI) plus SHA-256, HMAC, AES-GCM, ChaCha20-Poly1305, Ed25519, etc. | **Present but unaudited**, Argon2 not covered by constant-time CI; source warns "do not use in production." For a production Blood port either accept documented risk or FFI to an audited library (libsodium/argon2) and review it. |
| TLS / HTTPS | **`pkg/tls` + `pkg/tls.io`**: pure-Blood TLS 1.3 (X25519/P-256, RSA-PSS/ECDSA/Ed25519, ALPN), X.509 path/SAN checks; no TLS 1.2, no OCSP/CRL, no resumption | **Do not use in production.** Release notes explicitly recommend terminating TLS with Caddy/nginx/HAProxy/Cloudflare in front — same as Sanguine's existing deployment plan. In-process TLS can remain off. |
| ZIP + XML for EPUB | **`pkg/zip`** pure Blood, bounded, stored+deflate, ZIP64, CRC checks, deterministic writer; **`pkg/xml`** bounded incremental XML 1.0 token scanner, no external entities | ZIP is strong for EPUB containers. XML is a *tokenizer*, not an HTML5/XHTML tree builder; our `epub_text_v1` / flow-tree parser would still need an XHTML parser (write in Blood or FFI). Fuzz/corpus parity tests still required. |
| PDF metadata/page count/text | **`pkg/pdf`**: parses PDFs, page count (`quick_page_count`), page collection, text extraction, split/merge/write | Page-count/metadata needs are covered; **page rasterization is not** — our `PageRasterizer` (PDFium/FFI or platform bridge) remains. |
| Images | **`pkg/image`**: pure decoders/encoders for PNG, JPEG (incl. progressive/scaled), GIF, WebP, BMP, QOI, PPM; resize/crop/flatten | Good fit for covers/EPUB images; benchmark on Android/Web usage. |
| UI (web admin, Android app) | **`pkg/ui`**: retained GPU UI kit; desktop (macOS/Linux/Windows via native shell), iOS, **web** (`ui.web` wasm host), **Android** (`ui.android` pure-Blood surface driver + C23/Vulkan/JNI NDK host, manual compile until link entries land in `package.blood`); `ui.app` desktop runner; `ui.kit`, text fields, canvas, accessibility, headless hosts | **Exists across all four targets but is early and not turnkey on Android.** For Sanguine, keep Rune for the Rust reference UI; a future Blood UI port is plausible for web/desktop, and Android would need a packaging spike. |
| Background jobs / rate limits / scheduling | **`std.tasks`**, channels, pools, `pkg/schedule` (retry/repeat with jitter), `pkg/ratelimit` (token bucket), `pkg/pool`, `pkg/cache` | Building blocks exist; our job table/lease/queue design stays ours. |
| Testing / determinism | Built-in test runner, property tests + shrinking, `pkg/verify` model checking, effect layers for FS/clock/tasks | Strongly aligned with Sanguine's golden-vector/property-test plan. |

---

## 6. Gate assessment against doc 03 §3.4

| Gate | Status at v0.0.19 | Evidence / remaining gap |
|---|---|---|
| **G1 Public compiler** | **Pass with caveat** | Public source + tag + MIT + Linux x86-64/arm64 + macOS arm64 archives; checksum verified; compiler ran here. **Gap:** archives are built by private CI and are **not byte-for-byte reproducible**; Windows/musl not officially supported. |
| **G2 Docs + versioning** | **Partial** | Extensive public docs, guides, API signatures, skill, examples; explicit pre-1.0 no-backcompat policy. **Gap:** only **one** public release so far; APIs/syntax/cache formats may change between 0.x releases. |
| **G3 Data** | **Pass (with compatibility limits)** | `bsqlite` + `sql.sqlite`: WAL, transactions, savepoints, FTS5 external-content `unicode61`, 99 test modules, ACID oracle; FTS5 probe verified here. **Limits:** SQL subset, FTS5 tokenizer/config limits, raw connection FK default OFF, frozen default clock, NORMAL durability caveat; our schema must be tested. |
| **G4 Network + security** | **Partial** | `pkg/http` (HTTP/1.1+2, routing, cookies, SSE, typed derive) verified via loopback test; `std.crypto.Argon2` exists. **Gap:** no audited crypto/TLS; TLS 1.3 only, no revocation checks; vendor says do not use in production; auth code would rely on unaudited Argon2 unless FFI to an audited library. TLS can be offloaded to a reverse proxy (already our plan), but password hashing still needs an explicit decision. |
| **G5 Packages** | **Pass** | Monorepo first-party packages fetched from public GitHub at matching version, `package.lock` pins commit+BLAKE3, capability grants, Git dependencies by tag/commit; hand-on lock/fetch verified. No central registry (by design). |
| **G6 Operations** | **Partial** | Rich CLI (check/test/build/run/lint/map/show/profile/bench/package/toolchain/LSP/daemon/update), precompiled std-store, SHA-256 archives, docs. **Gaps:** non-reproducible private-CI archives, pre-alpha ownership-checker gaps/security fixes, no long-term release history, Android/mobile packaging not turnkey. |
| **G7 Ecosystem + proof** | **Emerging / not yet** | Huge first-party std/pkg/app corpus (87 packages, 24 apps, 3.66M lines), real CLI apps, pure-Blood SQLite/HTTP/UI; no independent production-service deployments or third-party ecosystem yet, first release is hours old. |

---

## 7. What this means for Sanguine

### 7.1 Keep the Rust + Rune reference implementation

The production baseline stays **Rust + Rune** (ADR-005/006/013). Blood's own warnings (unaudited crypto/TLS, early ownership checker, no back-compat, single first release, private-CI non-reproducible builds) mean replacing the production server now would trade a boring, testable implementation for pre-alpha risk. Nothing in the Rust design is wasted: its pure crates and golden vectors are exactly the Blood port's specification.

### 7.2 Start the B1 core-port spike now (unblocked)

G1 is effectively met and the stdlib/packages needed for pure logic exist. Run the stage-1 spike from doc 03 §3.4 with a hard timebox (≤ 2 engineer-weeks):

1. Port one or two pure modules to Blood against `contracts/reading/`: e.g. `sanguine-core` interval/mask algebra + HLC key ordering + ISBN/identifier normalization, and/or `sanguine-text` `epub_text_v1` normalization/manifest/hash (needs ZIP/XML — `pkg/zip` + `pkg/xml` or a small parser).
2. Run the **same golden vectors and property cases** as the Rust crates; record compile/test ergonomics, diagnostic quality, performance, binary/WASM size.
3. Stop/continue decision at the end of the timebox: if friction is high (ownership-checker bugs, missing std features, XML/EPUB parsing cost), stay on Rust and re-evaluate later; if it is smooth, expand to a B1.5 server slice.

### 7.3 B1.5 proof-of-concept server slice (optional, after/with B1)

A separate spike branch — not production — could implement: `bsqlite`/`sql.sqlite` schema subset (works/editions/copies + FTS index with triggers) + `pkg/http` JSON endpoints (setup/login/catalog) + `std.crypto.Argon2` login + `std.SecureMap` where untrusted keys are hashed, deployed behind Caddy. Measure:
- whether our queries fit `bsqlite`'s supported SQL/FTS5 subset (no recursive CTE etc.);
- write/read throughput, WAL + concurrent readers, checkpointing, DB size, crash/restore behavior against the ACID oracle;
- HTTP server behaviour under load and malformed requests;
- Argon2 cost/memory and whether we need an FFI audited KDF for production.

### 7.4 Conditions before any production Blood port

- **Security:** an audit plan or actual audit for the crypto/KDF path we use, or FFI to an audited library (libsodium/argon2) plus a reviewed TLS-offload deployment; clarity on ownership-checker soundness and a security-fix track record.
- **Stability:** at least a few 0.x releases with a documented change cadence; our schema/queries/tests passing across at least two releases.
- **Data:** an independent Sanguine benchmark + ACID/recovery suite against `bsqlite` (our schema, 5k works/10k assets target, WAL readers/writer, backup/checkpoint, FTS5 ranking); confirm no feature we need is in the unsupported list.
- **Supply chain:** reproducible builds or an acceptable provenance policy for Linux releases.
- **UI:** if Blood is also meant to replace Rune UI, a separate spike must prove `pkg/ui` Android/web packaging, text/reading performance, camera/SAF-equivalent platform services and accessibility at Sanguine's bar. Until then, a Blood server port can sit behind the same API while the app/web stay Rune.

### 7.5 Revised review points

- The old "no public compiler by 2027-06-30" kill criterion is satisfied — replace it with a **production-readiness review**: if by **2027-06-30** the production conditions above (security, stability across releases, data benchmark, supply chain) are not met, drop Blood from the production roadmap and keep it as an optional experiment/tooling. The B1 spike can happen immediately.
- Keep watching `std.crypto`/TLS audit status, ownership-checker issues, bsqlite FTS5/SQL coverage, and `pkg/ui` Android packaging.

---

## 8. Open questions / what we did not verify

- Independent security audit of `std.crypto`/`pkg/tls` (none exists per vendor).
- Real-world HTTP/TLS/bsqlite performance under Sanguine's D1/D2 workloads; only a trivial FTS5 in-memory probe and a loopback HTTP derive test were run here.
- Android APK build of `pkg/ui/android` (requires NDK/C23/Vulkan host packaging) and its status in the compiler's supported-target matrix.
- Whether an XHTML/HTML tree parser suitable for real EPUBs can be built on `pkg/xml` cheaply, or needs FFI/an existing Blood package.
- Release cadence and backward-compatibility behavior of the 0.x line; `dev` already differs from the tagged release by a commit.
- Whether external contributors will be accepted (README says issues welcome, no outside PRs yet).

---

## 9. Sources checked (2026-12-22)

- Live site: <https://blood-lang.org/>, <https://blood-lang.org/llms.txt>, <https://blood-lang.org/llms-full.txt>, <https://blood-lang.org/refinements.blood.txt>, <https://blood-lang.org/orbit.blood.txt>.
- GitHub: <https://github.com/anomalyco/blood> (API metadata, releases, tags, contents), release <https://github.com/anomalyco/blood/releases/tag/v0.0.19> (`SHA256SUMS.txt`, `UPGRADE.md`, archives).
- Local clone `/tmp/opencode/blood-src` at tag `v0.0.19` (`2d107f137191b2c89b36998034017627a48fbf34`), with `dev` at `ffbc467`: `README.md`, `AGENTS.md`, `.github/SECURITY.md`, `docs/guide/*`, `docs/features/ownership-spec.md`, `docs/blood-defaults.md`, `skills/blood/SKILL.md`, `std/crypto/README.md`, `std/crypto/argon2.blood`, `pkg/README.md`, `pkg/http/README.md`, `pkg/bsqlite/README.md`, `pkg/sql/README.md`, `pkg/sql/sqlite/README.md`, `pkg/tls/README.md`, `pkg/zip/README.md`, `pkg/xml/README.md`, `pkg/pdf/*`, `pkg/image/README.md`, `pkg/ui/README.md`, `pkg/ui/android/README.md`, `pkg/verify/README.md`, compiler target/NDK tests.
- Hands-on runs under `/tmp/opencode/blood-bin/v0.0.19` and `/tmp/opencode/blood-test` (hello, sql.sqlite FTS5 probe, http derive loopback probe).