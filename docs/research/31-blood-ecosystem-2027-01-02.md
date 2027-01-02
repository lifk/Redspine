# 31 — Blood ecosystem update 2027-01-02

**Date:** 2027-01-02  
**Scope:** daily Redspine check: latest Blood release/tag vs `.blood-version`, upcoming release changes on `dev`, community/ecosystem movement since [note 28](28-blood-ecosystem-2027-01-01.md), [note 29](29-blood-0.0.30-opportunities-2027-01-01.md) and [note 30](30-external-source-tags-search-2027-01-01.md), and new/updated projects relevant to parser/layout/BM25, reader, UI, Android, server and packaging.  
**Tags:** `[V]` locally verified/read here, `[C]` upstream/API claim not independently re-run, `[I]` recommendation.  
**Baseline:** Redspine pinned to **Blood v0.0.30** (`.blood-version`, `workspace.blood`; local compiler `blood 0.0.30 (#b47e811c, store vintage #0a10e4f8)`; upgraded 2027-01-01, M69). Latest tagged compiler release is still **v0.0.30**.

---

## 1. Bottom line

- **No new Blood compiler release/tag since v0.0.30** (2027-01-01T02:42:17Z, tag `c28f0905`); Redspine's pin is current `[V]`. **The next release is preparing as `v2027.1.1` (CalVer `YYYY.M.N`)** on `dev`: compare `v0.0.30...dev` is now **1,111 commits ahead / 20 on tag side**, and commit `2235a1669753` (`release: prepare v2027.1.1 (#15021)`, 2027-01-02T00:28:31Z) adds `releases/pending/v2027.1.1.md` plus a large `to-2027.1.1` migration bundle `[C]`. It is **not tagged yet** — stay on v0.0.30 until the release is published, then plan a breaking upgrade `[I]`.
- **Pending v2027.1.1 highlights** `[C]`: CalVer version scheme; **`pkg/http` split into pure capability-free contract plus `http.client`, `http.server`, `http.files`**; `http.App` replaced by pure `http.Routes<R>` and closure-based serving; **`Package.batches` removed** (canonical tests inferred) and **`Workspace.default` removed**; typed `catch` arms; `@derive(http.Api)` emits `router()`/`answer()`/`Loopback`; flat request guards, streaming uploads, IPv6 `SocketAddr`, SSE limits; FFI symbol-name defaults/`Link.exports`/`Link.public_include_dirs`; seven new first-party packages (`s3`, `s3.transfer`, `jsonschema`, `jsonschema.gen`, `jwt.http`, `ipc`, `humanize`). Redspine will need `blood rewrite --to 2027.1.1` (includes a `drop-batches` pass) and HTTP/manifest edits when it lands.
- **Official Blood apps began publishing tagged releases** on 2027-01-01/02 (e.g. `bwc-v0.1.0`, `btoml-v0.2.1`, `bsort-v0.1.2`, `bsed-v0.1.0`, `bpm-v0.1.4`, `bmd-v0.1.0`, `blood-tools-v0.3.0`, `blood-sd-v0.1.0`, `blood-loc-v0.1.0`, `bjq-v0.1.3`, `bgrep-v0.1.10`, `bfzf-v0.1.0`) — separate from compiler versioning; packaging/distribution signal `[C]`.
- **Blood Bank (2027-01-02T02:03:17Z) is on Blood 0.0.30 with 1,819 packages** (1,258 works / 307 fails / 254 no-install; note 29's 0.0.29 snapshot was 1,785: 1,212 / 327 / 246) `[V]`. **`lifk/Redspine` is still absent** (0 entries in a fourth/consecutive snapshot; repo public and pushed 2027-01-02T00:01:31Z before the index check) — persistent Bank discovery/index omission, investigate with maintainers `[I]`.
- **Awesome Blood Verified** updated 2027-01-02T02:46:55Z on Blood 0.0.30: **293 results** (151 pass / 96 fail / 39 infra-error / 7 skip; note 29 had 291: 149/96/39/7), still no Redspine entries `[V]`. `neiii/awesome-blood` stays **219 entries** (`projects.json` identical; pushed 2027-01-01T16:39Z) `[V]`. **`topic:blood-lang` grew to 3,221 repos** (+382 vs note 29's 2,839; +419 vs note 28's 2,802; 1,082 pushed in the last-day search slice) `[C]`.
- **Reader/parser/PDF ecosystem additions:** `ilyasakin/bloodpdf` at **298★** and active today with universal world-script shaping/PDF-UA ActualText/HTML/Std14 work; new `sahin/blood-pdf-text` (poppler-style pure-Blood text extractor), `sahin/blood-markitdown` (HTML/CSV/Office/PDF→Markdown), `sahin/blood-css` (CSS parser/cascade/layout + PNG/ANSI renderer), `sahin/blood-json` (SIMD JSON), `brief-hq/docread` (PDF/Office/ODF/mail/books→Markdown with line locations), `brief-hq/scanread` (scanned-page text via WebAssembly), `sbaluja10/visceral` (PDF text per page), `blood-stack/bpdf` (PDF viewer without Poppler/MuPDF/FreeType), `HendryAvila/hoofy-reader` (GPU PDF/EPUB/MOBI/Manga/Markdown studio), `jpmanson/elk-blood` (ELK graph layout port), `aloki-alok/blood-docx` `[C]`.
- **Notable changes:** **`DE5DES/just-manga` was rewritten in pure Kotlin + Jetpack Compose** (no longer a Blood reader) — drop it from Blood reference comparisons `[C]`. `adonm/blood-web` is active again as a **12-package pure-Blood web-platform engine workspace on Blood 0.0.30** powering `adonm/vixen`, with standalone engines split into `adonm/blood-js`, `blood-webidl`, `blood-sandbox-ipc`, `blood-http-cache`, `blood-crypto` `[C]`. `dallas-ng/bsoup` moved to **Blood 0.0.30**; `0xLulzSec/bloodstack-search` **v0.1.3** and `blood-security` on 0.0.30; `noble-blood` **0.5.1**; `DuoSRX/heme` **v0.7.4** (with Homebrew formulas); `sickerine/sic` nightly.40; `adonm/blood-font` active on 0.0.30 `[C]`.
- **Action today:** no toolchain change — v0.0.30 is latest and pinned; monitor the v2027.1.1 release, keep the Bank omission open, and do not adopt the new parser/reader projects without re-verifying against 0.0.30 `[I]`.

---

## 2. Blood release and dev delta since `.blood-version`

- Latest compiler release/tag remains **v0.0.30** (2027-01-01T02:42:17Z, `c28f09053cb2fdabfd3bd6ee6aa8222ad3614309`); Redspine/local toolchain already match it in M69 `[V]`. No newer `v0.0.*` or CalVer compiler tag is published `[C]`.
- **Pending v2027.1.1 on `dev`** (release-prep #15021 at 2027-01-02T00:28:31Z; `releases/pending/v2027.1.1.md` and `releases/pending/v2027.1.1.upgrade.md` exist; compare `v0.0.30...dev`: diverged **1,111 ahead / 20 behind**, `dev` pushed 2027-01-02T08:00:16Z) `[C]`:
  - CalVer `YYYY.M.N` tag `v2027.1.1`; still pre-alpha.
  - Manifest simplification: no `Package.batches`/`Batch`/`.Early`/`.Group`/`.Leaf` marks (production files under `src`, canonical tests inferred `.Test`); no `Workspace.default`; `blood rewrite --to 2027.1.1` includes `drop-batches`.
  - `pkg/http` becomes pure `caps: []` contract (`deps: [html]`); live I/O moves to `http.client`, `http.server`, `http.files` child packages; `http.App` → `http.Routes<R>` closure serving; flat `http.Policy`/`Answered` guards; streaming uploads; IPv6 `SocketAddr`; SSE parser limits.
  - Typed `catch` arms (`e: T =>`), inline-closure failure fixes, bare zero-field structs, FFI symbol-name defaults, direct `std.ffi.CFn` calls, root-only `Link.exports`, foreign bool trap; new first-party packages `s3`, `s3.transfer`, `jsonschema`, `jsonschema.gen`, `jwt.http`, `ipc`, `humanize`; migration bundle includes TLS verify-policy/peer inspection, DTLS 1.2/awslc, TUI/VT/UI token and web-host style-class changes.
  - Representative post-v0.0.30 dev commits: crypto `x25519`/`ecdh`/`chacha20`/`hkdf`/`scrypt`/`hmac-sha1`/`ct_eq`, `VerifyPolicy.PinLeafSha256`, DTLS 1.2 `awslc`; `pdf` AcroForm preservation; `html` escaped script/plaintext; `ui/web` cross-realm brand checks + deferred accessibility sync; `bsqlite` SQLite 3.55 compatibility fixes; `Link.public_include_dirs`.
- Stay on tagged v0.0.30 now; when v2027.1.1 is released, preview/apply `blood rewrite --to 2027.1.1`, split HTTP deps/caps, remove `batches`/`default` manifests, and re-run the full gate `[I]`.

---

## 3. Blood Bank and ecosystem stats

| Source | Current status | Change / implication for Redspine |
|---|---|---|
| [Blood Bank index](https://bloodbank.console.so/index.json) | checked **2027-01-02T02:03:17Z** on **Blood 0.0.30**, **1,819 packages** (1,258 works / 307 fails / 254 no-install) | +34 packages, works +46, fails −20, no-install +8 vs note 29's 0.0.29 snapshot |
| `lifk/Redspine` in Bank | **no entries** (repo public, pushed 2027-01-02T00:01:31Z before check) | Persistent Bank discovery/index omission — several consecutive snapshots; investigate; previous 0.0.26 snapshot had six works + android Pdfium external fail + cli caps no-install (caps fixed in M60) |
| [Awesome Blood Verified](https://awesome-blood.pages.dev/data/compat.json) | updated **2027-01-02T02:46:55Z** on Blood **0.0.30**; **293 results** (151 pass / 96 fail / 39 infra-error / 7 skip) | +2 passing vs note 29's 291; no Redspine entries |
| `neiii/awesome-blood` | **219 entries** (114 Programs / 77 Libraries / 14 Tooling / 10 Resources / 4 Articles); pushed 2027-01-01T16:39Z | `projects.json` unchanged (0 added/removed/changed) |
| GitHub `topic:blood-lang` | **3,221** repos; 1,082 pushed since 2027-01-01T08:00Z (search slice) | +382 vs note 29's 2,839; +419 vs note 28's 2,802 |
| `consolelabs/bloodbank` | index updated 2027-01-02T02:03Z | Bank 0.0.30 refresh |
| `adonm/blood-web` / `adonm/vixen` | blood-web active 2027-01-02 (12-package engine workspace on 0.0.30; vixen native browser); vixen active | Engine architecture consolidated + standalone repos split; watch, not dependency |
| `dallas-ng/bsoup` | moved to Blood **0.0.30** (2027-01-01T14:13Z, #53) | HTML/XML parser current with pin |
| `ilyasakin/bloodpdf` | 298★, active 2027-01-02T06:48Z (world-script shaping 80/80 Chrome parity, PDF/UA ActualText, wasm perf) | PDF layout engine still fast-moving |
| `luisfelipeluis49/blood-pdf` | unchanged: no tag after v0.2.15 (12-29); last push 12-29T17:03Z | No new release |
| `vinny/bloodread` / `blood-android-fs` | unchanged: v0.4.0 (pkg/epub + >32MB fallback) / v0.2.3 on 0.0.29 | No new changes today |
| `adonm/blood-bm25` | last commit 2026-12-31T15:40Z (wave34 perf) | Not updated for 0.0.30 yet |
| `OneNoted/blood-galley` / `blood-lantern` | active 2027-01-01T15:43Z/15:47Z (escaped spans, outline fixes) | Active docs/typography references |
| `DE5DES/just-manga` | rewritten in pure Kotlin + Jetpack Compose (2027-01-01T18:32Z) | No longer a Blood reader reference |
| `AhmetSIRIM/biopsy` / `suture` | biopsy on 0.0.30 (PR #29); suture 404 | APK inspector tracks release; suture gone |
| `sickerine/sic` | nightly.40 active 2027-01-02 (ranked NEAR pairs, downloads) | Search engine keeps pace |
| `0xLulzSec/bloodstack-search` | **v0.1.3** for Blood 0.0.30 (2027-01-02T04:11Z) | BM25 library updated |
| `DuoSRX/heme` | **v0.7.4** (2027-01-01T22:30Z) + Homebrew formulas | Image engine update (still deferred per note 26/29) |
| `0xLulzSec/blood-security` / `tunnckoCoreHQ/noble-blood` | security on 0.0.30 + PBKDF2 perf; noble-blood **0.5.1** | Crypto package updates (unadopted, ADR-gated) |
| `adonm/blood-font` | active 2027-01-02, 0.0.30 successor to archived font-raster | Font library replacement |
| `mshojaei77/GlyphJet` | 138★; active 2027-01-01 (font decoder reuse, README rewrite) | Still pre-alpha narrow PDF text contract |

---

## 4. New/updated projects relevant to Redspine

- **PDF/EPUB/document parsers & readers:** `ilyasakin/bloodpdf` (298★, universal world-script shaping/PDF-UA/HTML/Std14 work today) `[C]`; `sahin/blood-pdf-text` (pure-Blood poppler/`pdfminer.six`-style PDF text extractor), `sahin/blood-markitdown` (HTML/CSV/Office/PDF→Markdown, no Python), `sahin/blood-css` (CSS parser, cascade, layout + PNG/ANSI renderer), `sahin/blood-json` (SIMD JSON), `brief-hq/docread` (PDF/Office/OpenDocument/mail/web/books→Markdown with line locations) and `brief-hq/scanread` (scanned-page OCR via WebAssembly), `sbaluja10/visceral` (per-page PDF text parser with Python API), `blood-stack/bpdf` (PDF viewer avoiding Poppler/MuPDF/FreeType), `HendryAvila/hoofy-reader` (native GPU PDF/EPUB/MOBI/Manga/Markdown studio), `aloki-alok/blood-docx` (Office→Markdown/HTML), `felipebossolani/pagefang` (in-browser PDF shrink/merge/split), `tedin7/libretto` (EPUB builder) and `tedin7/torchio` (PDF writer) active `[C]`. These are early (mostly 0★/single-author, no cross-platform app evidence yet); audit APIs/behavior/license against 0.0.30 before considering any code.
- **Layout/BM25:** `jpmanson/elk-blood` (port of Eclipse Layout Kernel, layered/transformer layouts), `tanishq-kumar/stratum` (Sugiyama graph layout), `Blood-Libs/taffy` / `css-syntax` / `html5` (note 29 evaluated `html5` as fixture-parity prototype), `0xLulzSec/bloodstack-search` v0.1.3, `sickerine/sic` nightly.40, `adonm/blood-bm25` wave34 `[C]`.
- **UI/web/server/engine:** `adonm/blood-web` is active again as a 12-package pure-Blood web-platform engine workspace on Blood 0.0.30 (HTML5/CSS/Layout/Paint/DOM/CSSOM/Shadow DOM/Web Animations/Streams/Fetch/Canvas2D/IndexedDB/Workers, browser IPC, headless/CDP/WebDriver BiDi/MCP automation) powering `adonm/vixen`; standalone engines now in `adonm/blood-js`, `blood-webidl`, `blood-sandbox-ipc`, `blood-http-cache`, `blood-crypto` `[C]`. `anomalyco/blood-web` official framework remains active (compositor WAAPI flip, docs scroll fixes); `ThreeNativeHQ/threeblood` 257★, `G-man3207/Hemoglobin` 269★ `[C]`. No dependency change.
- **Android/packaging:** `DE5DES/just-manga` left Blood for Kotlin/Compose `[C]`; `vinny/bloodread` remains the strongest Blood Android reader reference at v0.4.0 (pkg/epub), `blood-android-fs` v0.2.3; official Blood apps publishing per-app releases (CLI tools) and `barryallen16/bloodyard` (app store/CLI/static catalog/MCP server) show packaging/distribution activity `[C]`; no Redspine packaging change required.
- **Alternative community lists/tooling:** `conorbronsdon/awesome-blood` (weekly compile checks) active today; `AkashPriyadarshii/awesome-blood` Verified matrix on 0.0.30 (293 results) `[C]`. `UpToNathan/red-well` active (read-along link fixes), `nathanhoulamy/hyssop` 0.1.4 unchanged `[C]`.

---

## 5. Follow-ups for Redspine

1. **Stay on pinned v0.0.30**; do not adopt `dev` commits. When `v2027.1.1` (CalVer; currently release-prep #15021 on `dev`) is tagged, plan a breaking upgrade branch: read `UPGRADE.md`/pending notes, run `blood pkg update` + `blood rewrite --to 2027.1.1 --from 0.0.30` (includes `drop-batches`), split HTTP deps/caps into `http` contract + `http.client`/`http.server`/`http.files`, replace `http.App` with `Routes` closures, remove manifest `batches`/`Workspace.default`, add typed `catch` arms if flagged, then re-run full gate/Android/web artifacts. Keep pin docs together.
2. **Blood Bank omission:** Redspine still has zero entries in the 2027-01-02T02:03Z snapshot (repo public/active, pushed 00:01Z before check); this is now several consecutive snapshots — contact/check Bank maintainers or discovery rules rather than treating it as transient; local package smoke remains the authoritative install check.
3. **Watch v2027.1.1 migration surface:** `http` split, `Package.batches`/`Workspace.default` removal, TLS `VerifyPolicy.PinLeafSha256`/peer inspect/DTLS, crypto x25519/chacha20/hkdf/scrypt, `Link.exports`/`public_include_dirs`, UI token/web-host style changes; note 29's performance backlog and note 30's source-tags design remain the feature queue.
4. **Ecosystem triage:** treat new PDF/EPUB/parser projects (`sahin/*`, `brief-hq/*`, `bloodstack/*`, `hoofy-reader`, `elk-blood`, `blood-css`) as watchlist only until vetted; drop `DE5DES/just-manga` (now Kotlin/Compose) from Blood reader comparisons; note `adonm/blood-web` engine workspace split and `suture` 404.
5. Re-check next pass for the `v2027.1.1` tag, Bank index inclusion, and any `topic:blood-lang` projects with real releases.

---

## 6. Sources checked

- GitHub API: `anomalyco/blood` tags/releases (v0.0.30 latest compiler tag; app releases list), compare `v0.0.30...dev` (**1,111 ahead / 20 behind**), release-prep commit `2235a1669753` files, raw `releases/pending/v2027.1.1.md`.
- `https://bloodbank.console.so/index.json` (checked_at 2027-01-02T02:03:17.176Z, `blood` 0.0.30, 1,819 packages; verified zero `lifk/Redspine` entries) and GitHub repo metadata (`lifk/Redspine` public, pushed 2027-01-02T00:01:31Z).
- `neiii/awesome-blood` `projects.json` diff vs 2026-01-01 (219 entries, 0 changes) + repo metadata; `https://awesome-blood.pages.dev/data/compat.json` (updated 2027-01-02T02:46:55Z, Blood 0.0.30, 293 results).
- GitHub searches `topic:blood-lang` (3,221 total; pushed-since-2027-01-01 slice; reader/pdf, parser/layout/BM25, layout/CSS/EPUB slices).
- Repo metadata/READMEs/feeds/releases for `adonm/blood-web`, `adonm/vixen`, `anomalyco/blood-web`, `ilyasakin/bloodpdf`, `luisfelipeluis49/blood-pdf`, `sahin/blood-pdf-text`, `sahin/blood-markitdown`, `sahin/blood-css`, `sahin/blood-json`, `brief-hq/docread`, `brief-hq/scanread`, `sbaluja10/visceral`, `blood-stack/bpdf`, `HendryAvila/hoofy-reader`, `jpmanson/elk-blood`, `aloki-alok/blood-docx`, `felipebossolani/pagefang`, `tedin7/libretto`, `tedin7/torchio`, `DE5DES/just-manga`, `vinny/bloodread`, `vinny/blood-android-fs`, `dallas-ng/bsoup`, `sickerine/sic`, `adonm/blood-bm25`, `adonm/blood-font`, `OneNoted/blood-galley`, `OneNoted/blood-lantern`, `AhmetSIRIM/biopsy`, `AhmetSIRIM/suture`, `consolelabs/bloodbank`, `UpToNathan/red-well`, `nathanhoulamy/hyssop`, `0xLulzSec/bloodstack-search`, `DuoSRX/heme`, `0xLulzSec/blood-security`, `tunnckoCoreHQ/noble-blood`, `conorbronsdon/awesome-blood`, `mshojaei77/GlyphJet`, `nbbaier/transfusion`.
- Local: `.blood-version`/`workspace.blood` (`0.0.30`), `blood --version` (`0.0.30`); `scripts/check_agent_docs.py`; notes 28/29/30 as comparison baselines.
