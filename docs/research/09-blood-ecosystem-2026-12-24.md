# 09 — Blood ecosystem update (2026-12-24)

**Investigated:** 2026-12-24 (~morning UTC), one day after note 08.  
**Scope:** new Blood releases, GitHub activity since the 2026-12-23 morning survey, and the most relevant new projects for Redspine.  
**Tags:** `[V]` checked locally during this survey (`blood check`/`blood test`, or API release data) · `[C]` repo/README claim not independently re-run · `[I]` recommendation.  
**Baseline:** [note 08](08-blood-community-ecosystem.md) (v0.0.19, 48 topic-tagged repos, stars 4,961, 732 commits on dev after the tag).

---

## 1. Bottom line

- **Two new Blood releases in one day: v0.0.20 and v0.0.21.** v0.0.21 is the substantial one for Redspine: it includes Android image/canvas/stroke rendering, wrapped/overwide text fixes, drag/focus fixes, Android hostile std fixes, HTTP client fixes, bsqlite/json improvements, and several fixes to issues we flagged in note 08.
- **The ecosystem grew explosively again:** `topic:blood-lang` went **48 → 174 repos**, with **113 repos created since yesterday's snapshot**; the main awesome-list went **85 → 119 entries**; Blood Bank now indexes **511 install/type-checked packages** checked on Blood 0.0.19.
- **A new pure-Blood browser/style/layout stack appeared overnight** from `adonm`: throwaway dependency-free, Apache-2.0, `caps: []` ports of WHATWG HTML5, CSS3/Cascade L5, a CSS layout engine, BM25 search, WOFF1/2 and font rasterization. I ran their local tests on Blood 0.0.19: **156/156 passed** (HTML 35, CSS 53, layout 57, BM25 11). This is now the strongest donor candidate for Redspine's G-XHTML/G-TEXT-LAYOUT/G-FTS-RANK gaps, subject to EPUB corpus/fuzz validation.
- **Another new family from `andcross-studio` (CC0):** a line-breaking typesetter (`blood-note`), an offline-first app data store that lets screens read synchronously while a worker fetches/saves/prepares (`blood-bank`), and list/virtualization/screen-reader behaviour (`man-ui`). All target Blood 0.0.20 and are days old; useful patterns for the Android reader/accessibility/offline work.
- **Existing donors improved:** `blood-pdf` released **v0.1.0** (tagged PDF/PDF-UA-1/signing, minified JS, fixes), `markitdown-blood` moved to **`pcstyleorg/bloody-markitdown`** and moved to 0.3.0 speed work, `bloodmark` added a playground/editor/templates, `bloodgraph` added a shared `Store` and effect-claim semantics.
- **Blood Bank found concrete packaging issues in our own repo:** `redspine_web` works, but `redspine_android_core` fails to load because it publishes `spike_reader.dom` under package `redspine_android_core`; `redspine_sync_store` fails because `spike_sync.main` needs `.Stdio` without grant; `redspine_android` cannot install externally because its core dependency uses a path instead of a locked name. These are fixable and worth fixing before publishing.

---

## 2. Blood releases

Snapshot via GitHub API: repo **7,212 stars / 216 forks / 1,393 open issues+PRs**, pushed 2026-12-23T23:01Z. `dev` is ~**1,238 commits ahead of v0.0.19**; **59 commits ahead of v0.0.21** at check time. No v0.0.22 yet.

| Release | Published | Key points |
|---|---|---|
| **v0.0.20** | 2026-12-23T16:02Z | Targeted patch: memory-safety fixes in the ownership checker; tighter method-call/`@derive` resolution so private/unimported traits do not intercept; `sql.sqlite.Memory` now requires `std.sys.Clock`; local store cache format changed (rebuilds automatically); passing `view Vec<T>`/`view Bytes` directly to generic slots required `.view_of()` (scheduled restored in 0.0.21); returning part of a `str` selected by `??`/`if`/`match` refused. |
| **v0.0.21** | 2026-12-23T22:05Z | **Windows x86-64 archives added** (experimental, built in public CI), all v0.0.20 fixes, compiler/toolchain fixes, bsqlite FTS5 bulk insert/index-seek speedups, pkg/http/tls/quic/git/pg/redis hardening, UI Linux/Windows fixes, lz4 external dictionaries. Breaking: `std.sync.Mutex.with_try` removed (use `with`/`try_with`); `std.meta.value_stack` removed; `std.meta.derive_dispatch` now `fails { std.meta.Refused }`; `LiveHostTextProbe` → `HostTextProbe.Live`; low-level API removals incl. `http.uring.TAG_SHIFT`, `gzip_compress_with_scratch_into`, `ExtHeader`, `Reader.read_ext_header`. |

