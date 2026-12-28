# 16 — Blood ecosystem update 2026-12-28

**Date:** 2026-12-28  
**Scope:** daily check for Redspine: latest Blood release/tag and changes since `.blood-version`, Blood Bank/awesome-blood/topic movement since [note 15](15-blood-ecosystem-2026-12-27.md), and new/updated projects relevant to parser/layout/BM25, reader, UI, Android, server and packaging.  
**Tags:** `[V]` locally verified/read here, `[C]` upstream/API claim not independently re-run, `[I]` recommendation.  
**Baseline:** Redspine pinned to **Blood v0.0.25** (`.blood-version`; local compiler `blood 0.0.25 (store vintage #e480e909)`; upgraded 2026-12-27, M41). Latest published release is still **v0.0.25**; **v0.0.26 release prep is on `dev`**.

---

## 1. Bottom line

- **No new Blood release or tag since v0.0.25** (2026-12-27T06:47:00Z, target commit `427981f4d5a53da52eaa1f70b75170bd23c2de46`); the v0.0.26 release endpoint is still 404 and `tags` latest is v0.0.25 `[C]`. Redspine's pin is current.
- **v0.0.26 is in release prep on `dev`**: commit `3b4f9ddc881278ff2618baa9896b938a71a61aa6` (`release: prepare v0.0.26 (#10502)`, 2026-12-28T04:58:43Z) bumps compiler versions and adds `releases/pending/v0.0.26.md`. Those pending notes list **breaking changes** and a `blood rewrite --to 0.0.26 --from 0.0.25` path `[C]`. GitHub compare `v0.0.25...dev` reports diverged: 1,743 commits ahead on `dev` / 60 on the tag side; `dev` tip pushed 2026-12-28T07:57:55Z `[C]`. Treat 0.0.26 changes as draft until the tag and release are published; stay on tagged v0.0.25 `[I]`.
- **Blood Bank re-indexed against Blood 0.0.25** at 2026-12-28T00:45:17Z with **1,352 packages** (1,219 on 0.0.24): **968 works / 195 fails / 189 no-install** `[C]`. **The `redspine_sync_store` follow-up is resolved**: `redspine_sync_store`, `redspine_android_core`, `redspine_client` and `redspine_web` all **work**; `redspine_android` still **fails** externally on the known `Pdfium` provider missing `.Unsafe` capability (`abi.blood:2557:13`).
- **`neiii/awesome-blood` grew to 204 entries** (from 190; +14), pushed 2026-12-27T15:18Z: Programs 103 / Libraries 74 / Tooling 13 / Resources 10 / Articles 4 `[C]`. Relevant additions are `graphql-blood`, `blood-vad`, `blood-supercluster`, and the **Awesome Blood Verified** compatibility-matrix resource; most other additions are CLI/tray/game apps.
- **GitHub `topic:blood-lang` is now 1,121 repositories** (up from 909 in note 15) `[C]`. Most directly relevant new project: **`vinny/bloodread`** — a new Blood 0.0.25 Android reader for CBZ/ZIP comics, PDF and EPUB that already ships a signed `arm64-v8a` APK (v0.1.0). Also new/active: `dallas-ng/bsoup` (HTML/XML parser port), `sickerine/sic` (Meilisearch-compatible search engine), `adonm/blood-web` tags up to v0.14.0, and `ilyasakin/bloodpdf` / `six-tech/BTaffy` on the layout/PDF side.
- **Reader/layout/PDF:** `luisfelipeluis49/blood-pdf` has no new tag after v0.2.13 (2026-12-27T02:33Z); `adonm/blood-bm25` and `adonm/blood-font-raster` bumped to Blood 0.0.25 on 12-27, and `OneNoted/blood-galley` / `blood-lantern` took the newest packages `[C]`.
- **Today's action for Redspine:** none on the toolchain — stay on v0.0.25 and watch for the v0.0.26 tag; the Bank sync-store item can be closed `[I]`.

---

## 2. Blood release and v0.0.26 preparation

- Latest published release: **v0.0.25** — <https://github.com/anomalyco/blood/releases/tag/v0.0.25>; no v0.0.26 release/tag as of 2026-12-28T08:01Z `[C]`.
- Default branch is `dev`. Release-prep commit `3b4f9ddc881278ff2618baa9896b938a71a61aa6` (2026-12-28T04:58:43Z, `release: prepare v0.0.26 (#10502)`) changed compiler/rewrite version tests, `compiler/drive_core/toolchain/dispatch.blood`, `compiler/ir/version.blood`, and added `releases/pending/v0.0.26.md` `[C]`.
- Pending **v0.0.26** note (draft, read from `dev` at 2026-12-28T08:02Z) `[C]`:
  - Upgrade flow: `blood pkg update`, then `blood rewrite --to 0.0.26 --from 0.0.25`, then `--apply`; dep/cap edits and enum variants still manual, with `api-diff.txt`.
  - Breaking/behavior changes called out: **silent pattern change #7118** (`{ CONST }` in struct/variant patterns now always binds a local; write `{ CONST: CONST }` to match a const/unit variant); **`wyhash`/`WyHash` digest changes on non-zero input and `kv` SST v4 rejects v3 (#9953)**; dropped `std.bytes.Writer` (#8654), `std.Storable` on 13 generic fns, `blood daemon`/daemon env (#9314); several enum/package removals and renames (`otel.http`, `terminal`/`tui` `Env` requirements, `ColorDepth`, `TextAlign`, `image.{Tga,Tiff}` added, `Compression.None` → `Identity`); min pin 0.0.26, `CACHE_FORMAT` 43, `WIRE_VERSION` 32, `FORM_VERSION` 5, `hot_state_abi` v13.
  - Highlights: `tls.Tls` / `crypto.Crypto` / `tls.openssl` (Linux OpenSSL 3 client), redacted JSON/`Show`, Brotli, OTLP/gRPC, `Image16`/TGA/TIFF, `f64` math, `NonEmptyVec`, `Option.cloned`, `Bytes.with_vec`, `pkg search`, auto-fetch deps, `--pass drop-batches`.
