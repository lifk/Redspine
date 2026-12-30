# 21 — Blood Ecosystem Review: Simplifications Adopted & Future Opportunities (2026-12-30)

**Date:** 2026-12-30  
**Baseline:** Blood **v0.0.28** (tag `c3b7430d145e`), **2,011** `topic:blood-lang` repositories on GitHub.  
**Scope:** Practical review of first-party Blood `0.0.28` packages and top community Blood apps to (1) simplify and improve Redspine's *existing* features without adding feature bloat, and (2) record high-leverage opportunities for future sprints.

---

## 1. Ecosystem Snapshot (2026-12-30)

- **Scale:** `topic:blood-lang` crossed **2,011** repositories on GitHub (up from 1,739 earlier on 2026-12-30).
- **Flagship Blood apps surveyed:**
  - `s-kris/transfuse` (514★, MIT) — ~1.9 MB cross-platform native desktop API client built on `pkg/ui`.
  - `erkamyaman/blood-native` (650★) & `tuancookiez-hub/bone-native` (103★) — native iOS/Android UI frameworks.
  - `Dafenxz0/blooddesk` (466★), `ilyasakin/bloodpdf` (200★), `hashgraph-online/blood-scanner` (189★, Apache-2.0), `G-man3207/Hemoglobin` (185★).
  - Domain-adjacent Android/reader/library projects: `vinny/bloodread`, `vinny/blood-android-fs` (MIT), `vinny/blood-iconify` (MIT), `Emmanue707/bloodfile` (MIT), `francesco-plt/openpanama` (MIT), `DE5DES/just-manga`, `DE5DES/just-seen` (MIT), `rishabhx29/serumui` (44★, MIT), `notes-supply/hyvel`, `goamaan/Vein`.
- **Where Redspine sits:** Redspine is already unusually complete for a Blood app—combining a self-hosted `bsqlite` server, sync engine, offline native Android reader (Vulkan + EPUB/PDF/CBZ), and a shared `pkg/ui` Web/Android client. The biggest wins come from replacing hand-rolled helpers with first-party Blood `0.0.28` packages and adopting `pkg/ui` runtime patterns (`VList`, `View.memo`).

---

## 2. Adopted Now (Simplifications & Improvements to Existing Features)

All changes below simplify or speed up *existing* Redspine functionality without introducing new product surface area:

