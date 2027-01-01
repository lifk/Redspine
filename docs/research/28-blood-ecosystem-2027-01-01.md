# 28 — Blood ecosystem update 2027-01-01

**Date:** 2027-01-01  
**Scope:** daily Redspine check: latest Blood release/tag vs `.blood-version`, community/ecosystem movement since [note 22](22-blood-ecosystem-2026-12-31.md), [note 25](25-blood-native-libraries-2027-01-01.md) and [note 27](27-blood-testing-ci-patterns-2027-01-01.md), and new/updated projects relevant to parser/layout/BM25, reader, UI, Android, server and packaging.  
**Tags:** `[V]` locally verified/read here, `[C]` upstream/API claim not independently re-run, `[I]` recommendation.  
**Baseline:** Redspine pinned to **Blood v0.0.29** (`.blood-version`, `workspace.blood`; local compiler `blood 0.0.29 (#60aab0c7, store vintage #0a10e4f8)`; upgraded 2027-01-01, M63). Latest published release is **v0.0.30**.

---

## 1. Bottom line

- **Blood v0.0.30 is released** (2027-01-01T02:42:17Z, target commit `c28f09053cb2fdabfd3bd6ee6aa8222ad3614309`), a focused **14-commit point release on v0.0.29** with **no public `std/` or `pkg/` signature changes** (api-diff 0/0/0) `[C]`. Redspine and the local toolchain are still on **0.0.29**; a low-risk patch upgrade is available but not applied `[I]`. `dev` continues past the tag (compare `v0.0.30...dev`: 434 ahead / 20 on tag side, pushed 2027-01-01T08:00Z) — stay on tagged v0.0.30 when upgrading `[C]`.
- **Blood Bank (2027-01-01T02:22:13Z) is on Blood 0.0.29 with 1,785 packages** (1,212 works / 327 fails / 246 no-install; note 22's 2026-12-31 snapshot was 1,660 on 0.0.28: 1,178 / 256 / 226) `[V]`. **`lifk/Redspine` is still completely absent from the index** (0 entries; second consecutive snapshot, even though the repo is public and was pushed 2027-01-01T01:59Z before the index check) — treat as a persistent Bank discovery/index issue and investigate `[I]`.
- **Awesome Blood Verified** updated 2027-01-01T07:25Z on **Blood 0.0.29**: **291 repo results** (149 pass / 96 fail / 39 infra-error / 7 skip; note 25's 12-31 snapshot was 288 on 0.0.28: 148/94/39/7), still no Redspine entries `[V]`. **`neiii/awesome-blood` remains 219 entries** (`projects.json` identical, pushed 2026-12-31T16:22Z) `[V]`. **`topic:blood-lang` is 2,802 repos** (+85 vs note 25's 2,717; +448 vs note 22's 2,354), with 1,293 pushed since 2026-12-31T08:00Z in the search slice `[C]`.
- **Ecosystem is adopting 0.0.30 immediately**: `adonm/vixen` deps/docs bumped to 0.0.30, `AhmetSIRIM/biopsy` PR #29 to 0.0.30, `OneNoted/blood-galley` / `blood-lantern` refreshed to newest Blood at 02:57Z, and `adonm/blood-font-raster` is **archived** pointing to **`adonm/blood-font`** (upgraded to 0.0.30, delegating SFNT/TrueType parsing) `[C]`.
- **PDF/EPUB/document parsing:** **`mshojaei77/GlyphJet`** (137★, MIT) is a pre-alpha native Blood PDF text-extraction CLI using pinned `pkg/pdf` plus its own content reader; README limits current support to content-order simple-font ASCII and Type0/CID with `/ToUnicode` (no logical reading order, OCR, layout, tables or font recovery yet) despite a broader repo description `[V]`. `ilyasakin/bloodpdf` shipped **v1.8.0** today (230★) `[C]`; `vinny/bloodread` **v0.4.0** wires first-party `pkg/epub` into the Android reader/cover extractor with >32 MB fallback, and `blood-android-fs` reached **v0.2.3** on 0.0.29 `[C]`; new `tedin7/libretto` (pure-Blood EPUB 2.0/3.0 builder/inspector + Markdown→EPUB), `tedin7/torchio` (PDF 1.7 writer), `AnghellAntolines/bpdf` (libharu 2.4.6 port to pure Blood), `nbbaier/transfusion` (Pandoc document-model/conversion port, early/Blood 0.0.22-tested), and `0motionguy/coldblood` (Node-based page/PDF/Office scraper) `[C]`.
- **Search/BM25 & Bloodstack:** `0xLulzSec/bloodstack-search` v0.1.2 for Blood 0.0.29 (BM25 inverted index, facets/fuzzy, JSON persistence) and the wider `bloodstack-*` suite (PDF, ORM, queue, sync, sso, lint, graphql, wasm, genui, test, ssh) keep expanding `[C]`; `adonm/blood-bm25` integrated wave34 performance improvements; `sickerine/sic` nightly.36 active; `adonm/vixen` active on 0.0.30 `[C]`.
- **Readers:** `UpToNathan/red-well` **0.1.8** (EPUB+M4B read-along, fixes page-follows-voice), `nathanhoulamy/hyssop` **0.1.4** (PDF Vim-motion reader), `DE5DES/just-manga` perf pass, `vinny/bloodread` 0.4.0 `[C]`. `luisfelipeluis49/blood-pdf` still v0.2.15 (last push 12-29); `dallas-ng/bsoup` still Blood 0.0.28 `[C]`.
- **Action today:** stay on 0.0.29 pending an explicit small v0.0.30 upgrade; keep the Bank inclusion issue open; notes 25/26/27 remain the library/adoption/testing references `[I]`.

---

## 2. Blood v0.0.30 release and dev delta

- Release: <https://github.com/anomalyco/blood/releases/tag/v0.0.30> (published 2027-01-01T02:42:17Z; target commit `c28f09053cb2fdabfd3bd6ee6aa8222ad3614309`; **14 commits after v0.0.29**, api-diff 0 removed / 0 changed / 0 added) `[C]`. Linux x86_64 archive SHA-256 `634709a5df3dcea0b6922ad6d48c426cfe92987f1457c4a13e678ab4915cf1ab`; ships `UPGRADE.md` and `releases/migrations/to-0.0.30.blood`.
- Breaking/toolchain `[C]`:
  - Non-Windows AArch64 (Linux/macOS arm64) now requires upstream Clang 18+ or Apple Clang 17+ (set `BLOOD_CC` if needed); other targets keep Clang 16+.
  - Ownership rejects rebinding a lent local while an inline slot borrow derived from it is still live (including sibling call args), and rejects returning/storing a `view buf<T>` formed from a lent local (`view_escapes`).
  - `pkg/grammar` tag-dispatch enforces per-grammar limits (65,536 states / 262,144 suffixes, `ERR_LIMIT`).
  - `OLDEST_CHECKOUT_PIN` rises 0.0.29 → 0.0.30 (trusted checkouts pinned below 0.0.30 need `BLOOD_TOOLCHAIN=local`; explicit 0.0.29 still works).
- Fixes `[C]`: baked constant digests bound to nominal type layouts for staged builds; inline slot borrows kept active across lent-local rebinds; Mach-O links in empty scratch cwd; `grpc` reactor output compaction; `tar` `PathIndex` ordered lookup; `walk` linear-time brace/class scanning; `grammar` state/suffix bounds.
- Upgrade recipe: `blood update`, `blood pkg update`, `blood rewrite --to 0.0.30 --from 0.0.29` then `--apply`; see `UPGRADE.md`. No direct API changes expected, but ownership and toolchain-floor checks still need a full build/test pass `[I]`.
- Post-release `dev`: compare `v0.0.30...dev` reports diverged, **434 ahead / 20 on tag side** (tip pushed 2027-01-01T08:00Z); dev-only changes are not part of v0.0.30 `[C]`.

---

## 3. Blood Bank and ecosystem stats

| Source | Current status | Change / implication for Redspine |
|---|---|---|
| [Blood Bank index](https://bloodbank.console.so/index.json) | checked **2027-01-01T02:22:13Z** on **Blood 0.0.29**, **1,785 packages** (1,212 works / 327 fails / 246 no-install) | +125 packages, works +34, fails +71, no-install +20 vs note 22's 0.0.28 snapshot |
| `lifk/Redspine` in Bank | **no entries** (second consecutive snapshot; repo public, pushed 2027-01-01T01:59Z before the check) | Persistent discovery/index omission — investigate; previous 0.0.26 snapshot had 8 entries (6 works, android external Pdfium fail, cli caps no-install; cli caps fixed in M60) |
| [Awesome Blood Verified](https://awesome-blood.pages.dev/data/compat.json) | updated **2027-01-01T07:25Z** on Blood **0.0.29**; **291 results** (149 pass / 96 fail / 39 infra-error / 7 skip) | +3 results vs note 25's 288 on 0.0.28; no Redspine entries |
| `neiii/awesome-blood` | **219 entries** (114 Programs / 77 Libraries / 14 Tooling / 10 Resources / 4 Articles); pushed 2026-12-31T16:22Z | `projects.json` unchanged from note 22 (0 added/removed/changed) |
| GitHub `topic:blood-lang` | **2,802** repos; 1,293 pushed since 2026-12-31T08:00Z (search slice) | +85 vs note 25's 2,717; +448 vs note 22's 2,354 |
| `consolelabs/bloodbank` | index updated 2027-01-01T02:22Z | Bank 0.0.29 result refresh |
| `anomalyco/blood-web` | active 2027-01-01 (island `data-bw-src` resolution, plain-English action helpers; no tags) | Official experimental v4 Web framework; pattern watch |
| `adonm/blood-bm25` / `adonm/blood-font` | bm25 merged wave34 perf into main (12-31T15:40Z); font-raster **archived**, replaced by `adonm/blood-font` on 0.0.30 | Search/font library changes; use successor repo |
| `adonm/vixen` | active 2027-01-01T05:45Z, deps/docs bumped to Blood 0.0.30 | Browser engine tracks new release |
| `ilyasakin/bloodpdf` | **v1.8.0** (2027-01-01T02:37Z), 230★, active | HTML/CSS→PDF engine still fast-moving |
| `luisfelipeluis49/blood-pdf` | no new tag after **v0.2.15** (2026-12-29); last push 12-29T17:03Z | Unchanged |
| `vinny/bloodread` / `blood-android-fs` | **v0.4.0** wiring `pkg/epub` into Android reader/cover extractor (>32 MB fallback) / **v0.2.3** on 0.0.29 | Both on 0.0.29; EPUB reader now uses first-party package |
| `dallas-ng/bsoup` | last push 2026-12-30T14:37Z, Blood 0.0.28 | Not yet 0.0.29/0.0.30 |
| `OneNoted/blood-galley`, `blood-lantern` | newest Blood refresh 2027-01-01T02:57Z (right after v0.0.30) | Likely 0.0.30-ready |
| `AhmetSIRIM/biopsy` / `suture` | biopsy updated to Blood **0.0.30** (PR #29, 03:01Z); suture 404 | APK inspector tracks releases; suture remains gone |
| `sickerine/sic` | nightly.36 active (2027-01-01T05:40Z) | Search engine keeps pace |

---

## 4. New/updated projects relevant to Redspine

- **PDF/EPUB/document engines:**
  - `mshojaei77/GlyphJet` (137★, MIT, pre-alpha) — native Blood PDF **text extraction** CLI; uses pinned `pkg/pdf` plus its own bounded content reader; current verified contract is content-stream order for simple-font ASCII and Type0/CID with direct `/ToUnicode`; images skipped, missing mappings fail closed; no reading-order/OCR/layout/table/font-recovery yet `[V]`. Track as prior art for future PDF text/TOC work; do not rely on repo description claims.
  - `tedin7/libretto` — pure-Blood EPUB 2.0/3.0 builder, inspector and Markdown→EPUB converter (`caps: []`, zero unsafe/FFI, uses official `zip`, deterministic UUID v5, structural validator) `[C]`; useful for future EPUB writing/validation tests.
  - `tedin7/torchio` (pure-Blood PDF 1.7 writer, MediaBox crop/Italian accents/metadata strip) and `AnghellAntolines/bpdf` (full `libharu` 2.4.6 port to pure Blood, PDF generation/CJK/PDF-A/encryption) `[C]` — PDF generation references, not needed by Redspine now.
  - `nbbaier/transfusion` — Pandoc core document model/conversion port to Blood (reads/writes Pandoc JSON API 1.24, typed metadata/blocks/inlines; test env Blood 0.0.22, early) `[C]`; potential import/conversion donor only after verifying modern Blood compatibility.
  - `0motionguy/coldblood` — Node.js-based scraper converting web pages/PDFs/Office files/sites to Markdown `[C]`; reference for document scraping UX, not a Blood dependency.
  - `ilyasakin/bloodpdf` v1.8.0 (230★) and `luisfelipeluis49/blood-pdf` v0.2.15 remain the main pure-Blood PDF layout references.
- **Search/BM25:** `0xLulzSec/bloodstack-search` **v0.1.2** for Blood 0.0.29 (BM25 inverted index with prefix/fuzzy expansion, facets, JSON persistence) and the `bloodstack-*` family (`pdf`, `orm` v0.3.1, `queue`, `sync`, `sso`, `lint`, `graphql`, `wasm`, `genui`, `test`, `ssh`, scaffolding) `[C]`; `adonm/blood-bm25` wave34 perf; `sickerine/sic` nightly.36; `Blood-Libs/tantivy` per note 25. No dependency changes.
- **Readers:** `vinny/bloodread` **v0.4.0** (first-party `pkg/epub` in Android reader + cover extraction, >32 MB memory fallback), `UpToNathan/red-well` **0.1.8** (EPUB+M4B read-along sync, page-follows-voice fixes), `nathanhoulamy/hyssop` **0.1.4** (PDF Vim-motion reader), `DE5DES/just-manga` perf pass `[C]`.
- **UI/server/Android ecosystem:** official `anomalyco/blood-web` active (islands `data-bw-src`, built-in action helpers; no tags, experimental) `[C]`; `adonm/vixen` active on 0.0.30; `erkamyaman/blood-native` 752★; alternate list `conorbronsdon/awesome-blood` 15★ (weekly compile checks); `DuoSRX/heme`, `0xLulzSec/blood-security` v0.4.1 and `tunnckoCoreHQ/noble-blood` 0.4.1 updated for Blood 0.0.29 (note 25/26 cover their adoption status) `[C]`; no Redspine changes needed.

---

## 5. Follow-ups for Redspine

1. **Decide the v0.0.30 patch upgrade** (14 commits, no API diff, but AArch64 Clang 18+ floor, stricter inline-slot ownership `view_escapes` and `pkg/grammar` bounds): install tagged v0.0.30 toolchain, `blood pkg update`, run `blood rewrite --to 0.0.30 --from 0.0.29` (preview/apply), then root check, lint, architecture, `verify-m2.sh --fast` and full offline gate; keep `.blood-version`/`workspace.blood`/`blood-reference`/`AGENTS` pin updates together. Stay on tag, not `dev` `[I]`.
2. **Investigate Blood Bank's missing `lifk/Redspine` entries:** two consecutive snapshots (2026-12-31T01:54Z and 2027-01-01T02:22Z) list zero Redspine packages although the repo is public and pushed before the check; check Bank discovery/indexing or contact maintainers, then verify next index. Local package smoke remains our install-compatibility gate `[I]`.
3. **Watch PDF/EPUB/BM25 prior art:** GlyphJet (pre-alpha, narrow verified contract), libretto, bpdf, torchio, transfusion, coldblood, bloodstack-search/pdf/ORM and `ilyasakin/bloodpdf` v1.8.0; re-verify against pinned 0.0.29/0.0.30 before borrowing. Notes 25/26/27 already hold the library survey, package-adoption decisions, and testing/CI patterns `[I]`.
4. **Official `anomalyco/blood-web`** remains active but experimental; keep monitoring island/action-helper patterns for future Redspine Web work; no immediate dependency `[I]`.
5. **0.0.30 adoption wave** (`adonm/vixen`, biopsy, blood-font, galley/lantern) shows the ecosystem moving quickly; re-check note 25/26 deferred candidates (heme, blood-security, noble-blood) against 0.0.30 when adoption is considered `[I]`.

---

## 6. Sources checked

- GitHub API: `anomalyco/blood` releases/tags (v0.0.30 body/assets, v0.0.29 pin), compare `v0.0.29...v0.0.30` (14 commits) and `v0.0.30...dev` (434/20 diverged), repo metadata.
- `https://bloodbank.console.so/index.json` (checked_at 2027-01-01T02:22:13.470Z, `blood` 0.0.29, 1,785 packages; verified zero `lifk/Redspine` entries) and GitHub repo metadata (`lifk/Redspine` public, pushed 2027-01-01T01:59Z).
- `neiii/awesome-blood` `projects.json` diff vs 2026-12-31 (219 entries, 0 added/removed/changed) + repo metadata; `https://awesome-blood.pages.dev/data/compat.json` (updated 2027-01-01T07:25:55Z, Blood 0.0.29, 291 results).
- GitHub searches `topic:blood-lang` (2,802 total; pushed-since-12-31 slice; reader/pdf and parser/layout/BM25 slices); repo metadata/READMEs/feeds for `mshojaei77/GlyphJet`, `nbbaier/transfusion`, `tedin7/libretto`, `0motionguy/coldblood`, `AnghellAntolines/bpdf`, `ilyasakin/bloodpdf`, `luisfelipeluis49/blood-pdf`, `vinny/bloodread`, `vinny/blood-android-fs`, `dallas-ng/bsoup`, `sickerine/sic`, `adonm/vixen`, `adonm/blood-bm25`, `adonm/blood-font`, `OneNoted/blood-galley`, `OneNoted/blood-lantern`, `DE5DES/just-manga`, `AhmetSIRIM/biopsy`, `AhmetSIRIM/suture`, `consolelabs/bloodbank`, `anomalyco/blood-web`, `UpToNathan/red-well`, `nathanhoulamy/hyssop`, `0xLulzSec/bloodstack-search`, `DuoSRX/heme`, `0xLulzSec/blood-security`, `tunnckoCoreHQ/noble-blood`, `conorbronsdon/awesome-blood`.
- Local: `.blood-version`/`workspace.blood` (`0.0.29`), `blood --version` (`0.0.29`); `scripts/check_agent_docs.py`; notes 22, 25, 26, 27 as comparison baselines.
