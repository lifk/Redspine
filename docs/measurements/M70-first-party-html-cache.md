# M70 — First-party HTML/cache simplification and source hot-path trims

**Date:** 2027-01-01  
**Compiler:** Blood v0.0.30  
**Scope:** An ecosystem/codebase opportunity pass after the v0.0.30 upgrade. Prefer first-party Blood packages over local/vendored duplicates and remove low-risk hot-path work; record community package decisions in [research 29](../research/29-blood-0.0.30-opportunities-2027-01-01.md).

## 1. Changes

1. **Removed vendored `blood_html` (-5,810 lines) in favor of first-party `pkg/html.parse`.**
   - `packages/epub/src/dom.blood:parse_xhtml` now maps `html.parse(bytes)` (`html.Tree`/`html.Node`) directly into the compact `redspine_epub.dom.Dom` arena; preserves element order/children and materializes RCDATA element text as child text nodes while skipping script/style text.
   - Deleted `packages/android/vendor/blood_html/`, removed its workspace member/dependency and third-party notice entry, and updated `scripts/check_architecture.py` to require the first-party `html` dependency (and forbid the removed vendored one).
   - Android reader/EPUB tests include malformed XHTML + HTML5 entity fixtures (`&mdash;`, `&copy;`, `&#x20AC;`).
2. **Replaced the hand-rolled JS HTTP cache with first-party `pkg/cache.Cache`.**
   - `packages/server/src/auth_store.blood` now wraps `cache.Cache<str, JsHttpCachedResponse>` with `max_entries=256`, `max_weight=64 MiB`, LRU policy, and per-entry TTL via `put_weighted_with_ttl`.
   - Eliminates linear entry scans, expiry sweeps, and `Vec.remove(0)` shifts on source-plugin fetch cache traffic; added a server test for status/body/TTL/zero-TTL behavior.
3. **Replaced custom entity decoders with `pkg/html.decode_entities`.**
   - Removed `decode_entity_name`/`parse_hex_u64` in `sources_html.blood` and `cbz_decode_entity`/`cbz_parse_u64_radix_digits`/`cbz_xml_decode_entities` body in `cbz.blood`; full WHATWG named/numeric entities now decode in source summaries and ComicInfo.xml.
   - Extended source-HTML and CBZ tests with non-ASCII named/numeric entities.
4. **Source image cache prune throttled** (`sources_api.blood`): list/stat/sort prune runs on the first write after startup and every 32 writes instead of every image cache miss; `ServerEnv.source_image_note_store()` counts writes under a mutex.
5. **Source library lookup batched** (`sources_api.blood`/`sources.blood`): `source_items_with_library` loads all linked remote IDs for a source in one `work_source_link` query (`source_linked_remote_ids`) instead of one `find_work_by_source` query per feed/search result.

## 2. Ecosystem decision summary

- Re-evaluated the 2027-01-01 ecosystem (Blood Bank 1,785 packages on 0.0.29, Awesome Blood Verified 291 on 0.0.30, topic 2,839 repos). No new runtime community dependency adopted; already-adopted `blood-webp` v0.1.1, `blood-exif` v0.1.0, and `whatwg-url` v0.2.0 remain current.
- Prototype candidates recorded for next pass: `Blood-Libs/html5`/`jamesward/blood-html` replacing the remaining custom source HTML parser/selector engine; `ferdiunal/vein` encoding for legacy source charsets; `std.sync.SingleFlight` for concurrent source-image misses.
- Rejected/deferred: `heme` (large, stale toolchain vs small working current pipeline), `bloodstack-*`/`bloodstack-search`/`tantivy`/`blood-bm25` (duplicate index/store or DB conflicts), `blood-security`/`noble-blood`/`tls.awslc` (unaudited/ADR-gated crypto), EPUB container swap to first-party `pkg/epub` (loses streaming + layout/tracking).

## 3. Verification

- `blood check --all-errors` OK; architecture check OK (pure=5 batches=9 size_budget=4000).
- Server **95/95**, client **173/173**, Android core **57/57**, EPUB property tests **2/2**, sync-store **15/15**, egress/egress_tls **9/9**, metadata **8/8**.
- Full offline + Android gate: **PASS=26 FAIL=0** in 99 s (live contract 78, sync 86, ingest 120, acquire 33, TLS 21, backup 33, Calibre 3, Web real smoke OK, Android APK build OK, agent docs OK).
- Rebuilt `packages/web/web/surface.wasm` and APK **0.2.226** SHA-256 `79eabcffe2a17dfe0fd226e08bf6b1c18db3f344760470d5f755f2525d166416`.
