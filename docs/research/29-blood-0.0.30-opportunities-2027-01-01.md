# 29 — Blood 0.0.30 and community simplification/performance opportunities

**Date:** 2027-01-01  
**Scope:** Upgrade Redspine to Blood v0.0.30 and re-scan first-party/community Blood packages for simpler code, smaller dependencies, and measurable performance wins; record what was adopted in M69–M70 and what remains as ranked follow-up work.  
**Tags:** `[V]` locally verified/run here, `[C]` upstream/API claim, `[I]` recommendation.  
**Baseline:** Redspine applied v0.0.30 in M69 (previous pin v0.0.29); package lock refreshed to tag `c28f09053cb2`, no public std/pkg API changes (api-diff 0/0/0).

## 1. Bottom line

- **Blood v0.0.30 is current and applied.** The release is a 14-commit compiler/toolchain/package fix release over v0.0.29 (no API changes). The local toolchain is now `blood 0.0.30 (#b47e811c, store vintage #0a10e4f8)`; `package.lock` pins all 25 Blood packages at `c28f09053cb2`. No source migration or ownership rewrite was required for Redspine `[V]`.
- **The best immediate wins came from first-party packages already present in the toolchain, not new third-party dependencies:** remove the 5,810-line vendored `blood_html` package in favor of first-party `pkg/html.parse` (M70); replace the hand-rolled linear-scan JS HTTP cache with `pkg/cache.Cache` (O(1) LRU + weighted cap + per-entry TTL); replace custom server/CBZ entity decoders with `pkg/html.decode_entities`; throttle source-image cache pruning and batch source-library lookups `[V]`.
- **No new community dependency is worth adopting blindly.** `Blood-Libs/html5` v0.1.0 and `jamesward/blood-html` 0.1.0 both compile and pass their suites on 0.0.30 and are strong candidates to replace the remaining ~1,200-line custom HTML parser/selector engine, but that is a fixture-parity prototype. `heme`, `bloodstack-*`, `blood-bm25`, `bloodstack-search`, `blood-security`, `noble-blood`, and `tls.awslc`/`crypto.awslc` are rejected/deferred for now (reasons below).
- **Highest-value remaining Redspine performance work is local, not a package swap:** push catalog filters/search into SQL (eliminate full-catalog scans + N+1), reuse compiled PsychoScript bytecode/CodeStore across source calls, remove per-frame client clones/HTML stripping, migrate hot raw SQL calls to cached prepared statements, and single-flight concurrent source-image misses `[I]`.

## 2. Ecosystem snapshot (2027-01-01)

| Source | State | Implication |
|---|---|---|
| `anomalyco/blood` | v0.0.30 tag `c28f09053cb2` released 2027-01-01T02:42:17Z; latest release `[V]` | Upgraded M69; stay on tagged v0.0.30 (post-release `dev` has 434+ commits) |
| Blood Bank index | 1,785 packages on 0.0.29 (1,212 works / 327 fails / 246 no-install), checked 2027-01-01T02:22Z `[C]` | `lifk/Redspine` still absent (third snapshot); investigate Bank discovery, not a build blocker |
| Awesome Blood Verified | 291 results on Blood 0.0.30 (149 pass / 96 fail / 39 infra / 7 skip) `[C]` | No Redspine entries; useful as community quality signal |
| `neiii/awesome-blood` | 219 projects unchanged `[C]` | No new top-level category missed |
| GitHub `topic:blood-lang` | 2,839 repos; Redspine present (1★, pushed 2027-01-01T12:05Z) `[C]` | Repo discovery fine on GitHub; Bank omission is index-side |
| Already adopted packages | `gamenerds/blood-webp` v0.1.1, `Xxcreepz/blood-exif` v0.1.0, `Blood-Libs/whatwg-url` v0.2.0 unchanged `[C]` | No lock bump needed |

## 3. Adopted in M70 (code simplification + performance)

