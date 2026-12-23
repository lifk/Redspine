# 05 — Blood readiness for Redspine

> **Post-decision note (2026-12-22):** the owner chose **Rust + Rune** for the reference implementation (server, web admin, Android app), superseding this note's "Go or Rust" phrasing. **Later on 2026-12-22 Blood v0.0.19 was publicly released**: the "no public compiler" status below is historical. See [07-blood-v0.0.19-release](07-blood-v0.0.19-release.md) for the live release assessment and updated gate status; the gates, risks and port plan below remain the baseline.

**As of:** 2026-12-22 (UTC). **Tags:** `[P]` verified from primary source · `[C]` vendor/author claim, not independently verified · `[I]` inference/recommendation.

**Bottom line:** Blood is real and is dogfooded inside Anomaly — the Crypt mail client was rebuilt in it and released 2026-12-20 — but it is **not yet a publicly usable language**: no compiler or stdlib source, no official release or tags, no public language reference, and no public package registry. Do not gate Redspine on it. Build the server now in a conventional host against a clean HTTP/JSON + SQLite contract; treat Blood as an optional later port or sidecar behind explicit gates.

## 1. Status board (2026-12-22)

| Item | Status | Evidence |
|---|---|---|
| Official repo | Placeholder only: `README.md`, `LICENSE` (MIT), `SECURITY.md`. Created 2026-12-12, last push 2026-12-13, 2 commits, no releases, no tags, ~2,854 stars, 35 forks, 26 open issues | [anomalyco/blood](https://github.com/anomalyco/blood), GitHub API metadata fetched 2026-12-22 `[P]` |
| Compiler + stdlib source | **Not published.** Site and README say "the compiler and language docs land next week"; the only date is that relative phrase since the 2026-12-11 launch. As of 2026-12-22 nothing has landed and no revised date or roadmap exists | [README](https://github.com/anomalyco/blood/blob/main/README.md), [HN 2026-12-11](https://news.ycombinator.com/item?id=50853238), [HN 2026-12-14](https://news.ycombinator.com/item?id=50883381); /compiler, /docs, /language, /roadmap probe 404; sitemap has 8 URLs `[P]` |
| Incidental compiler sighting | A **68 MB macOS arm64 tarball** `crypt-toolchain-3e3a92ed-6ad85ad3a-macos-arm64.tar.gz` is attached to a public Crypt release tag (asset uploaded 2026-12-20). Crypt's installer expects it to contain a pinned **Blood 0.0.4 SDK** (`bin/blood`, `bin/std-store`, `pkg/*`). Not an official Blood release; no source; HEAD-checked only, not downloaded | [release tag](https://github.com/anomalyco/crypt/releases/tag/toolchain-3e3a92ed-6ad85ad3a), [install-toolchain.sh](https://github.com/anomalyco/crypt/blob/v0.3.1/scripts/install-toolchain.sh) `[P]` |
| Internal compiler versions | Psychoscript requires **Blood 0.0.18** (docs refreshed 2026-12-21) and fetches `pkg/regex` from the private repo `anomalyco/blood-private`; Crypt pins **0.0.4**. `libs/ws` comes from a separate `blood-slack` checkout (GitHub returns 404). Rapid `0.0.x` drift | [psychoscript README](https://github.com/anomalyco/psychoscript/blob/67339f5/blood/README.md), [deps.sh](https://github.com/anomalyco/psychoscript/blob/67339f5/blood/psychoscript/deps.sh), [crypt scripts/b](https://github.com/anomalyco/crypt/blob/v0.3.1/scripts/b) `[P]` |
| Official downloads | Five CLI tools from blood-lang.org: **bgrep 0.1.7, bfd 0.1.2, bdu 0.1.1, bjq 0.1.1, bawk 0.1.1** (changelog dates 2026-12-11). Homebrew tap on 2026-12-22 is ahead: **bgrep 0.1.9, bfd 0.1.5, bdu 0.1.3, bjq 0.1.2, bawk 0.1.3, blood-tools 0.2.1**, plus five more tools (**bcsv 0.1.3, bdiff 0.2.3, bpm 0.1.3, bsort 0.1.1, btoml 0.2.0**) from anoma.ly/release. Site's `latest.json` still serves bgrep 0.1.7 | [changelog](https://blood-lang.org/changelog.md), [llms-full](https://blood-lang.org/llms-full.txt), [tap](https://github.com/anomalyco/homebrew-tap), [bgrep latest.json](https://blood-lang.org/releases/bgrep/latest.json) `[P]` |
| Platforms / license | Tools: macOS arm64, Linux x86_64 (v3 + baseline), Linux arm64, Windows x86_64. Linux needs glibc ≥ 2.34; no musl/Alpine, no Intel macOS. Repo and tool formulas declare MIT. The Crypt repo root has no LICENSE file; its bundled SDK has no separate license shown | [bgrep.md](https://blood-lang.org/bgrep.md), Homebrew formulas, [LICENSE](https://github.com/anomalyco/blood/blob/main/LICENSE) `[P]` |
| Conflicting "zero C" claim | Maintainer admitted on 2026-12-13 that `bdu` links "a small C terminal-restore helper" and said the page would be clarified; on 2026-12-22 the bdu page still says "zero unsafe, zero C". Crypt links C/ObjC and `libsqlite3`/`libssl`/`libcrypto` | [issue #7](https://github.com/anomalyco/blood/issues/7), [crypt provider manifest](https://github.com/anomalyco/crypt/blob/v0.3.1/libs/provider/package.blood) `[P]` |
| Independent coverage | HN threads are sceptical of an empty repo and missing docs. Clankerblog (2026-12-13) mixes in details of a different project, [jkindrix/blood](https://github.com/jkindrix/blood) (Coq proofs, generational refs); do not rely on it | [clankerblog](https://clankerblog.com/posts/blood-memory-safe-systems-language/) `[P]/[I]` |

**Dated trail**

- **2026-12-10/11** — five tools published (bgrep 0.1.5 … bfd/bdu/bjq/bawk 0.1.0); launch posts on HN (Dec 11) `[P]`.
- **2026-12-12 01:26 UTC** — `anomalyco/blood` repo created; bug reports arrive the same day `[P]`.
- **2026-12-13** — maintainer ships bawk 0.1.2, bjq 0.1.2, bdu 0.1.2, bfd 0.1.4, bgrep 0.1.8, blood-tools 0.2.1; last push to `anomalyco/blood` that day `[P]`.
- **2026-12-14** — second HN thread (51 points) points out there is still no compiler, docs or code sample `[P]`.
- **2026-12-16** — Crypt tag `toolchain-3e3a92ed-6ad85ad3a` created; tap ships bgrep 0.1.9 `[P]`.
- **2026-12-17** — Psychoscript adds its pure-Blood runtime under `/blood/` `[P]`.
- **2026-12-20** — Crypt 0.2.0 "rebuilt in Blood" released; SDK tarball uploaded `[P]`.
- **2026-12-21/22** — Psychoscript moves to Blood 0.0.18; Crypt 0.3.1 ships; `anomalyco/blood` still has no new push, no release, no docs `[P]`.

## 2. Language and stdlib capabilities relevant to Redspine

- **Public specification:** none. The whole public corpus is the landing page, five tool pages and changelog; there is no language reference `[P]`.
  - Marketing claims: native and WASM output, zero `unsafe`, refinement types that remove proven bounds checks, typed effects (`needs` / `fails`), no GC, value semantics, self-hosting compiler, and a typed definition-addressed store with "32 ms" one-file rechecks `[C]`.
  - How those guarantees are enforced in the compiler cannot be checked until source is released.
- **Syntax, from public Blood code (not docs):**
  - `fn f(a: T) -> U needs { … } fails { E } { … }`; `pub`/`priv`; `struct`, `enum`, `namespace`; `match`; leading-dot variants `.Some(x)`; `Option<T>`, `Vec<T>`, generic `Channel<Reply>`; `try { … } catch { e => … }`, `?`, `fail .Variant`.
  - `mut` parameters, `move`, `.clone()`; `@derive(Copy)`, `@overflow(wrap)`; string interpolation. Psychoscript's 0.0.18 conventions say no `let mut`, no `as` casts (use `.to_u32()`), no `+` on `str` `[P]`.
- **Effects and capabilities:**
  - Code declares concrete capabilities — `std.sys.Fs`, `.Net`, `.Poll`, `.Clock`, `.Time`, `.Random`, `.Stdio`, `.Env`, `.Process`, `.Dns`, `.TlsRoots`, `std.tasks.Tasks`, `sqlite.SqliteSys`, plus application services.
  - Implementations are supplied at entry points with `provide { std.sys.SystemFs, std.sys.Net.Live, … }`; tests use `test_caps: [.Clock]` and mock providers `[P]`.
  - Refinement-type syntax and guarantees, and an `Arena` capability (only in README marketing), are **not publicly documented** and no code example was found `[P/I]`.
- **Errors:** `fails { E1, E2 }` is checked in signatures; callers propagate with `?` or handle typed failures `[P]`.
- **Concurrency:**
  - No `async`/`await` syntax observed. Public code uses `std.sync.Channel`, `Sink`, `Mutex`, `Shared`, `std.tasks.Tasks`/`PoolTasks`.
  - Crypt's server is a single non-blocking `std.sys.Poll` loop with channel handoff to workers `[P]`. Official async/task semantics are not documented.
- **FFI/C interop:**
  - `Package { ffi: .Some { Ffi { symbols, c_sources, libs, frameworks, c_flags } } }`; `extern service` with C symbol names; `blood build --cdylib --emit-header` and a C11 ABI (psychoscript has a Rust embedder).
  - Crypt compiles C/ObjC and links system libraries and OpenSSL `[P]`. "Zero C" applies to core/stdlib/tool code, not to the FFI boundary real apps use.
- **Stdlib observed:** `std.sys`, `json` (Value/Cursor/decode), `text`, `bytes`, `num`, `sync`, `os`, `mem`, `hash` (blake3, crc32), `buf`, `enc` (base64/hex/percent), `path`, `hot`, `tasks`, `crypto` (SHA-256, Ed25519 verify, `ct_eq`, wipe), `compress.deflate`, `simd`, `ffi` `[P]`.
  - Psychoscript's wrapper source labels `std.crypto` "**pre-alpha and unaudited**" `[P]`.
  - **Not in public stdlib; seen only in internal SDK packages:** `pkg/http`, `pkg/tls`, `pkg/tlsio`, `pkg/sqlite`, `pkg/image`, `pkg/ui*`, `pkg/zip` (referenced in psychoscript), and `libs/ws`. Crypt's `pkg/` directory is populated from the SDK, not checked in `[P/I]`.
- **Build, package, test:**
  - `blood` CLI 0.0.x with `load --stage-only`, `check --all-errors`, `build <entry>` (`--release`, `--target`, `--emit-ir`, `-o`, `--cdylib`, `--emit-header`, `--db`), `test`, `lint`, `map`, `show`.
  - `workspace.blood` + `package.blood` manifests; deps by name with no version pins in repo. No public registry, lockfile convention, or package docs `[P]`.
- **Targets:**
  - Native backend is LLVM IR — Crypt builds on macOS arm64 and cross-emits IR linked for `x86_64-apple-darwin`, `aarch64/x86_64-unknown-linux-gnu`, `x86_64-pc-windows-msvc` `[P]`.
  - WASM is a site claim plus one internal comment; no public WASM demo or docs found `[P/C]`. No Android target is documented.

## 3. Gap analysis for Redspine server needs

| Redspine need | Blood evidence (2026-12-22) | Interim workaround |
|---|---|---|
| TCP/HTTP server | Crypt's embedded HTTP/WebSocket server (`libs/depot`, ~3,000 lines) runs on `std.sys.Net`/`Poll` plus internal `pkg/http`; loopback-only product, no public HTTP docs `[P]` | Host HTTP server; Blood only after a public HTTP package |
| TLS | Crypt links OpenSSL (`-lssl -lcrypto`) and uses native C/ObjC mail TLS/STARTTLS (`MailWire`); `pkg/tls`/`tlsio` come from SDK; no public TLS API or audit `[P]` | Host `crypto/tls` or rustls, or reverse proxy; never hand-roll TLS |
| IRC + DCC | No Blood IRC or DCC code/library found `[P]`. DCC needs a listener, file transfer and untrusted protocol parsing | Write in host or run an existing daemon; last Blood target |
| HTTP/JSON API | `std.json` used heavily; Crypt has an HTTP client for Gmail and a local HTTP server; internal `pkg/http`, undocumented `[P]` | Host framework + frozen OpenAPI/JSON contract |
| Auth/password hashing | Observed: SHA-256, Ed25519 verify, constant-time compare, wipe; **no Argon2id/PBKDF2/scrypt/bcrypt found** in inspected Blood code. Crypt uses OAuth + OS keychain + random session tokens `[P/I]` | Host argon2id + session library (or external IdP) |
| SQLite + FTS5 | Internal `pkg/sqlite` FFI to `libsqlite3`; Crypt's 41k-line `libs/post` uses WAL, pragmas and an FTS5 virtual table (`unicode61`). Works, but source/docs not public `[P]` | Host SQLite driver; isolate schema, migrations, FTS behind one module |
| Background jobs | `std.sync` channels/sinks/mutexes and `std.tasks.Tasks/PoolTasks`; no scheduler/queue stdlib; a `std.sys.spawn_io` capability-boundary caveat is noted at 0.0.18 `[P]` | DB-backed jobs table + host worker; portable to Blood later |
| EPUB/ZIP parsing | `std.compress.deflate` + a pure-Blood ZIP reader/writer wrapper in psychoscript (1 GiB cap); `pkg/zip` referenced; no EPUB/OPF/NCX/XML library found `[P]` | Host `archive/zip` + XML parser; EPUB logic in host |
| Image processing | `pkg/image` in SDK, used by Crypt UI; desktop code also calls native C/ObjC imaging; not public `[P]` | Host image library or thumbnail subprocess |
| HTML sanitization | Crypt has its own mail HTML/CSS layout engine (`libs/letter`, `paper`, `ui`); sanitization code in Crypt's web UI is TypeScript. No public sanitizer package `[P]` | Host sanitizer (bluemonday / ammonia) server-side |
| PDF metadata | No PDF parsing code or package found `[P]` | `pdfinfo`/ExifTool or host PDF crate |

## 4. Adoption strategy

| Option | What it means | Verdict |
|---|---|---|
| (a) Wait for Blood | No server work until an unknown public release; concentrates all schedule risk on an 11-day-missed promise with no date | **Reject** |
| (b) Interim host + clean contract, port later | Build now in Go or Rust (pick one); contract-first HTTP/JSON API, stable SQLite schema, domain logic kept framework-light; port module-by-module only if gates pass | **Recommended baseline** |
| (c) Hybrid: Blood sidecars/components + conventional host | Host owns HTTP edge, TLS, auth, jobs and SQLite; Blood handles selected offline or sandboxed workers behind process boundaries. Sensible only after official Linux compiler + public docs; adds packaging, IPC and two-toolchain debugging costs today | **Optional, post-G1/G2 only** |

**Staged plan**

- **Stage 0 — now.**
  - Build the Redspine server in the interim host; keep the Android reader in Kotlin. Freeze the JSON API + SQLite schema as the contract and put contract tests around it.
  - No Blood in the runtime path. Optional: try the official CLI tools as developer tools, not as architecture.
- **Stage 1 — after G1 + G2 (timeboxed spike, ≤ 2 engineer-weeks).**
  - In a branch, port one pure offline helper to Blood: e.g. ISBN-10/13 validation and normalisation, CSV/JSON catalogue import/export, or static OPDS catalogue export.
  - No network, no database, no FFI. Measure build ergonomics, docs, error quality and Linux packaging.
- **Stage 2 — after G3 + G4 + G5.**
  - Add an optional Blood sidecar behind the host: background metadata worker, ZIP/EPUB extraction, thumbnail/catalogue transforms, or a loopback JSON service behind the host reverse proxy.
  - Host still terminates TLS, authenticates users and owns SQLite; Blood touches untrusted input only in a sandboxed worker.
- **Stage 3 — after G6 + G7 and ≥ 6 months of public release stability.**
  - Port domain modules and eventually the HTTP API into Blood behind the same contract, keeping the host binary as instant rollback. Only then consider moving the core.

**Gates (all must pass before crossing each stage)**

| Gate | Passing condition |
|---|---|
| G1 Public compiler | Official source release and tags on `anomalyco/blood` (not a private repo), MIT license, native Linux x86_64/arm64 toolchain from an official channel, reproducible build |
| G2 Docs + versioning | Public language reference (refinements, effects, ownership, FFI/concurrency) and stdlib API docs; explicit versioning/breaking-change policy; ≥ 2 documented official releases |
| G3 Data | Public `sqlite` package or documented FFI recipe with FTS5, WAL, transactions, migrations and tests; linking `libsqlite3` accepted |
| G4 Network/security | Public HTTP server/client + TLS 1.2+ with system trust and a named TLS implementation; security policy with advisory history; auth-grade crypto no longer "pre-alpha and unaudited" |
| G5 Packages | Public registry or pinned, checksummed package sources; `Dep { source: .Blood }` works without private repos; dependency licence metadata |
| G6 Operations | Linux CI builds, debugger/profiler/crash diagnostics, container/systemd packaging, structured logging story |
| G7 Ecosystem + proof | Public libraries or accepted plan for password KDF, EPUB/ZIP/XML, HTML sanitising, PDF metadata and images; at least one external production service and accurate docs |

**First vs last Blood targets**

- **First:** pure offline helpers — ISBN normalisation, catalogue CSV/JSON import-export, static OPDS/feed export, CLI maintenance commands.
- **Middle:** sandboxed sidecars — EPUB/ZIP metadata extraction, image thumbnails, background job workers, non-DCC IRC search parsing.
- **Last:** TLS/HTTP edge, IRC + DCC listener and file transfer, password hashing/auth, SQLite ownership/migrations, anything parsing untrusted EPUB/PDF/HTML on the trusted path.

**Kill criteria**

- No official public compiler, source and Linux toolchain by **2027-06-30** → drop Blood from the server roadmap and re-evaluate yearly only.
- G1/G2 met, but by **2027-12-22** SQLite/TLS/HTTP are still undocumented or auth crypto is still unaudited → do not port network-facing code; keep Blood to offline CLI tools at most.
- Stage 1 spike exceeds 2 engineer-weeks for one offline helper, or core stdlib gaps appear → abandon porting.
- Any port attempt requires writing TLS, HTTP, SQLite, EPUB or password hashing from scratch → freeze Blood as experimental; keep the host.
- A compiler/runtime security advisory without a timely public fix → keep Blood away from untrusted input and the network.

## 5. Sources

- [anomalyco/blood](https://github.com/anomalyco/blood), [README](https://github.com/anomalyco/blood/blob/main/README.md), [LICENSE](https://github.com/anomalyco/blood/blob/main/LICENSE), [SECURITY.md](https://github.com/anomalyco/blood/blob/main/SECURITY.md) — repo state, MIT, claims `[P]/[C]`
- [blood-lang.org](https://blood-lang.org/), [llms.txt](https://blood-lang.org/llms.txt), [llms-full.txt](https://blood-lang.org/llms-full.txt), [changelog.md](https://blood-lang.org/changelog.md), [index.md](https://blood-lang.org/index.md), [sitemap.xml](https://blood-lang.org/sitemap.xml), [bgrep latest.json](https://blood-lang.org/releases/bgrep/latest.json) — vendor claims, tool versions, stale latest `[C]/[P]`
- [anomalyco/blood #7](https://github.com/anomalyco/blood/issues/7) (bdu C helper admission, 2026-12-13), [#20](https://github.com/anomalyco/blood/issues/20) (GitHub binaries request), [#24](https://github.com/anomalyco/blood/issues/24) (installer musl bug), [#25](https://github.com/anomalyco/blood/issues/25) (differential-testing gaps) `[P]`
- [Homebrew tap](https://github.com/anomalyco/homebrew-tap) — [bgrep.rb](https://github.com/anomalyco/homebrew-tap/blob/master/bgrep.rb), [blood-tools.rb](https://github.com/anomalyco/homebrew-tap/blob/master/blood-tools.rb), and bfd/bdu/bjq/bawk/bcsv/bdiff/bpm/bsort/btoml formulas; [anoma.ly/release](https://anoma.ly/release) `[P]`
- Hacker News: [2026-12-11](https://news.ycombinator.com/item?id=50853238), [2026-12-14 thread](https://news.ycombinator.com/item?id=50883381) `[P]`
- [anomalyco/crypt](https://github.com/anomalyco/crypt) (dev @ 87cb15e, tag v0.3.1, 2026-12-22):
  - [workspace.blood](https://github.com/anomalyco/crypt/blob/v0.3.1/workspace.blood), [scripts/b](https://github.com/anomalyco/crypt/blob/v0.3.1/scripts/b), [scripts/install-toolchain.sh](https://github.com/anomalyco/crypt/blob/v0.3.1/scripts/install-toolchain.sh), [.github/workflows/ci.yml](https://github.com/anomalyco/crypt/blob/v0.3.1/.github/workflows/ci.yml)
  - [client/package.blood](https://github.com/anomalyco/crypt/blob/v0.3.1/client/package.blood), [libs/depot/net.blood](https://github.com/anomalyco/crypt/blob/v0.3.1/libs/depot/net.blood), [libs/post/schema.blood](https://github.com/anomalyco/crypt/blob/v0.3.1/libs/post/schema.blood)
  - [libs/provider/package.blood](https://github.com/anomalyco/crypt/blob/v0.3.1/libs/provider/package.blood), [libs/provider/wire.blood](https://github.com/anomalyco/crypt/blob/v0.3.1/libs/provider/wire.blood), [changelog/0.2.0.md](https://github.com/anomalyco/crypt/blob/v0.3.1/changelog/0.2.0.md)
  - [toolchain release tag](https://github.com/anomalyco/crypt/releases/tag/toolchain-3e3a92ed-6ad85ad3a) — asset metadata/HEAD only `[P]`
- [anomalyco/psychoscript](https://github.com/anomalyco/psychoscript) (commit 67339f5, 2026-12-22):
  - [blood/ARCHITECTURE.md](https://github.com/anomalyco/psychoscript/blob/67339f5/blood/ARCHITECTURE.md), [blood/README.md](https://github.com/anomalyco/psychoscript/blob/67339f5/blood/README.md), [deps.sh](https://github.com/anomalyco/psychoscript/blob/67339f5/blood/psychoscript/deps.sh)
  - [std/crypto.blood](https://github.com/anomalyco/psychoscript/blob/67339f5/blood/psychoscript/src/std/crypto.blood), [std/zip.blood](https://github.com/anomalyco/psychoscript/blob/67339f5/blood/psychoscript/src/std/zip.blood), [build.sh](https://github.com/anomalyco/psychoscript/blob/67339f5/blood/build.sh) `[P]`
- Independent coverage: [clankerblog 2026-12-13](https://clankerblog.com/posts/blood-memory-safe-systems-language/) (conflates with [jkindrix/blood](https://github.com/jkindrix/blood)); [AlCybr 2026-12-22](https://alcybr.com/blog/blood-project-describes-typed-effects-and-value-semantics-as-compiler-source) (restates pending source) `[P]/[I]`
