# 22 — Blood ecosystem update 2026-12-31

**Date:** 2026-12-31  
**Scope:** daily Redspine check: latest Blood release/tag vs `.blood-version`, community/ecosystem movement since [note 19](19-blood-ecosystem-2026-12-30.md) and [note 21](21-blood-ecosystem-improvements-2026-12-30.md) (notes 20/21 are topical), and new/updated projects relevant to parser/layout/BM25, reader, UI, Android, server and packaging.  
**Tags:** `[V]` locally verified/read here, `[C]` upstream/API claim not independently re-run, `[I]` recommendation.  
**Baseline:** Redspine pinned to **Blood v0.0.28** (`.blood-version`, `workspace.blood`; local compiler `blood 0.0.28 (#de7e0ab5, store vintage #b6a0044a)`; upgraded 2026-12-30, M60). Latest published release is also **v0.0.28**.

---

## 1. Bottom line

- **No new Blood release or tag since v0.0.28** (2026-12-30T09:29:24Z, target commit `c3b7430d145ebedb7248e0b92a86780d14c8c211`); Redspine's pin is current. `dev` is **644 commits ahead of the v0.0.28 tag** (pushed 2026-12-31T07:59Z) with dev-only work — including AWS-LC RSA/ECDSA (#13352), `--emit staticlib` for `android-arm64` (#13301), `View.editor`/Wayland scaling/iOS host UI work, motion wheel fixes, PDF/bsqlite/HTTP fixes — stay on tagged v0.0.28 `[C]`.
- **Blood Bank (2026-12-31T01:54:47Z) is on Blood 0.0.28 with 1,660 packages** (1,178 works / 256 fails / 226 no-install; vs 1,563 on 0.0.26: 1,091 / 293 / 179) `[V]`. **Anomaly: no `lifk/Redspine` packages are present in this index** (all eight prior entries absent; the repo is still public and was pushed 2026-12-31T00:32Z) — verify whether Bank dropped it during the 0.0.28 re-index or discovery failed. Prior statuses/fixes (six works, `redspine_cli` caps fix, `redspine_android` external `Pdfium` `.Unsafe`) are not visible in this snapshot `[I]`.
- **`awesome-blood` grew 204 → 219 entries** (+15; Programs 114 / Libraries 77 / Tooling 14 / Resources 10 / Articles 4), pushed 2026-12-30T16:02Z `[V]`. Biggest relevant addition: **official `anomalyco/blood-web`** (402★, pushed 2026-12-31T07:48Z; experimental **Blood Web v4** framework for SSG/SSR/streaming/islands/live/SPA on Blood 0.0.28) plus official `blood-watch`, `blood-discord-bot`, `blood-textmate`, indexed `anomalyco/blood/apps` CLI tools (bcsv/bdiff/bpm/bsort/btoml), `Switchblade`, `capillary`, `marrow`, `Gambit`, `Iceblood`.
- **Awesome Blood Verified** updated 2026-12-31T03:25Z on **Blood 0.0.28**: **278 repo results** (137 pass / 96 fail / 38 infra-error / 7 skip; vs 253 on 0.0.27: 122/92/33/6), still no Redspine entries `[V]`. `topic:blood-lang` is **2,354 repos** (note 21's 12-30 snapshot: 2,011; note 19: 1,739), with 1,222 pushed since 2026-12-30T08:00Z in the search slice `[C]`.
- **Reader/parser/search ecosystem surged:** new **`UpToNathan/red-well`** (EPUB + M4B audiobook desktop/TUI reader, word-sync highlighting, shelves/themes, server pairing/sync — Blood); **`nathanhoulamy/hyssop`** (5★ keyboard/Vim-motion macOS PDF reader, Blood 0.0.28 public beta); **`0xLulzSec/bloodstack-search`** (BM25 inverted index, prefix/fuzzy, facets, JSON persistence) and **`bloodstack-pdf`**; **`ilyasakin/bloodpdf`** at 212★; **`dallas-ng/bsoup`** moved to 0.0.28; **`adonm/blood-bm25` / `blood-font-raster`** upgraded to 0.0.28 `[C]`.
- **`Blood-Libs`** now advertises **189 libraries** (1.22M LOC, 6,150/6,150 native tests, 0 unsafe, `caps: []`, freestanding wasm32, benchmarks vs Rust 1.101) including `tantivy` (BM25), `taffy` (CSS layout), `html5`, `fst`, `web-feeds`, `oxc-parser`, `sqlparser`, `xlsx`, `cel`, `unicode-text`, `zstd`; sources are new/unproven against our pin (badge says v0.0.26) `[C]`.
- **Action today:** no toolchain action — v0.0.28 is latest and pinned. Re-check Blood Bank inclusion, watch official `anomalyco/blood-web` as a Web/server pattern donor, and keep note 21's concrete simplification/backlog list as the adoption queue `[I]`.

---

## 2. Blood release and dev delta since `.blood-version`

- Pin/latest release: **v0.0.28** — <https://github.com/anomalyco/blood/releases/tag/v0.0.28>, published 2026-12-30T09:29:24Z, tag target `c3b7430d145ebedb7248e0b92a86780d14c8c211`. Already applied in M60 (v0.0.27 + v0.0.28 from v0.0.26) `[V]`; no newer tag/release as of 2026-12-31T08:01Z `[C]`.
- Compare `v0.0.28...dev`: **644 commits ahead, 0 behind** (default branch `dev`, pushed 2026-12-31T07:59Z; compare returns the latest 250). Representative dev-only work after the tag `[C]`:
  - **Packaging/Android:** `feat(build): support --emit staticlib for android-arm64 (#13301)`; iOS host work (`BloodSeamFrame`, `BloodScrollProxy`, `BloodChrome`, `BloodEditorOverlay`).
  - **Crypto/TLS:** `feat(crypto): add RSA and P-256/P-384 ECDSA to Crypto and awslc (#13352)`; crypto wipe fix.
  - **UI/motion:** `View.editor` line retention/cursor/2D/IME/pointer selection, Wayland fractional scaling/v6, Linux color emoji fallback/BGRA8 atlas, wheel bezier velocity fix, scroll-end threshold fix.
  - **Data/network:** `pdf` ObjStm bounds/string-pool hardening, `bsqlite` WAL/FTS5 tombstone fixes, `http` IPv6 dialing fix, `json` wasm32 size shrink, `sql.sqlite` pool recovery fix.
- These are **not** in v0.0.28 and must not be adopted ad hoc; wait for a tagged release and normal upgrade `[I]`.

---

## 3. Blood Bank and ecosystem stats

| Source | Current status | Change / implication for Redspine |
|---|---|---|
| [Blood Bank index](https://bloodbank.console.so/index.json) | checked **2026-12-31T01:54:47Z** on **Blood 0.0.28**, **1,660 packages** (1,178 works / 256 fails / 226 no-install) | +97 packages and moved to 0.0.28 vs note 19; works +87, fails −37, no-install +47 |
| `lifk/Redspine` in Bank | **no entries** (0 of 1,660 packages) | Previously 8 entries (6 works, android external fail, cli no-install); repo still public/pushed 2026-12-31T00:32Z — verify Bank inclusion on next index |
| `neiii/awesome-blood` | **219 entries** (114/77/14/10/4); pushed 2026-12-30T16:02Z | +15 entries vs note 19's 204; official `anomalyco/*` additions dominate |
| [Awesome Blood Verified](https://awesome-blood.pages.dev/data/compat.json) | updated **2026-12-31T03:25Z** on Blood 0.0.28; **278 results** (137 pass / 96 fail / 38 infra-error / 7 skip) | +25 results vs 0.0.27; no Redspine entries |
| GitHub `topic:blood-lang` | **2,354** repos; 1,222 pushed since 2026-12-30T08:00Z (search slice) | +343 vs note 21's 2,011 snapshot; +615 vs note 19's 1,739 |
| `anomalyco/blood-web` | **402★**, created 2026-12-26, pushed 2026-12-31T07:48Z; no tags yet; Blood 0.0.28, "v4" | Official unified web framework (SSG/SSR/streaming/islands/live/SPA); newly listed in awesome-blood. Experimental, but directly relevant to Redspine Web patterns |
| `Blood-Libs` org | **189 libraries** index (1.22M LOC, 6,150/6,150 LLVM tests; benchmarks vs Rust 1.101) | Explosive port suite (tantivy/taffy/html5/fst/web-feeds/oxc-parser/...); verify against 0.0.28 before borrowing |
| `ilyasakin/bloodpdf` | **212★**, active 2026-12-31T06:33Z (CSS table/font-advance fixes) | HTML/CSS→PDF engine still moving fast |
| `luisfelipeluis49/blood-pdf` | still **v0.2.15** (12-29T16:37Z); last push 12-29T17:03Z | No newer tag since note 19 |
| `vinny/bloodread` / `blood-android-fs` | **v0.3.2** / **v0.2.2** for Blood **0.0.28** (2026-12-30T15:29/15:24Z) | Reader + SAF lib both updated to our pin |
| `dallas-ng/bsoup` | moved to Blood **0.0.28** (12-30T14:37Z, #50) | HTML/XML parser current with pin |
| `adonm/blood-bm25`, `blood-font-raster` | upgraded to Blood **0.0.28** (12-31T04:08/04:11Z) | BM25/font libs now current with pin |
| `OneNoted/blood-galley`, `blood-lantern` | newest Blood refresh 2026-12-30T09:35Z | Updated after 0.0.28 release |
| `adonm/vixen` | active 2026-12-31T07:24Z (CSS/web runtime E1 merges, Bandage 0 findings) | Continues after move from `adonm/blood-web` |
| `DE5DES/just-manga` | perf commit 2026-12-31T04:09Z (zero-bridge reader hot path) | Closest manga-reader perf comparison; active |
| `AhmetSIRIM/biopsy` | updated to Blood **0.0.28** (PR #27, 12-30T09:52Z) | APK inspection tool current; `suture` still 404 |

---

## 4. New/updated projects relevant to Redspine

- **Official Web framework — `anomalyco/blood-web` (402★, experimental)** `[C]`: Blood-only full-stack framework (v4 on Blood 0.0.28): SSG/SSR/streaming/islands/live/SPA, zero-import WASM islands, zero-marker hydration, `View.memo`, reconciler/Tree/streaming HTML; typed RPC (`Endpoint`/`Mutation`/`RpcError`), auth/session package (Argon2id, OAuth PKCE, PATs, CSRF, SQLite/Postgres token storage), sync room/server package, embedded JS runtime (Tier 0/1/2 bundles, no npm/Vite), WebSocket/multipart/Intl hooks, Cloudflare Worker adapters. No tags yet and warns it may change; strong pattern reference for Redspine's Web host/shared client/server, not a dependency now.
- **Official tooling added to awesome-blood** `[C]`: `anomalyco/blood-watch` (public repo tracker with history/charts/CSV), `anomalyco/blood-discord-bot`, `anomalyco/blood-textmate`, `anomalyco/blood/tree/HEAD/apps` CLI index (bcsv, bdiff, bpm, bsort, btoml), `Switchblade` launcher, plus non-Anomaly `capillary` (on-disk graph DB), `marrow` (ML/tensors/autograd), `Gambit` (terminal coding agent), `Iceblood` (Iceberg SQL engine).
- **Readers:** **`UpToNathan/red-well`** (new 2026-12-31) — desktop + TUI **EPUB reader and M4B audiobook player** with word-level read-aloud highlighting, shelf/themes, keyboard control, and `redwell serve`/pair/connect library sharing; relevant UX/sync/audio-text linkage reference `[C]`. **`nathanhoulamy/hyssop`** (5★) — Apple-silicon PDF reader with Vim motions (word/sentence/paragraph selection, in-PDF highlights/notes, PDF-based storage), built on Blood 0.0.28 `[C]`. `vinny/bloodread` v0.3.2 and `DE5DES/just-manga` perf pass remain the closest Android reader comparisons `[C]`.
- **Parser/search/layout/BM25:** `0xLulzSec/bloodstack-search` (pure-Blood inverted index, BM25 ranking, prefix/fuzzy expansion, facets, JSON persistence) and `bloodstack-pdf` (generate/parse/render PDF) `[C]`; `v2nt/bleedability` (4★, Readability HTML→article extractor, zero-Node) `[C]`; `magimetal/markula` (4★ Markdown extraction) `[C]`; `Blood-Libs` 189-package suite (now includes `html5` WHATWG tokenizer/tree builder, `fst`, `graphviz-dot`, `djot`, `orgize`, `unicode-text`, `zstd`, plus earlier `tantivy`/`taffy`/`web-feeds`/`oxc-parser`) `[C]`; `ilyasakin/bloodpdf` active; `luisfelipeluis49/blood-pdf` unchanged; `sickerine/sic` active `[C]`.
- **Android/packaging/server:** Blood `dev` adds `--emit staticlib` for `android-arm64` (#13301) `[C]`; `vinny/bloodread` v0.3.2 + `blood-android-fs` v0.2.2 on 0.0.28; `AhmetSIRIM/biopsy` on 0.0.28; `DE5DES/just-manga` reader hot-path perf; `s-kris/transfuse` now 614★ (1.9 MB native API client on `pkg/ui`) noted in note 21; no Redspine server/packaging change required `[C]`.

---

## 5. Follow-ups for Redspine

1. **Stay on pinned v0.0.28** (latest release matches `.blood-version`); ignore post-release `dev` commits until tagged. Track only if useful: `--emit staticlib` for `android-arm64` (future APK/CDylib packaging) and AWS-LC RSA/ECDSA additions.
2. **Investigate Blood Bank absence:** the 2026-12-31T01:54Z index has no `lifk/Redspine` packages despite the repo being public/pushed; confirm on the next Bank index whether the repo was dropped or temporarily skipped (previous 0.0.26 snapshot had 6 works, android external Pdfium failure and cli caps no-install; M60 fixed cli caps, awaiting re-index). If still absent, check Bank's repo discovery/workspace handling.
3. **Evaluate official `anomalyco/blood-web` patterns** (not dependency): island hydration, zero-marker DOM adoption, tiny JS runtime tiers, typed RPC/auth/sync, `View.memo` — compare with Redspine's Web wasm host/shared client only when a future Web refactor is planned; note 21 already lists concrete simplifications (VList/View.memo, RGB565, etc.) as backlog.
4. **Watch new readers/parsers:** `red-well` (EPUB+M4B word-sync + library serving), `hyssop` (PDF Vim-motion reader), `bloodstack-search` (BM25), `bloodpdf` 212★, `bsoup` 0.0.28, `blood-bm25` 0.0.28, `bloodread` v0.3.2, `just-manga` perf; verify any borrowed code against pinned 0.0.28.
5. **Blood-Libs 189-package suite** is unvetted: audit selected packages for Blood 0.0.28 compatibility/quality before any adoption; no immediate dependency changes.

---

## 6. Sources checked

- GitHub API: `anomalyco/blood` releases/tags (v0.0.28 latest), repo metadata, compare `v0.0.28...dev` (644 ahead; 250 returned), commit titles for post-release dev changes; `anomalyco/blood-web` metadata/README/tags.
- `https://bloodbank.console.so/index.json` (checked_at 2026-12-31T01:54:47.702Z, `blood` 0.0.28, 1,660 packages); verified zero `lifk/Redspine` entries, GitHub repo HTTP 200 + API public/pushed 2026-12-31T00:32Z.
- `neiii/awesome-blood` `projects.json` diff vs 2026-12-30 (219 entries, +15 added, 0 removed/changed), repo push time and commits feed; `https://awesome-blood.pages.dev/data/compat.json` (updated 2026-12-31T03:25:33Z, Blood 0.0.28, 278 results).
- GitHub searches `topic:blood-lang` (2,354 total; pushed-since-12-30 slice; parser/reader and layout/BM25/HTML slices); `Blood-Libs/.github` profile README (189 libraries/benchmarks).
- Repo metadata/READMEs/feeds/releases for `anomalyco/blood-web`, `anomalyco/blood-watch`, `UpToNathan/red-well`, `nathanhoulamy/hyssop`, `0xLulzSec/bloodstack-search`, `ilyasakin/bloodpdf`, `luisfelipeluis49/blood-pdf`, `vinny/bloodread`, `vinny/blood-android-fs`, `dallas-ng/bsoup`, `sickerine/sic`, `adonm/blood-bm25`, `adonm/blood-font-raster`, `OneNoted/blood-galley`, `OneNoted/blood-lantern`, `adonm/vixen`, `DE5DES/just-manga`, `AhmetSIRIM/biopsy`, `AhmetSIRIM/suture`, `consolelabs/bloodbank`.
- Local: `.blood-version`/`workspace.blood` (`0.0.28`), `blood --version` (`0.0.28`); `docs/research/21-blood-ecosystem-improvements-2026-12-30.md` baseline for comparison.