1. **First-party `pkg/html` replaces vendored `blood_html` (5,810 lines removed).** `packages/epub/src/dom.blood:parse_xhtml` now maps `html.parse(bytes)` trees directly into `redspine_epub.dom.Dom`; deleted `packages/android/vendor/blood_html` and its workspace member/dependency/third-party notice. One parser implementation instead of custom XML adapter + vendored copy + first-party entity package; EPUB and Android reader tests pass. See `packages/epub/src/dom.blood`, `packages/epub/package.blood`, `workspace.blood`.
2. **`pkg/cache.Cache<str, JsHttpCachedResponse>` replaces the hand-rolled JS HTTP cache.** `packages/server/src/auth_store.blood` now uses exact O(1) LRU with `max_entries=256`, `max_weight=64 MiB`, and per-entry TTL via `put_weighted_with_ttl`; removed ~70 lines of linear scans, expiry sweeps, and `Vec.remove(0)` front shifts on every source-plugin fetch cache hit/miss. New server test covers status/body/TTL/zero-TTL.
3. **First-party `pkg/html.decode_entities` replaces custom decoders.** Removed `decode_entity_name`/`parse_hex_u64` in `sources_html.blood` and `cbz_decode_entity`/`cbz_parse_u64_radix_digits` in `cbz.blood`; source summaries and ComicInfo now decode full WHATWG named/numeric entities (e.g. `&mdash;`, `&copy;`, `&#x20AC;`) instead of only 7 named/ASCII entities. Server/CBZ tests extended.
4. **Source-image cache prune throttled.** `source_image_cache_store` now lists/stats/sorts the cache directory on the first write and every 32 writes instead of on every new image miss; hot cold-burst paths on the 8-worker lane skip repeated directory walks.
5. **Source-library lookup batched.** `source_items_with_library` loads all linked `remote_id`s for a source in one SQL query (`source_linked_remote_ids`) instead of calling `find_work_by_source` once per feed/search item (25–50 queries per page).

## 4. Community candidates evaluated