| Improvement | Package / File | What Changed | Payoff |
|---|---|---|---|
| **First-party HTML5 entity decoder** | `html 0.1.0` (`caps: []`, pure) in `packages/epub/src/dom.blood` & `packages/android/core/dom.blood` | Replaced hand-rolled 9-pass `std.text.replace` entity decoder with `if !s.contains("&") { return s.clone() }; html.decode_entities(s)` | Less code (-26 lines), faster plain-text fast path, and full HTML5 named + numeric entity coverage in EPUB XHTML for free |
| **Scored fuzzy matching in Palette & Options** | `packages/client/src/model_workbench.blood`, `model_sources.blood`, `ui_sheets.blood` | Replaced substring `contains` filtering in `⌘K` Command Palette (`palette_matching_works`, `palette_action_matches`) and Options search (`options_search_hits`) with scored fuzzy subsequence matching (`fuzzy_match_score`) | Ranked fuzzy matching in `⌘K` and Options search (e.g. `"opt"`, `"rdst"`, `"bkp"`, `"qrv"`). *(Note: Blood's first-party `pkg/fuzzy` uses SIMD host intrinsics that `--engine vm` currently refuses in `model_tests.blood`, so we keep a tiny pure-Blood scorer until `--engine vm` supports SIMD or client tests switch to native.)* |
| **Server FTS `CorpusStats` cache** | `packages/server/src/auth_store.blood`, `catalog.blood`, `works_api.blood`, `export.blood` | Cached `redspine_store.CorpusStats` inside `ServerEnv` keyed by `SELECT count(*) FROM work_search` + 60 s TTL | Eliminates full-table `work_search` scan + 8-field tokenization on repeated `?q=` searches while auto-invalidating on work add/delete |

*(These build directly on the preceding 3-wave UI declutter and full-stack performance passes: throttled server ticker & due-job check, 60 s auth `last_seen_at` write throttle, migration 24 hot indexes, variant-before-original cover reads, 85% hysteresis image-proxy pruning, zero-reencode CBZ manifest + deterministic 304 ETag, zero-clone sync catalog replay, Web `host.js` DOM diffing + rAF `pointermove` coalescing + `render.js` text caches, `O(N)` EPUB word-wrap + `find_all_cp`, RAM-before-disk tall-strip cache + immediate `Bitmap.recycle()`, 64 KiB HTTPS read buffer, hourly disk-cache LRU touch, and zero-copy `redspine_pdfium_open_owned`.)*

---

## 3. Future Opportunities (Backlog for Later Sprints)

### A. Performance & Runtime Upgrades (Using Existing Blood `0.0.28` Capabilities)

1. **`pkg/ui` `VList` + `View.memo` / `ui.Rev` Virtualization**
   - **What:** Use `ui.VList` (Fenwick-tree virtualized list) for the Work Detail chapter list, Reader chapter drawer, Light Novel text reader, and Catalog grid; wrap static chrome (desktop sidebar, mobile bottom nav) in `View.memo` + `ui.Rev`.
   - **Why:** Eliminates O(N) UI tree emission for 500–2,000 chapter manga/novels and cuts warm-frame allocations to near-zero (matching `anomalyco/blood` `bench/ui` and `notes-supply/hyvel` standards).
   - **Effort:** Medium (requires careful `ui.Rev` stamp plumbing in `Model` and scroll-offset sync).

2. **`RGB_565` Opaque Manga/Webtoon Page Decode (`AndroidImgQ`)**
   - **What:** Decode opaque JPEG/WebP manga/webtoon pages to `RGB_565` (2 bytes/px) instead of `RGBA_8888` (4 bytes/px), following `DE5DES/just-manga` and `alarivan/bloodstremio`, plus in-flight URL deduplication in `AndroidImgQ`.
   - **Why:** Cuts reader image RAM & Vulkan VRAM usage in half (doubling retained page slots inside the 160 MiB Vulkan budget).
   - **Effort:** Medium (requires `VK_FORMAT_R5G6B5_UNORM_PACK16` upload path or software convert check in `vulkan_android.c`).

3. **Sync Engine Snapshot Hydration (`packages/sync-store/src/persist.blood`)**
   - **What:** Hydrate `UserState` from `sync_snapshot.state_json` and only replay `sync_op WHERE seq > snapshot_seq`, deferring `rebuild_read_asset` / `recompute_daily_stats` to once after replay; scope `sync-push` file lock per-user.
   - **Why:** Prevents linear/cubic replay slowdown on long-lived accounts with thousands of reading ops.
   - **Effort:** Medium (needs snapshot serialization parity tests against all 86 live sync assertions).

4. **Server Catalog SQL Pushdown (`packages/server/src/catalog.blood`)**
   - **What:** Push filter clauses (`genre`, `author`, `series`, `has_file`, `rating`, `media_kind`) and non-default `ORDER BY` into SQL (`EXISTS` / `LEFT JOIN`) instead of loading all works in Blood when a filter or sort is active; batch `authors`, `tracked`, and `unread_chapters` with `IN (...)`.
   - **Why:** Keeps `GET /api/v1/works` fast at 5,000+ works even with active filters/sorts.
   - **Effort:** Medium.

### B. Packaging, Reliability & Toolchain Hygiene

5. **Migrate TLS & Argon2 to First-Party `crypto.awslc` + `tls.awslc`**
   - **What:** Evaluate replacing custom OpenSSL FFI in `packages/egress` and `libsodium` FFI in `packages/server` with Blood `0.0.28`'s statically linked `crypto.awslc` (AWS-LC + Argon2) and `tls.awslc`.
   - **Why:** Drops external `libssl`/`libcrypto`/`libsodium` system runtime dependencies and simplifies Docker/binary distribution.
   - **Caveat:** Must preserve IP-pinned sockaddr SSRF protection (`egress`), custom CA files, and backward-compatible verification of existing libsodium Argon2id password hashes (`$argon2id$...`) + XChaCha20-Poly1305 tracker secrets.

6. **Event-Driven Inbox via First-Party `watch`**
   - **What:** Replace 5-second `inbox_scan_once()` polling with Blood's `watch` package when `REDSPINE_INBOX_DIR` is configured.
   - **Why:** Instant pickup of dropped EPUB/PDF/CBZ files with zero idle polling.

7. **First-Party `ratelimit` & `verify` Property Tests**
   - **What:** Replace hand-rolled `FailureBucket` map with Blood's `ratelimit` (token-bucket/GCRA) across login, pairing, source proxy, and uploads; add `verify` property-based tests (with shrinking) for `redspine_sync_engine` merge/compaction invariants and `redspine_epub` canonical range math.

8. **CI Security & Supply-Chain Linting (`hashgraph-online/blood-scanner`)**
   - **What:** Run `blood-scanner` alongside `blood lint` in CI for SARIF capability/FFI/secret hygiene checks.

9. **Optional Prometheus Metrics (`metrics` / `otel.http`)**
   - **What:** Expose an opt-in `/metrics` endpoint for self-hosters (HTTP latency, sync op counts, cache hit rates, job queue depth).

### C. High-Leverage Product Expansions (New Features for Later)

10. **Native Cross-Platform Desktop App (`packages/desktop` via `ui.app` + `ui.desktop`)**
    - **What:** Thin native desktop host (~2 MB binary, like `s-kris/transfuse`) wrapping our existing `redspine_client` shared UI for Linux, macOS, and Windows with native file dialogs and offline reading.
11. **Optional MCP Server (`pkg/mcp.http`)**
    - **What:** Opt-in Model Context Protocol endpoint on `redspine_server` allowing personal AI assistants to search your library, read highlights/notes, inspect reading stats, or queue book requests.
12. **Android Local Folder Reader via SAF (`vinny/blood-android-fs` pattern)**
    - **What:** Open local device/SD-card EPUB/PDF/CBZ folders directly on Android without requiring a server upload.
13. **RSS / Atom / JSON Feed Chapter Discovery (`Blood-Libs/web-feeds`)**
    - **What:** Pure-Blood (`caps: []`) feed polling for web novels and comics as a clean alternative to fragile HTML scraping.
14. **Reversible Undo Rail (`goamaan/Vein` pattern)**
    - **What:** Attach one-click Undo actions to Redspine's existing notice rail for reversible mutations (mark read/unread, shelf/library toggle, remove from shelf).