**Dev after v0.0.21 (not in a release yet):** `pkg/lua` sandboxed Lua 5.1 interpreter (#2784); concurrent `blood test` in one package now retries/serializes instead of cancelling (#665, fixes #467); Android fonts loaded from APK assets on first use (#3084); Android native editor/keyboard-inset/a11y follow-up work; replacement swapchain sizing #3071. **Caution:** dev reverted #2925 (screen-reader View host) and #2898 (swapchain resize) together with dependent Android changes in #3056 hours after v0.0.21 was tagged; do not assume v0.0.21's Android a11y/editor path is stable.

### 2.1 Issues from note 08 now closed (mostly in v0.0.21)

- **Fixed in v0.0.21 (verified closed):** #1732 `sql.sqlite.Open` busy deadline; #1733 disk-full error reporting; #1758 test stack/overflow diagnostics; #1665 `pkg/image` wasm link; #1692/#1693 HTTP client Akamai/status>599 handling; #1635 / #1697 / #1725 Android wrapped text, drag/focus and wide-run fixes; #328 Android images/strokes/triangles/icons in Vulkan; #1748 bsqlite trigger checks reading other rows; also #825/#358/#820/#824/#840 Android keyboard/Back/keys/clipping/cdylib exports; #2603 Android timed waits/SIGPIPE; #2843 ellipsize; #2844 layout before present; #2846 JNI fields/arrays; #2949 system-bar contrast.
- **Fixed on dev after v0.0.21:** #467 concurrent `blood test` cancellation (#665).
- **Still open/relevant:** #960 handler trap exits server; #1740 unary minus literal binding; #1759 scaled JPEG decode; #1633 Android scroll momentum; #754 Android screen-reader support (attempt #2925 shipped in v0.0.21, then reverted on dev); #1355/#1356 mobile camera/barcode and secure-store/notifications/clipboard/haptics were closed as superseded by **#2510/#2511 (open, patches included in issue body)**; #524 std HTML entity decoding; #804 FTS5 UNINDEXED/bm25 ordering; #1739/#1565/#1646 bsqlite SQL limits; #314/#574/#588 HTTP edge limits/static serving; #1547 no build-time file embedding; #689 Android staticlib; #335 Android x86-64 target.

### 2.2 Upgrade note for Redspine `[I]`
- Moving from v0.0.19 to v0.0.21 directly resolves many Redspine-recorded Android/server issues (#1732, #1733, #328, #1635/#1697/#1725, #1692/#1693, #1665, plus IME/Back from note 08).
- Before tagging: bump `.blood-version`, package locks, vendored `pkg/ui/android` host copy, and check the v0.0.20/v0.0.21 breaking list. A grep of Redspine code found **no uses** of `with_try`, `value_stack`, `derive_dispatch`, `LiveHostTextProbe`, or the removed low-level APIs; `sql.sqlite.Memory` is used in server tests which already provide `std.sys.Clock.Live`. Expect small compiler fixes, then rerun `blood check/test`, live server tests and both Android runtime suites.
- Decide whether to pin v0.0.21 (stable tag, includes Android #328 and text fixes) or wait for v0.0.22 if the #3056 Android revert matters to our host; either way, test Android rendering/IME/a11y on the emulator before claiming parity. If we need APK font loading (#3084) or #467 test concurrency, those are dev-only until the next tag.

---

## 3. New ecosystem wave (since 2026-12-23 morning)

Metrics: `topic:blood-lang` **48 → 174**, **113 new repos** since the snapshot; `topic:blood` new total 115; `"blood-lang" in:readme` new 30; `awesome-blood` entries **85 → 119**; Blood Bank indexed **511 packages** (checked 2026-12-23T16:14Z on Blood 0.0.19).

### 3.1 Highest relevance to Redspine — new pure-Blood parser/layout/search stack (`adonm`, Apache-2.0)
All are `caps: []`, zero FFI, zero unsafe per manifests/READMEs; all target Blood 0.0.19.

| Project | What it is | Local verification / caveat |
|---|---|---|
| [adonm/blood-html](https://github.com/adonm/blood-html) v0.3.0 | WHATWG HTML5 tokenizer + tree builder + flat DOM arena (7,345 lines); insertion modes, adoption agency, foreign SVG/MathML, templates/Declarative Shadow DOM, entities, selectors, serialization, visible-text helpers; claims 148/148 html5lib conformance. | `[V]` `blood pkg fetch` + `blood test` on v0.0.19 → **35/35 tests passed**. External html5lib/WPT fixtures not re-run here `[C]`. Direct donor for **G-XHTML**. |
| [adonm/blood-css](https://github.com/adonm/blood-css) v0.3.0 | CSS3/Cascade L5 parser, Selectors L4 matcher, Bloom-filtered `RuleIndex`/style resolution (18.5k lines); nesting, `@layer`, `@container`, variables/calc/color4; claims 227/227 WPT CSS. | `[V]` **53/53 tests passed** on v0.0.19. Deps: html v0.3.0 (tag), color/motion from .Blood. |
| [adonm/blood-layout](https://github.com/adonm/blood-layout) v0.4.1 | CSS Block/IFC/Flexbox/Grid/Table/Float/Positioned layout over blood-html + blood-css (17.1k lines), `DisplayDoc`/line boxes/text runs/link hit boxes/images, Taffy-style cache, pixel-grid rounding, CSSOM geometry helpers. | `[V]` **57/57 tests passed** on v0.0.19. Manifest pins html v0.2.0 / css v0.2.1 (check before adopting; may still compile against current tags). Candidate engine for EPUB/reader flow layout; Redspine still owns canonical range mapping. |
| [adonm/blood-bm25](https://github.com/adonm/blood-bm25) v0.1.0 | Pure Okapi BM25 index with Roaring bitmap postings, AND/OR/±, phrase/slop, prefix/fuzzy, Zstd portable segments (1.8k lines); claims deterministic tie-breaks and corrupt-input bounds. | `[V]` **11/11 tests passed** on v0.0.19. Candidate for **G-FTS-RANK** replacement/donor; compare golden ranking + 5k/10k bench against our FTS5 candidates + Blood ranker. |
| [adonm/blood-woff](https://github.com/adonm/blood-woff) v0.1.0 + [adonm/blood-font-raster](https://github.com/adonm/blood-font-raster) v0.1.0 | WOFF1/WOFF2 → SFNT decoder; analytic AA Bézier glyph rasterizer, glyph/shaped-run caches, CSS `FaceSet`, over `fibrin` shaper (external Tangled Git dependency) — 11.5k lines total. | `[C]` not tested here (needs Tangled Git dep + brotli). Potential donor for EPUB embedded fonts and our own reader rasterizer; evaluate dependency/supply-chain cost. |
| [adonm/blood-url](https://github.com/adonm/blood-url), `blood-inet`, `blood-qr`, `blood-xlsx`, `blood-hnsw`, `blood-s3fifo`, `blood-aws`, `blood-js`, etc. | A whole suite of pure-Blood libraries by the same author (see awesome list); QR encoder could be relevant to G-BARCODE (encode only, not camera decode). | `[C]` each README claims standards/conformance; use only after local tests. |

### 3.2 Other new projects worth tracking

| Project | What it is | Relevance / caveat |
|---|---|---|
| [andcross-studio/blood-note](https://github.com/andcross-studio/blood-note) v0.0.2 | Tiny pure-Blood typesetter (1,246 lines): styled text + width → lines + byte-offset fragments and positions; hanging indent/right alignment; no I/O. **CC0-1.0**. | Targets Blood 0.0.20; days old. Good design/reference or test oracle for reader line breaking/positions; license allows reuse. |
| [andcross-studio/blood-bank](https://github.com/andcross-studio/blood-bank) | App data store (3,900 lines): screens read synchronously (Here/Old/Not) while a background thread fetches, caches, prepares next screens and saves; offline/persistent example. **CC0-1.0**. | Targets Blood 0.0.20; early. Pattern donor for Reader offline library/reading state and background sync; not the same as our sync-store. |
| [andcross-studio/man-ui](https://github.com/andcross-studio/man-ui) v0.0.1 | Behaviour for long lists (windowed 10k rows, stable IDs under movement), motion, notices and stops/screen-reader semantics; doesn't draw. **CC0-1.0**. | Useful model for Android catalog/TOC/reader lists and G-ANDROID-A11Y behaviour; targets 0.0.20. |
| [andcross-studio/dialysis](https://github.com/andcross-studio/dialysis), /angiogram | Architecture linter for Blood; small UI renderer (boxes/lines/pictures/text, C/Obj-C/WGSL). | Ecosystem/tooling; early. |
| [six-tech/BTaffy](https://github.com/six-tech/BTaffy) | Complete pure-Blood port of Taffy v0.17.0 CSS layout (33.6k lines, 343 tests, `caps: []`, CI badge); **no LICENSE file currently** — cannot vendor until licensed. | Alternative to adonm layout; check license before use. |
| [six-tech/BReactive](https://github.com/six-tech/BReactive) | Pure-Blood port of dXn.Reactive (56k lines): signals, computed, commands, dynamic collections; dual Apache/MIT; 0.1.0. | Candidate for web/Android reactive state; large, evaluate later. Six-tech also published `Bi18n`, `BIntl`, `BSignalR`, `BJs`, `BAdk`, `BloodyRelease`. |
| [pabloprx/bloodborm](https://github.com/pabloprx/bloodborm) | MIT SQLite schema-migration tool/ORM (1.2k lines), structs → `ALTER` plans; never emits DROP/RENAME, plan stops on lossy changes; CI fuzz compares against real `sqlite3` (3,000 cases/platform). Targets Blood 0.0.20. | Experimental; useful reference for future server migrations/backup safety, but our migration runner already exists. |
| [rvcas/spatter](https://github.com/rvcas/spatter) | Drizzle-like type-safe SQL query builder/schema toolkit, Postgres first with dialect traits (MIT). | Not needed for bsqlite unless we later add pg; watch for SQLite dialect. |
| [consolelabs/bloodbank](https://github.com/consolelabs/bloodbank) | Package directory/checker: installs candidate packages in new projects and type-checks them; publishes index + site + CLI (MIT). | Ecosystem health tool; **our packages are listed**: `redspine_web` works; `redspine_android_core` load fails (`spike_reader.dom` namespace mismatch); `redspine_sync_store` check fails (`spike_sync.main` needs `.Stdio` not granted); `redspine_android` no-install (path dep not locked name). Fixing these makes Redspine externally installable and improves CI confidence. |
| [ryuzcorp/blade](https://github.com/ryuzcorp/blade) | Apache-2.0 Durable Objects runtime in Blood (8.8k lines) using PsychoScript JS interpreter + bwrap/prlimit jail; proof of concept, audited? no. | Ecosystem proof point; sandboxing pattern (bwrap/prlimit) interesting for untrusted ingest workers, but not a dependency. |
| [orhun/batatui](https://github.com/orhun/batatui) | MIT experimental Ratatui port in Blood (6.7k lines): widgets, 32 demo apps, examples/gifs; Blood 0.0.19. | Good TUI donor if we want a terminal admin/client; not core v1. |
| [jamesward/blood-html](https://github.com/jamesward/blood-html) | MIT lightweight HTML-as-text helper (`text()`, character references, tags; checked against jsoup). | Simpler alternative/complement to adonm's WHATWG parser when only text/entities are needed (e.g., metadata scraping). |
| Other notables | `AndreaGriffiths11/blood-mcp` (MCP server), `fahrradflucht/bopenapi` (typed HTTP clients from OpenAPI), `michidk/clot` (std.cli env/config extras), `infinitytmbots/mongo.blood` + `tedin7/blood-mongo` (Mongo drivers), `maria-rcks/*` coreutils/kernel/shell tools, `tryalan-ai/bpip` (pip rewrite), `six-tech/BloodyRelease` (release automation), `neiii/awesome-blood` now 119 entries, `hashgraph-online/awesome-blood`. | Broad proof of Blood's overnight ecosystem; most are not Redspine needs yet. |

### 3.3 Existing projects updated since note 08
- **`luisfelipeluis49/blood-pdf` v0.1.0:** tagged release; added tagged PDF / PDF/UA-1 + signing together, checkbox rendering, gradient fixes, docs/measurements, minified JS (~22.7 KB smaller), Node 20 test fix; ~20 commits in the day. Still the print-HTML/CSS donor; new PDF/UA features are beyond Redspine v1 but show active maintenance.
- **`pc-style/markitdown-blood` → `pcstyleorg/bloody-markitdown`** (repos API redirect; pushed 22:55Z): README now mentions 0.3.0 speed work and a set of performance/docx/html/media commits. Our local HTML parser test used the pre-move checkout; point future references at the new repo.
- **`farhanmansurii/bloodmark`:** 3 commits adding paragraph-mark logo, README features/setup, playground/editor/templates/new page elements.
- **`oieduardorabelo/bloodgraph`:** 17 commits adding shared `Store`, effect-claim/check-before-repeat semantics, package usability outside repo, review fixes, more crash tests.
- **`reality-tunnel/mcp-blood-sdk`:** two small fixes (in-flight message handling, install docs).
- **`puppetto/period`:** landing page benchmarks/SEO commit; no code change.
- **`JakubSokolowski/sanguine`:** ~20 commits (CI workflow, performance milestones, Multi-Raft sharded metadata, 3-node deadlock fixes, Savescum oracles) — the same-name S3 project remains active; Redspine has now chosen its name.
- **`slb350/sanguine`:** 7 commits (MCP/extension features, trust gate, review fixes) — still another unrelated "sanguine".
- **`neiii/awesome-blood`:** 17 commits; +34 entries including adonm's 19-package pure-Blood suite, BLADE, Batatui, btree, bctx, homelab-services, mongo/bson/humanize/parla/uuid/bpe/hnsw/blood-repl.
- **No new commits:** Eric Fode's oauth/passkey/workers/views, PDFium macOS editor, plasma, blood-adb-client, blood-transfusion, blood-clot, blood-galley.

---

## 4. What this means for Redspine `[I]`

1. **Upgrade path:** evaluate v0.0.21 now; it fixes many issues we documented. Add a migration checklist for the v0.0.20/21 breaking changes (no affected usages found in current Blood code except test clock availability). If we need #467 test concurrency or #3084 Android font loading, either cherry-pick or pin a dev commit with a rollback plan; wait for a stable release if the #3056 Android revert touches our host. Update vendored `pkg/ui/android` from the chosen Blood revision and rerun both Android suites.
2. **G-XHTML / G-TEXT-LAYOUT:** prototype against `adonm/blood-html` + `blood-css` + `blood-layout` (Apache-2.0, local tests green). Keep Redspine's EPUB corpus/range model as acceptance gate and test malformed/hostile inputs; compare with `blood-pdf` and `andcross-studio/blood-note` (for line boxes/fragments) and `bloodmark`/fibrin for fonts. Do not blindly vendor `BTaffy` until it has a license.
3. **G-FTS-RANK:** benchmark `adonm/blood-bm25` against current `spikes/d1-store/src/search.blood` golden fixtures and 5k/10k corpus; decide whether to adopt its index/segment codec or port phrase/prefix/fuzzy ideas into our ranking.
4. **Packaging/CI/Blood Bank:** fix the three install/check failures Blood Bank found (namespace of `packages/android/core/dom.blood` et al. to `redspine_android_core.*`; grant/needs `.Stdio` for `spike_sync.main` or split it out of the library source; make `packages/android` depend on a locked package name rather than a path when installed externally). Add a CI smoke that installs each published package path into a temp project, mirroring Blood Bank, so the repo stays discoverable and installable.
5. **Android/mobile gaps:** upstream #2510/#2511 contain verified patches for camera/QR and secure storage/biometrics/notifications/clipboard/haptics, but are still open; #754 a11y shipped then reverted on dev. Keep our bridge plan; borrow behaviour ideas from `andcross-studio/man-ui` (CC0) for windowed lists/scroll/accessibility and `blood-bank` for offline screen/background data patterns.
6. **Housekeeping:** update references from `pc-style/markitdown-blood` to `pcstyleorg/bloody-markitdown`; add `blood-pdf` v0.1.0 and the adonm stack to the donor shortlist; consider `pabloprx/bloodborm`'s fuzz-against-sqlite3 test pattern for our migration tests; track the awesome-list growth.

---

## 5. Sources checked (2026-12-24)
- GitHub releases/tags/commits/compare for `anomalyco/blood`: `v0.0.19`, `v0.0.20`, `v0.0.21`, `dev`; release bodies/UPGRADE; issue states and PRs #3056, #2925, #2920, #2510, #2511, #1725, #1697, #2679, #3084 etc.
- GitHub Search (authenticated): topic:blood-lang (174 total; 113 created since 2026-12-23T09:00Z), topic:blood new (115), readme blood-lang new (30), topic_pushed updates; repo metadata/commits for 19 existing Blood projects and 17 new repos cloned into `/tmp/opencode/blood-social2/repos`.
- Local runs (Blood 0.0.19 binary): `adonm/blood-html` 35/35, `adonm/blood-css` 53/53, `adonm/blood-layout` 57/57, `adonm/blood-bm25` 11/11 tests passed after `blood pkg fetch`.
- Blood Bank index `https://bloodbank.console.so/index.json` (511 packages, checked 2026-12-23T16:14Z, Redspine entries).
- `neiii/awesome-blood` `projects.json` diff (85 → 119 entries).