| Candidate | Version / toolchain / license | Fit for Redspine | Recommendation |
|---|---|---|---|
| **`Blood-Libs/html5`** v0.1.0 / **`jamesward/blood-html`** 0.1.0 | Both `caps: []`, MIT, verified on local 0.0.30 (`html5` 44/44 tests; `blood-html` 96/96 tests; both work in Bank) | Replace `sources_html.blood` custom ~1.2k-line parser + selector engine (HTML5 tree repair, 2,231 entities, `:is/:where/:nth-of-type`); `blood-html` adds compile-time extraction helpers | **Prototype next.** Keep existing executors; adapt DOM node/selector calls behind a thin adapter, validate against `sources_html_tests.blood` + all 8 plugins before deleting custom parser. `html5` has fewer surfaces than `vein`'s three packages |
| **`ferdiunal/vein` `pkg/encoding`** | v0.7.0, Apache-2.0, 0.0.30, `caps: []`, 5.7k lines | Fixes source fetch rejecting legacy Shift_JIS/EUC-KR/GBK/Windows-1252 pages as invalid UTF-8; `decode_response` detects BOM/Content-Type/meta charset | **Prototype after source-fetch Content-Type plumbing**; add Shift_JIS/Windows-1252 fixtures and preserve strict JSON behavior |
| **First-party `std.sync.SingleFlight` / `pkg/cache.Loading`** | Bundled 0.0.30, MIT, pure | Coalesce concurrent source-image cache misses (8-worker lane still fetches same URL twice under cold bursts) and optionally metadata/JS fetches | **Prototype:** wrap source-image miss by cache key; verify worker-lane sharing/cancellation and clone response bytes per waiter |
| **First-party `tls.awslc` / `crypto.awslc`** | Bundled; README marks unaudited/pre-alpha | Could remove custom OpenSSL + libsodium FFI | **Defer/ADR-gated (ADR-015):** retain audited libsodium Argon2 and OpenSSL until crypto/TLS audit; requires ciphertext envelope migration because XSalsa20-Poly1305 differs |
| **`0xLulzSec/blood-security`**, **`tunnckoCoreHQ/noble-blood`** | v0.4.1 each; MIT / Apache-2.0; 0.0.29–0.0.30 | Auth/KDF/crypto alternatives; noble-blood adds XChaCha/AES-GCM but README says unaudited; blood-security Bank reports `service_wiring` failure | **Reject now** (unaudited + envelope/capability risk) |
| **`DuoSRX/heme`** v0.7.2 / **`MuhammadSadiyev/heme`** v1.3.0 | DuoSRX is image engine on 0.0.28 (~100k lines, MIT); MuhammadSadiyev is a server-primitives name collision on 0.0.30 | DuoSRX could replace cover decode/resize/WebP and add AVIF, but current `pkg/image`+`blood-webp`+`blood-exif` is tiny and works | **Reject for now**; revisit only for AVIF covers or measured resize need |
| **`0xLulzSec/bloodstack-search`**, **`Blood-Libs/tantivy`**, **`adonm/blood-bm25`** | v0.1.2 / v0.2.0 / tag v0.3.0 | Redspine already has transactional FTS5 triggers + Blood weighted BM25 in SQLite; these add a second index/store or stale toolchains | **Reject / watch tantivy** only if FTS5 outgrows SQLite; not a drop-in replacement |
| **`0xLulzSec/bloodstack-orm/queue/dbtools`** | v0.3.1/v0.4.1/v0.1.1, 0.0.29 | ORM vendors its own SQLite C amalgamation; queue creates a second WAL source of truth and breaks backup/restore/Landlock story; dbtools is DB-file-only vs native blob-aware `redspine-backup` | **Reject** |
| **First-party `pkg/epub` / `vinny/bloodread` 0.4.0** | 0.0.29+ / MIT / 0.0.29 | Redspine `packages/epub` streams incremental parse + layout/tracking; `pkg/epub` currently opens whole archive for metadata/chapters; `bloodread` uses 32 MiB fallback | **Reject container swap**; consider using `pkg/epub`/single-parse metadata only as a future import optimization |
| **`tedin7/libretto`**, **`mshojaei77/GlyphJet`** | 0.1.0 / pre-alpha, MIT | EPUB builder/fixtures and limited PDF text extraction CLI | **Watch**; fixtures/tools only, not runtime deps |
| **`Blood-Libs/html5` alternatives: `dallas-ng/bsoup`**, `ferdiunal/vein` | bsoup 0.3.3 on 0.0.28; vein 0.0.30 | bsoup has largest selector corpus but stale pin; vein splits DOM/selector/HTML into 3 packages (~14k lines) | Prefer `html5`/`blood-html` prototype unless bsoup catches 0.0.30 |

## 5. Remaining codebase/performance opportunities (ranked)

These were identified by a read-only audit and are not in M70 (keep as the next adoption queue):