- Recent `dev` changes since v0.0.25 (representative, not exhaustive): UI glyph/line-height/wrapped-text alignment (#10486), **fling owner scoping / stop-tap order / wheel resets (#10466)**, Android scroll-range bounds (#10435), card `group_alpha` / sealed `Shown` card slots, IME/Ctrl key fixes, pure-Blood `f64_to_f16_bits`, OpenSSL 3 TLS backend and linear client TLS handle, `otel.http` exporter, `bsqlite` WAL/Inf parsing fixes, `std/hash` + `kv` WYH1/WYP1 fix (#9953), SIMD/intrinsic additions `[C]`. Redspine's vendored Android host has local fling/text hooks, so re-check those against the final v0.0.26 release.

---

## 3. Blood Bank and ecosystem stats

| Source | Current status | Change / implication for Redspine |
|---|---|---|
| [Blood Bank index](https://bloodbank.console.so/index.json) | checked **2026-12-28T00:45:17Z** on **Blood 0.0.25**, **1,352 packages** (968 works / 195 fails / 189 no-install) | +133 packages and moved from 0.0.24 to 0.0.25 vs note 15 |
| `lifk/Redspine` in Bank | `redspine_android_core` (0.3.0), `redspine_client` (0.2.0), `redspine_sync_store` (0.2.0), `redspine_web` (0.2.0) **work**; `redspine_android` **fails** externally | **`sync_store` fixed/confirmed** on 0.0.25; only the known `Pdfium` `.Unsafe` failure remains |
| `neiii/awesome-blood` | **204 entries** (103/74/13/10/4); pushed 2026-12-27T15:18Z | +14 entries vs note 15's 190; see §4 |
| [Awesome Blood Verified](https://awesome-blood.pages.dev/data/compat.json) | updated 2026-12-27T16:17Z on Blood 0.0.25; **224 repo results** (128 pass / 63 fail / 30 infra-error / 3 skip) | New community `blood check` compatibility matrix; **no Redspine entries** |
| GitHub `topic:blood-lang` | **1,121** repos | +212 vs note 15's 909; continuing rapid growth |
| `consolelabs/bloodbank` | pushed 2026-12-28T00:45:59Z | Bank index refresh |
| `adonm/blood-web` | tags up to **v0.14.0** (commit at 2026-12-28T07:05Z); main pushed 2026-12-28T07:05Z; GitHub Releases API latest still **v0.9.0** | Active Web Runtime work: WPT CSS/Fetch/Encoding/WebCrypto, Test262 ES2025-core fixes, GC write barriers, Bloodwright Direct-CDP, `f64_to_f16_bits`; watch, not an EPUB engine yet |
| `luisfelipeluis49/blood-pdf` | latest tag still **v0.2.13** (2026-12-27T02:33Z); last push 12-27T02:43Z | No new PDF release since note 15 |
| `adonm/blood-bm25`, `blood-font-raster` | upgraded to Blood **0.0.25** on 2026-12-27 (09:32-09:33Z) | Kept current; no new tagged feature noted |
| `OneNoted/blood-galley`, `blood-lantern` | "newest Blood" package refresh 2026-12-27T08:16Z | Kept current with 0.0.25 |

---

## 4. New/updated projects relevant to Redspine

- **`vinny/bloodread` — new Android reader (2026-12-28)** `[C]`: lightweight Blood 0.0.25 app for **CBZ/ZIP (with ComicInfo.xml), PDF and EPUB**; uses `blood-android-fs` v0.2.0, Storage Access Framework folder access, Android `PdfRenderer`, EPUB container/OPF spine with `StaticLayout` pagination, Light/Dark/OLED themes, host-side tests, no-Gradle APK build script, signed `arm64-v8a` APK; latest release **v0.1.0** (2026-12-28). Closest direct Blood Android-reader reference to study for layout/SAF/APK patterns (no dependency; differs from Redspine's server-backed model).
- **`dallas-ng/bsoup`** `[C]`: Beautiful Soup 4 + Soup Sieve port in pure Blood (no capabilities), HTML/XML parsing/search/edit; claims >100x Beautiful Soup speed and Blood 0.0.25 support; useful parser reference for provider metadata HTML / XML feeds if needed.
- **`sickerine/sic`** `[C]`: experimental Meilisearch-compatible search engine in Blood with full-text, vector and hybrid search; no release and unstable file format; benchmark/conformance claims (1,172/1,179 Meilisearch tests, 1,763/1,765 JS SDK tests). Search/BM25-adjacent reference only.
- **`adonm/blood-bm25`** `[C]`: BM25 index library; description lists Roaring bitmaps, positional phrase/slop, prefix/fuzzy, and Zstd segments; latest commit is the 0.0.25 dependency bump. Keep as the BM25 reference.
- **`ilyasakin/bloodpdf` / `six-tech/BTaffy`** `[C]`: new pure-Blood HTML5+CSS3→PDF 1.7 experiment (`bloodpdf`) and a CSS layout engine port of Taffy v0.17.0 (`BTaffy`, Flexbox/Grid/Block/Float); layout/PDF watchlist only.
- **awesome-blood additions** `[C]`: `graphql-blood` (experimental typed GraphQL server lib with DataLoader/HTTP routing), `blood-vad` / `blood-supercluster` (npm/WASM-compatible Blood ports), `rook` (Starship-compatible shell prompt with TOML config), `runut` (JSON/logfmt failure grouping), plus Windows utilities/demos and Hindi course. **Awesome Blood Verified** is a CI matrix running `blood check` on public Blood repos against latest Linux x86_64 release, with open JSON.
- **Android tooling:** `AhmetSIRIM/biopsy` active 2026-12-28T07:21Z (PRs for safer-project, vulnerability guidance, Java major bump); **`AhmetSIRIM/suture` now returns 404** (was listed in note 15) — do not plan on it.
- **Other topic traffic** `[C]`: `turdutra/venna` (self-hosted feed reader), `Dukko/bleedr` (RSS reader), `adonm/blood-xlsx` (xlsx reader/writer), `TON14/blood-ktx` / `blood-gltf` (texture/glTF parsers), `AsterFlow/url-ast`, `paralin/s2replay`, `tanishq-kumar/stratum` (graph layout) — mostly adjacent experiments.

---

## 5. Follow-ups for Redspine

1. **Stay pinned to Blood v0.0.25** until v0.0.26 is tagged/released; then read the final release note and upgrade on a dedicated branch. Start the checklist now from the pending note: dry-run `blood rewrite --to 0.0.26 --from 0.0.25`, audit for `{ CONST }` pattern matches (#7118), `std.bytes.Writer`, generic `std.Storable` uses, `ui`/`terminal`/`tui` API moves, and `wyhash`/`kv` SST v4 impact; re-run root check, tests, Web smoke, Android UX and package smoke.
2. **Close the Bank `redspine_sync_store` follow-up**: now **works** on 0.0.25. Keep `redspine_android`'s external `Pdfium` `.Unsafe` failure documented as a known Bank limitation (local package smoke 4/4 and signed APK build pass).
3. **Watch the new references:** `vinny/bloodread` for Android reader/SAF/APK structure, `bsoup` for HTML/XML parsing, `sic`/`blood-bm25` for search/BM25 patterns, `adonm/blood-web` v0.14.0+ for HTML/CSS runtime progress; none is a dependency today.
4. **Ecosystem hygiene:** drop `AhmetSIRIM/suture` (404); keep `biopsy` on the APK-inspection watchlist; note `awesome-blood` and its Verified matrix as discovery/CI-compatibility inputs.
5. Re-check the next daily pass for the v0.0.26 tag/release; do not adopt post-release `dev` commits.

---

## 6. Sources checked

- GitHub API: `anomalyco/blood` releases/tags, compare `v0.0.25...dev`, commits on `dev` since 2026-12-27T06:47Z, commit `3b4f9ddc8812`; raw `releases/pending/v0.0.26.md`.
- `https://bloodbank.console.so/index.json` (checked_at 2026-12-28T00:45:17.554Z, `blood` 0.0.25, 1,352 packages) and `lifk/Redspine` entries.
- `neiii/awesome-blood` git history/projects.json (204 entries, pushed 2026-12-27T15:18Z); `https://awesome-blood.pages.dev/data/compat.json` (updated 2026-12-27T16:17Z, Blood 0.0.25, 224 results).
- GitHub search `topic:blood-lang` (1,121 total, updated slice) and targeted keyword results; repo metadata/READMEs/feeds for `vinny/bloodread` (release v0.1.0), `dallas-ng/bsoup`, `sickerine/sic`, `adonm/blood-bm25`, `adonm/blood-font-raster`, `OneNoted/blood-galley`, `OneNoted/blood-lantern`, `adonm/blood-web` v0.14.0 tag, `luisfelipeluis49/blood-pdf`, `AhmetSIRIM/biopsy`, `AhmetSIRIM/suture`, `ilyasakin/bloodpdf`, `six-tech/BTaffy`, `consolelabs/bloodbank`.
