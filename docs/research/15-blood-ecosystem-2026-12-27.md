# 15 — Blood ecosystem update 2026-12-27

**Date:** 2026-12-27  
**Scope:** daily check for Redspine: latest Blood release/tag and changes since `.blood-version` (v0.0.23), Blood Bank/awesome-blood/topic movement since [note 13](13-blood-ecosystem-2026-12-26.md) and [note 14](14-blood-ui-patterns-2026-12-26.md), and new/updated projects relevant to parser/layout/BM25, reader, UI, Android, server and packaging.  
**Tags:** `[V]` locally verified/read here, `[C]` upstream/API claim not independently re-run, `[I]` recommendation.  
**Baseline:** Redspine pinned to **Blood v0.0.23** (`.blood-version`; local compiler `blood 0.0.23`). Latest release is **v0.0.25**.

---

## 1. Bottom line

- **Blood v0.0.25 is released** (2026-12-27T06:47:00Z, commit `427981f4d5a53da52eaa1f70b75170bd23c2de46`), a targeted patch from v0.0.24 with 29 commits and **no new breaking changes**; it fixes five regressions/bugs found after v0.0.24, including the v0.0.24 ownership false `view_escapes` regression (#8147/#8021), cold-check performance (#8148), test capability derives (#8143), ThinLTO cold trap globals (#8352), batched query layout/header demands (#8367), and the release API-diff baseline (#8331) `[C]`.
- For Redspine, the upgrade target is now **v0.0.25** rather than v0.0.24. Upgrading from 0.0.23 still uses the v0.0.24 migration rules (`blood rewrite --to 0.0.24 --from 0.0.23`); 0.0.25 adds fixes only and can be pinned after those rules (or `blood update` from 0.0.24) `[C]`. Keep 0.0.23 pinned until the dedicated migration/upgrade lands `[I]`.
- **Blood Bank** re-indexed against **Blood 0.0.24** at 2026-12-27T00:32:59Z with **1,219 packages** (up from 1,001 in note 13's 2026-12-26T00:39Z snapshot on 0.0.23). Redspine: `redspine_android_core`, `redspine_client`, `redspine_web` **work**; `redspine_android` still **fails** on the known `Pdfium` `.Unsafe` capability; `redspine_sync_store` now **fails** under 0.0.24 with `view_escapes` at `src/persist.blood:520` (it worked under 0.0.23 in note 13) `[C]`.
- **`neiii/awesome-blood` remains at 190 entries** (94 Programs / 71 Libraries / 13 Tooling / 8 Resources / 4 Articles), last pushed 2026-12-26T18:49Z — unchanged since notes 13/14 `[C]`.
- GitHub `topic:blood-lang` is now **909 repositories** (836 in note 14, 829 in note 13), with 291 updated since 2026-12-26T18:00Z and 533 created since 2026-12-24 `[C]`. Most growth is adjacent tooling/apps; relevant new items below are Android APK tooling (`biopsy`, `suture`), HTTP/UI/query experiments, and continued PDF/layout releases.
- **Reader/layout:** `luisfelipeluis49/blood-pdf` released **v0.2.13** on 2026-12-27 with automatic hyphenation (45 languages via `@pdfs/blood-pdf-hyphens`), AVIF assets, COLR v1/CBDT colour fonts, variable-font/harfbuzz improvements, and **98.1% word placement** across 46 real pages (up from 96.3%); `blood-bm25`, `blood-font-raster`, `blood-galley` and `blood-lantern` bumped to Blood 0.0.24 `[C]`.
- **No new action needed for Redspine v1 immediately**, except keeping the v0.0.25 upgrade on the dedicated migration list and watching the new `redspine_sync_store` ownership failure when bumping `[I]`.

---

## 2. Blood release v0.0.25

Release: <https://github.com/anomalyco/blood/releases/tag/v0.0.25> (published 2026-12-27T06:47:00Z; target commit `427981f4d5a53da52eaa1f70b75170bd23c2de46`).  
Compare: `v0.0.23...v0.0.25` **1,055 commits ahead** (vs 1,026 for v0.0.24); `v0.0.24...v0.0.25` **29 commits ahead** `[C]`.  
Linux x86-64 archive SHA-256: `0c5e90877eda2a174500dbe02f37b35b0c5e771a7e60919b3eb42cb517fd7e84` `[C]`.

Fixes in v0.0.25:
- Ownership: stops open slot stores from walking through view handles, fixing false `view_escapes` on loop-body temporary `?` values when upgrading from v0.0.23 (#8147/#8021).
- Ownership: reuses `TypeMemo` and skips clean parameters in `flow_write_rebound`, fixing the v0.0.24 cold-check slowdown (#8148).
- Capabilities: honors sibling writer package `test_caps` for derives from `test_deps` (#8143).
- LLVM/ThinLTO: keeps cold trap-section globals and location strings eligible for cross-module import (#8352).
- Query/check: batches layout and header access demands with callee loans, avoiding quadratic `blood check` work on default-bearing items/nominals (#8367).
- Release tooling: API-diff baseline resolves from the latest published stable release older than the target (#8331); README/metadata wording and website updates.

Main moved after the release through 07:42Z (e.g. `bsqlite` rowid seeks for IN/OR equality, host private cache directory sharing, UI/a11y checked overrides/ranges); stay on tagged v0.0.25 rather than post-release dev commits `[C]`.

---

## 3. Blood Bank and ecosystem stats

| Source | Current status | Change / implication for Redspine |
|---|---|---|
| [Blood Bank index](https://bloodbank.console.so/index.json) | checked 2026-12-27T00:32:59Z on **Blood 0.0.24**, **1,219 packages** | +218 vs note 13's 1,001 (0.0.23); Bank now validates against 0.0.24 |
| `lifk/Redspine` in Bank | core/client/web **work**; android **fails** (`Pdfium` `.Unsafe` capability, known); sync-store **fails** `[access] view_escapes` at `src/persist.blood:520` | New signal before upgrading: Bank's 0.0.24 check exposes borrowed `row` view reuse in `load_pull_page` (`op_id: row.op_id` etc.); v0.0.25 fixes a different false-positive path, so verify/fix with `.clone()` during upgrade |
| `neiii/awesome-blood` | **190 entries** (94/71/13/8/4); pushed 2026-12-26T18:49Z | Unchanged since notes 13/14 |
| GitHub `topic:blood-lang` | **909** repos; 291 updated since 12-26T18:00Z; 533 created since 12-24 | Continuing rapid growth; most new repos are small apps/tools |
| `consolelabs/bloodbank` repo | pushed 2026-12-27T00:33Z | Bank index refresh |
| `adonm/blood-web` | pushed 2026-12-27T02:51Z; latest release still **v0.12.0** (12-25; WPT 83.9%) | No new tagged release; keep watching for EPUB/HTML engine work |
| `adonm/blood-bm25`, `blood-font-raster`, `OneNoted/blood-galley`, `blood-lantern` | pushed 2026-12-26T23:40-23:42Z with **Blood 0.0.24** dependency upgrades | Ecosystem moving to 0.0.24; no new baseline issues noted |
| `luisfelipeluis49/blood-pdf` | **v0.2.13** released 2026-12-27T02:33Z; `v0.2.12` same day; `photos-v0.1.0` | See §4; strongest new parser/layout/PDF work |

---

## 4. New/updated projects relevant to Redspine

- **`luisfelipeluis49/blood-pdf` v0.2.13** (`[C]`): adds automatic hyphenation for 45 languages through `@pdfs/blood-pdf-hyphens` with `{ hyphenate, tagged: true }`, AVIF image package, COLR v1/CBDT colour emoji fonts, variable-font axes/harfbuzz, SVG gradients/spreadMethod, and improved word placement (**98.1%** on 46 real pages, up from 96.3%/94.9%). Relevant to future PDF layout/text/line-breaking evaluation, not a dependency now.
- **`AhmetSIRIM/biopsy`** (created 12-26, pushed 12-27, Blood shell tool, `[C]`): fast APK inspection with the commands/output of `apkanalyzer` in one small program. Could help audit APK size/manifest/resources in Redspine release checks.
- **`AhmetSIRIM/suture`** (created 12-26, pushed 12-27, `[C]`): aligns, signs and checks APKs with one small program, written in Blood. Watch for compatibility/needs before adopting; our stable debug keystore signing script remains the source of truth.
- **`psnwd/vein`** (new 12-26, 5★, `[C]`): HTTP framework for Blood with typed binding, middleware, streaming, SSE/WebSockets. Server-adjacent experiment; Redspine's server is already self-hosted Blood/bsqlite — evaluate only if it offers streaming/SSE patterns.
- **`voidfab/bloodmagic`** (8★, active 12-27, `[C]`): GPU/UI library with plugin architecture, single-source shaders and zero-import wasm/wgpu playgrounds; relevant UI GPU experiment but separate from `pkg/ui`.
- **`dzmitrys-dev/linq-blood-lang`** (new 12-26, 1★, `[C]`): LINQ-style queries and typed SQL builder; server/query adjacent.
- **`grisetio/blood-nix`** (29★, active 12-27, `[C]`): Nix packages/modules/templates/hermetic builder for Blood; packaging/CI option if Nix adoption ever matters.
- **`luizsdev/BloodKit`** (new 12-27, 5★, `[C]`): directory of 50 Blood projects/native packages across Node/Python/C; discovery resource rather than a dependency.
- **`OneNoted/blood-galley` / `blood-lantern` / `blood-bm25` / `blood-font-raster`**: 0.0.24 dependency bumps; continue tracking as parser/layout/search references, no API/behavior break reported.

---

## 5. Follow-ups for Redspine

1. **Upgrade commit target v0.0.25** (keep pinned at 0.0.23 until then): bump `.blood-version`/locks to 0.0.25, run 0.0.24 rewrite rules first (`pkg update`, `blood rewrite --to 0.0.24 --from 0.0.23`, apply), then resolve 0.0.24 ownership fallout. Expect the sync-store `persist.blood:520` borrowed `row`/returned struct to require `.clone()` (or confirm v0.0.25's loop-body fix covers it); re-run core/client/web/Android tests and emulator UX.
2. **Blood Bank external status**: `redspine_sync_store` now joins `redspine_android` as a Bank failure against 0.0.24. Fix both (or document the external-check limitation) before/with the upgrade; verify core/client/web still index as working after push.
3. **Watch parser/layout/PDF track**: Blood-pdf v0.2.13 hyphenation/AVIF/colour-font work is the main new layout reference; revisit if Redspine adds PDF hyphenation or richer PDF text layout.
4. **Android APK tooling watch**: `biopsy`/`suture` are small enough to evaluate for CI APK inspection/signing checks; no need to replace current `build-apk.sh`/stable keystore.
5. Stay on tagged **v0.0.25**, not post-release `main` commits; re-check next daily pass.

---

## 6. Sources checked

- GitHub API: `anomalyco/blood` releases (v0.0.25/v0.0.24 bodies/assets), `compare/v0.0.23...v0.0.25`, `compare/v0.0.24...v0.0.25`, `commits?per_page=5`.
- `https://bloodbank.console.so/index.json` (checked_at 2026-12-27T00:32:59.111Z, Blood 0.0.24, 1219 packages) and Redspine entries `lifk/Redspine/...`.
- `neiii/awesome-blood` `projects.json` (190 entries/categories) and repo/commits API (last push 2026-12-26T18:49:23Z).
- GitHub repository metadata/commits/releases for `adonm/blood-web`, `luisfelipeluis49/blood-pdf` (v0.2.13/v0.2.12/photos-v0.1.0), `adonm/blood-bm25`, `consolelabs/bloodbank`, `adonm/blood-font-raster`, `OneNoted/blood-galley`, `OneNoted/blood-lantern`, `AhmetSIRIM/biopsy`, `AhmetSIRIM/suture`, `psnwd/vein`, `voidfab/bloodmagic`, `dzmitrys-dev/linq-blood-lang`, `luizsdev/BloodKit`.
- GitHub search `topic:blood-lang` (909 total; updated/created slices) and targeted keyword scan.
