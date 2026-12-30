# 19 — Blood ecosystem update 2026-12-30

**Date:** 2026-12-30  
**Scope:** daily Redspine check: latest Blood release/tag vs `.blood-version`, community/ecosystem changes since [note 17](17-blood-ecosystem-2026-12-29.md), and new/updated Blood skills/docs.  
**Tags:** `[V]` checked via API/local files, `[C]` upstream/README claim not independently re-run, `[I]` recommendation.  
**Baseline:** Redspine pinned to **Blood v0.0.26** when this note was first written; latest published release was **v0.0.27** (note 18 is the separate Android performance survey). **Late update:** Blood **v0.0.28** was released later on 2026-12-30 and applied together with v0.0.27 in M60 — see §6.

---

## 1. Bottom line

- **Blood v0.0.27 is released** (2026-12-30T03:19:07Z, tag commit `635fdfc3`), **1,102 commits ahead of v0.0.26**. Redspine still pins **v0.0.26**, so an upgrade is available but **not yet applied** `[V]`.
- v0.0.27 is a substantial release: explicit **`tls.Tls` / `crypto.Crypto` capabilities** across networking/auth packages, 8 new MCP packages (128 first-party packages total), pure-Blood `pkg/text/font` and Parquet writer, bsqlite in-memory open/export, `std.Box` linear values, service-op defaults, and 41 removed / 297 changed signatures `[V]`.
- **Recommended action:** plan a dedicated v0.0.26 → v0.0.27 upgrade (toolchain/deps, add root `Grant.source:`, run `blood rewrite --to 0.0.27 --from 0.0.26` then `--apply`, wire TLS/crypto backends, then full tests/Android suites); keep v0.0.26 as rollback `[I]`.
- **Community:** **285 new `topic:blood-lang` repos** since 2026-12-29T08:00Z (topic total **1,739**, 831 repos pushed in the last day); 170 new readme matches; `awesome-blood` unchanged at **204** (`projects.json` identical; README-only push); Blood Bank re-indexed **2026-12-30T01:48:32Z on Blood 0.0.26 with 1,563 packages** (1,447 prior day; 1,091 work / 293 fail / 179 no-install) `[V]`. **Awesome Blood Verified** updated 07:59Z on **0.0.27**: 253 results (122 pass / 92 fail / 33 infra-error / 6 skip), no Redspine entries `[V]`.
- **Blood Bank Redspine status:** six packages **work** — `redspine_android_core`, `redspine_client`, `redspine_egress`, `redspine_metadata`, `redspine_sync_store`, `redspine_web`; `redspine_android` still fails externally on the known `Pdfium` missing `.Unsafe` capability; new **`redspine_cli` is `no-install`** because `packages/cli/package.blood` grants `redspine_metadata` caps beyond its own caps ceiling `[V]`.
- **Skills/docs:** global `blood` skill refreshed from dev to `0.0.27-dev-2026-12-30` (labels its syntax snapshot `v0.0.27`); `docs/agents/blood-reference.md` updated for v0.0.27 `[V]`.

---

## 2. Blood v0.0.27