1. **Push catalog filters/search into SQL and kill N+1s** — `packages/server/src/catalog.blood` (`query_works` / `work_matches_filters` / `search_works`): filtered paths currently materialize all works (limit 1,000,000) and run up to ~11 SQL queries per candidate; each page also checks `tracker_entry` per result. Build one parameterized SQL query with `WHERE EXISTS`/joins + batched `tracked`/`unread_chapters`; join FTS hits to works and limit before row materialization. Highest server scalability win for large libraries.
2. **Compile PsychoScript plugins once** — `packages/server/src/sources_js.blood:800–900`: every JS source operation embeds context JSON into a ~21 KiB Hitomi script and calls `ps.run_pure` with `NoCodeStore`, lexing/parsing/compiling it again. PsychoScript already ships `ps.CodeStoreMem`, `RunSpec.globals`, `run_pure_cached`/`run_pure_compiled_cached`; move `__rs_ctx` into globals and provide one `CodeStoreMem` per process/worker. Largest Hitomi server-CPU win; medium-low risk.
3. **Remove client hot-path clones / duplicate grid branches / repeated HTML stripping** — `packages/client/src/ui_components.blood:ui_books_grid` repeats the same 7-branch loop with `works[i].clone()`, `ov.clone()`, `selected_ids.clone()`; callers pass `m.clone()`/`s.clone()` to `visible_catalog_works` (`ui.blood:3696`, `ui_screens.blood:704`, `model_workbench.blood:53,89`); descriptions are re-stripped every draw (`ui_screens.blood:2191`, `ui_sources_options.blood:267`). Collapse grid to one `(cols, rows)` loop, borrow models, cache/memoize stripped descriptions; Browser/Android scroll and redraw allocation win.
4. **Use `sql.Query` prepared-statement cache for hot raw SQL** — ~102 production calls use uncached `sql.query_as/query_opt/scalar/exec` (stmt cache 64 is only hit by `redspine_store.q`); migrating hottest reads (catalog/search, sources, updates, reading/history, auth) removes repeated prepare/parse work and complements #1.
5. **Consolidate Updates queries** — `packages/server/src/updates.blood:handle_updates_get` has eight near-identical SQL statements with three correlated subqueries per row; build one optional-WHERE query with joins.
6. **Single-flight source image misses + source switch** — combine #4 with `std.sync.SingleFlight`/`cache.Loading`; source-image cache still runs per-miss directory prune only every 32 (M70) and doesn't coalesce duplicate concurrent misses. Add `ETag`/mtime-touch caching if needed.
7. **EPUB parse once on import** — `packages/server/src/uploads.blood:analyze_epub` opens ZIP/OPF via `open_epub`, again in `epub_meta_from_zip`, and again in `extract_cover`; extend `EpubBook` to return metadata+cover from one parse (or verify first-party `pkg/epub` metadata parity). ~40% less EPUB import CPU.
8. **Factor egress TLS HTTP framing + cache `SSL_CTX`** — `packages/egress_tls/src/http_client.blood` repeats header/content-length/chunked framing 3×; `tls_shim.c` creates a new `SSL_CTX`/trust store per cold connect. Shared decoder + per-(CA/verify) context cache; security-sensitive, keep TLS 21/21 + SSRF pinning tests.
9. **Android policy to Blood / common paths** — `android_platform_shim.c` still owns ImgQ priority/desired-set/strip/disk-cache policy (~850 C lines; linear desired-set scans); move policy/state into `abi_reader.blood` with narrow C decode calls and evaluate RGB565 opaque pages; PDF TOC/page text could move to `pkg/pdf` (keep PDFium only for rasterization). Emulator/soak-gated.
10. **Finish typed client JSON decoding** — `model_parsers.blood` still has ~49 `std.json.Value.parse` sites for auth/options/imports/jobs/updates/tracker/backup; continue M64 `model_wire` conversion incrementally for less cloning/memory and fewer silent shape errors.
11. **Source HTML parser/selector replacement** — see community table (`Blood-Libs/html5`/`blood-html` prototype); also resolve relative URLs via existing `whatwg_url` helpers and cache compiled selectors.
12. **Server source chapter import transaction/batching** — `import_source_chapters` loops per chapter with per-row SELECT/count + insert/update; wrap in transaction and preload existing IDs / batch inserts.

## 6. Recommended next actions

1. Keep Blood pinned to tagged **v0.0.30**; rerun upgrade checklist only on the next tagged release.
2. Prototype `Blood-Libs/html5` (or `blood-html`) behind the existing source-HTML executor tests, and `std.sync.SingleFlight` for source-image misses; both are self-contained and measurable.
3. Do #1 (catalog SQL pushdown) + #2 (PsychoScript code-store caching) next: they are the two highest-leverage server performance wins after M68 and need no new runtime dependency.
4. Track the persistent Blood Bank omission of `lifk/Redspine`; local `scripts/package_smoke.py` remains the install-compatibility gate.