Release: <https://github.com/anomalyco/blood/releases/tag/v0.0.27>  
Upstream stats at check: **24,955★ / 1,168 forks / 3,977 open issues+PRs**; `v0.0.27...dev` is still ahead (103/39 diverged), and post-release dev replaces the OpenSSL backends with `awslc` v5.19.0-1 (#12067) — stay on tagged v0.0.27.

### Upgrade recipe `[C]`
```sh
blood update
blood pkg update
blood rewrite --to 0.0.27 --from 0.0.26
blood rewrite --to 0.0.27 --from 0.0.26 --apply
```
If the manifest still has `toolchain: "0.0.26"` with root `Grant` entries, add `source:` first and use `BLOOD_TOOLCHAIN=local`; see release `UPGRADE.md` and `api-diff.txt`.

### Key changes / breaking items for Redspine `[C]`
- **Explicit TLS/crypto capabilities:** networking/auth packages declare `needs { tls.Tls }` / `needs { crypto.Crypto }`; main/test picks `tls.Unaudited`, `tls.openssl` (where enabled) or `tls.Disabled`. Removed `http.ClientTls`, `tls.UnauditedStore`, `http.Client.ReactorWithTls`; `jwt` signing/verify and PG SCRAM need `crypto.Crypto`; `tls.io`, `http`, `http.tls`, `grpc`, `otel.grpc`, `pg`, `sql.pg`, `redis`, `ui.terminal` need `tls.Tls`. `tls.Tls` adds server ops + P-384.
- **Manifest/ownership:** root `Grant` requires `source:`; `fork` rejects inner stateful/cleanup-bearing provide layers; repeat-fill constructors require `T: std.Clone`; `std.Box` accepts linear values + `into_inner`; service ops allow default params; `Ffi.archives` pins per-target native archives.
- **HTTP/static:** `http.open_static_file`/`serve_file` return 404 for dot-prefixed segments by default (`.WellKnown`/`.Allow` policies); cross-origin redirects no longer re-attach stripped bearer/default headers.
- **bsqlite/sql.sqlite:** add `.Random` caps; `random()`/`randomblob()` fail `UnseededRandom` until seeded; `OpenBytes`/`export_bytes`; `SqlState` sealed; `Val.JsonText` indexing fix.
- **Std/env/CLI:** `std.bytes.Writer` removed (from v0.0.26), `std.` repeat-fill clone bounds, `std.hot` ABI v2, cache 47 / sig v17 / wire 33; `terminal` LF → Ctrl-J; `yaml` plain ints return `.None` for `as_f64`; `vt` pixel reports 1-based; `wasm32` instances retire after trap; `blood lint` unwired-export checks `pkg/` by default.
- **New:** `pkg/text/font` pure-Blood TTF/OTF parser (incl. cmap 13); `pkg/parquet` writer; 8 `pkg/mcp/*` packages (client/http/oauth/process/skills/events/tasks/testing); bsqlite per-connection seeded ChaCha20.
- **Redspine impact `[I]`:** our vendored Android host/server FFI may need updated TLS wiring if we move to first-party `tls.Tls` (we currently use OpenSSL FFI wrappers and custom backend choices); check root `Grant.source:`, the HTTP static handler dotfile behavior (we already have allowlists), bsqlite `.Random` (server opens DB with sql.sqlite), and MCP packages only if relevant later.

---

## 3. Community/donor changes since note 17

- **Topic total 1,739** (+355 vs note 17; 285 new repos created since 2026-12-29T08:00Z, 831 pushed); `awesome-blood` 204 with zero `projects.json` changes; **Blood Bank 1,563 packages on Blood 0.0.26** (checked 2026-12-30T01:48Z; 1,091 work / 293 fail / 179 no-install) `[C]`. Redspine: six packages **work** (`redspine_android_core`, `redspine_client`, `redspine_egress`, `redspine_metadata`, `redspine_sync_store`, `redspine_web`); `redspine_android` still fails externally (`Pdfium` `.Unsafe`); `redspine_cli` is `no-install` (grants `redspine_metadata` caps beyond `redspine_cli`'s own ceiling) — fix `packages/cli/package.blood` caps. Bank has not re-indexed v0.0.27 yet; **Awesome Blood Verified** is already on 0.0.27 (253 results: 122 pass / 92 fail / 33 infra-error / 6 skip).
- **Parser/layout/BM25/PDF/reader:** new `Blood-Libs/*` suite (2026-12-30) includes `tantivy` (BM25 full-text search), `taffy` (CSS layout), `web-feeds` (RSS/Atom/JSON Feed + robots), `oxc-parser` (JS/TS/JSX), `sqlparser`, `xlsx`, `cel`, `mail-parser` (plus `minijinja`/`acp` noted below), all pure-Blood `caps: []` freestanding wasm32 `[C]`. `ilyasakin/bloodpdf` jumped to 183★ and shipped v1.5.0 today; `luisfelipeluis49/blood-pdf` reached v0.2.15 (12-29) + WebP 0.1.1; `dallas-ng/bsoup` released 0.3.3; `sickerine/sic` shipped v0.1.0-nightly.27 on Blood 0.0.27 `[C]`. Android readers updated for 0.0.27: `vinny/bloodread` v0.3.1 + `blood-android-fs` v0.2.1; `DE5DES/just-manga` v2026.12.29-2310Z; `AhmetSIRIM/biopsy` updated to 0.0.27 (`suture` still 404); `adonm/vixen` active today (no new tag past v0.14.0) `[C]`.
- Notable new projects:
  - [francesco-plt/openpanama](https://github.com/francesco-plt/openpanama) *(MIT)* — config-driven **ebook search in Blood** with mirror fallbacks and live progress; relevant to acquisition/source discovery.
  - [Emmanue707/bloodfile](https://github.com/Emmanue707/bloodfile) *(MIT)* — Android-first streaming compressed-folder file manager powered by Blood; relevant to CBZ/archive/SAF handling.
  - [Zul-Qarnain/blood-cookie](https://github.com/Zul-Qarnain/blood-cookie) *(MIT)* — HTTP cookie parsing/building/cookie-jar; relevant to source HTTP clients.
  - [Yahiaashry/bloodnizer](https://github.com/Yahiaashry/bloodnizer) *(MIT)* — agent skill for incremental app rewrites to Blood, verified against original behavior.
  - [Blood-Libs/minijinja](https://github.com/Blood-Libs/minijinja) *(Apache-2.0)* — pure-Blood Jinja2 template engine, freestanding wasm32; possible template/doc donor.
  - [s-kris/transfuse](https://github.com/s-kris/transfuse) (376★) — native API client (Postman/Bruno import); broad app, not core.
  - Others: `YAN-XBT/bloodtrail`, `ssraavi/venule`, `poise52/bloody-web`, `Blood-Libs/acp`, `WILLFU09/WILLBLOOD`, `jastfan/bloodpdf`, `vinny/blood-iconify`.

---

## 4. Docs & skills

- Refreshed global `blood` skill to **`0.0.27-dev-2026-12-30`**; SKILL.md now labels `v0.0.27`, says run `blood pkg search <kw>` / `blood map --sig` before writing helpers, and includes v0.0.27 docs (MCP/TLS/crypto, font/Parquet, migration notes).
- Official docs/skill changes since 12-29: v0.0.27 migration sheet `UPGRADE.md`, MCP/TLS/crypto docs, Ffi.archives, lint `blood_repo`/lexicon gates, wasm stack size, package/std lookup/repair idioms, guide/skill drift fixes. Post-release dev adds awslc backend docs, signed refinement proofs, more migration notes.
- Community docs/skills: `Yahiaashry/bloodnizer` (MIT), `ItIsCuthNotCup/bloodbag` (Apache-2.0), `falabellamichael/blood-skill` (MIT), `Alyhnte/blood-agent-skill` (MIT) — official skill remains primary; evaluate only if needed.
- **Local reference updated: yes** — `docs/agents/blood-reference.md` now records v0.0.27 release/pending upgrade, breaking items, refreshed skill state, dev-only awslc watchlist.

---

## 5. Follow-ups `[I]`

1. **Plan v0.0.27 upgrade** as a dedicated change; expect TLS/crypto capability wiring and root `Grant.source:`/dependency declaration fallout; run migration, full gate and Android suites; keep v0.0.26 rollback.
2. Audit server/Android/egress code for removed `http.ClientTls`/`tls.UnauditedStore`, HTTP dotfile default, bsqlite `.Random`/seeded random, and `std.bytes.Writer`/generic clone bounds.
3. Watch dev-only `awslc` backend swap (#12067) before deciding on first-party TLS adoption; stay on tagged v0.0.27.
4. Fix `redspine_cli` **Bank no-install**: declare a matching `caps` ceiling in `packages/cli/package.blood` (or align the `redspine_metadata` grants) so the CLI wrapper passes Bank/package smoke; keep `redspine_android`'s external `Pdfium` `.Unsafe` failure documented. Bank had not re-indexed v0.0.27 at check time — expect new signals on the next index/upgrade.
5. Track `openpanama` (ebook source discovery), `bloodfile` (Android archive/SAF), `Blood-Libs/*` (tantivy/taffy/web-feeds/oxc-parser), `ilyasakin/bloodpdf` v1.5.0 and `vinny/bloodread` v0.3.1 as future donors; re-check Blood Bank after the next Redspine push/upgrade.

---

## Sources checked

- GitHub API: `anomalyco/blood` releases/tags/compare v0.0.26...v0.0.27 and v0.0.27...dev; release body/UPGRADE highlights; dev commits since 2026-12-30T03:19Z; `skills/blood` + `docs/guide` commits since 2026-12-29.
- GitHub search `topic:blood-lang created:>2026-12-29T08:00Z` (285), `"blood-lang" in:readme` new (170); repo metadata/licenses for listed projects.
- `neiii/awesome-blood` projects.json (204); Blood Bank index (checked 2026-12-30T01:48:32Z, Blood 0.0.26, 1,563 packages).
- Local skill refresh from dev to `~/.config/opencode/skills/blood/` (`0.0.27-dev-2026-12-30`); updated `docs/agents/blood-reference.md`.
- Topic total **1,739** / pushed-since-12-29 slice; `https://awesome-blood.pages.dev/data/compat.json` (updated 2026-12-30T07:59Z, Blood 0.0.27, 253 results); repo metadata/READMEs/feeds/releases for `Blood-Libs/*`, `ilyasakin/bloodpdf`, `luisfelipeluis49/blood-pdf`, `dallas-ng/bsoup`, `sickerine/sic`, `vinny/bloodread`, `vinny/blood-android-fs`, `DE5DES/just-manga`, `adonm/vixen`, `AhmetSIRIM/biopsy`, `consolelabs/bloodbank`.
- Local manifests: `.blood-version`/`workspace.blood` (`0.0.26`), `blood --version` (`0.0.26`), `packages/cli/package.blood` and `packages/metadata/package.blood` capability grants.

---

## 6. Late update — Blood v0.0.28 released and applied (2026-12-30, M60)

- **v0.0.28 released** 2026-12-30T09:29:24Z (tag commit `c3b7430d145ebedb7248e0b92a86780d14c8c211`). It removes `crypto.openssl`/`tls.openssl` and replaces them with pinned AWS-LC `crypto.awslc`/`tls.awslc` (AWS-LC v5.19.0-1 + Argon2, TLS 1.3 server; offline archive fetched on first target build), adds smooth wheel-notch scrolling/word-boundary punctuation, otel User-Agent, and 4 removed/3 changed/46 added public symbols (see release `UPGRADE.md`).
- **M60 applied v0.0.26 → v0.0.28 directly**: toolchain/lock/tag bump, root `Grant.source: .Blood`, `.Random` caps/grants/test providers for `sql.sqlite`/`bsqlite`, illegal inner `sql.sqlite.Open` provide fix, refreshed vendored Android host/headers (a11y announce, `blood_ui_field_offsets` fallback) preserving Redspine gesture/texture/text hooks. Redspine's egress OpenSSL FFI was kept (no direct tls/crypto package swap).
- **Community follow-ups adopted:** source endpoint `fallback_urls` mirror fallback with allowlist validation/aggregated errors (`openpanama`), persistent per-source Cookie jar from Set-Cookie across redirects cleared on delete (`blood-cookie`), sibling combinators + structural pseudo-classes + `:not()` in the HTML selector engine (`bsoup` v0.3.3), ComicInfo `Publisher` + BMP dimension sniffing (`bloodread`/`bloodfile`), and explicit `caps`/`test_caps` in `packages/cli/package.blood` to fix the Bank no-install.
- **Verification:** `blood check` OK; server **77/77** (sources 19/19, sources_html 19/19, source_cookie 3/3, CBZ 4/4, API 22/22), client **150/150**, sync-store **11/11**, egress **4/4**, metadata **8/8**, live suites **78/86/120/33**, TLS **21/21**, backup **26**, Calibre **3 works**, web smoke OK, offline gate **PASS=20 FAIL=0**, full gate with Android **PASS=22 FAIL=0**, Android core **56/56**, APK 0.2.163 SHA-256 `7c294c359855e8e90b1673bf4c11ea6613371e03640cb2c8ba92a105057b9b9d`. See [M60](../measurements/M60-blood-0.0.28-upgrade-community.md).
- **Still open from this note:** RSS/Atom/JSON Feed discovery (`web-feeds`), source cookie inspection/clear UI, richer source diagnostics, archive/SAF donor pieces from `bloodfile`/`bloodread`, and Bank re-index to confirm `redspine_cli`/`redspine_android`.
