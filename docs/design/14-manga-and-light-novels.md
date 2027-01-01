# 14 — Manga, Webtoons & Light Novels Architecture

**Status:** Phases 1–3 **implemented** (Phase 2 done; Phase 3 mostly done; M71 added source-local tags, detail hooks and filter schema v2; updated 2027-01-01, Blood v0.0.30) — see [15-unified-roadmap.md](15-unified-roadmap.md) for remaining TODOs.
**Related:** [ideas.md](../ideas.md), [08-roadmap.md](08-roadmap.md), [15-unified-roadmap.md](15-unified-roadmap.md), [02-domain-model.md](02-domain-model.md), [16-blood-ecosystem-2026-12-28.md](../research/16-blood-ecosystem-2026-12-28.md)

## Locked Product Decisions (2026-12-28)

1. **One `Work` with ordered chapters inside** — for **both** Manga/Webtoons **and** Light Novels.
   - Regular books remain a single `Work` (with editions/copies/assets as before).
   - Manga, Webtoons, and Light Novels are modeled as one `Work` carrying a `media_kind` (`"book"`, `"light_novel"`, `"manga"`, `"webtoon"`) plus an ordered list of **chapters** (`work_chapter` table, optionally backed by an `asset_id` — CBZ/ZIP image archive, EPUB, or PDF).
   - This keeps the Library clean (one cover card per series, not 200 duplicate chapter cards) and works identically for local uploads, future ComicInfo imports, and Phase 3 source plugins.
2. **Primary reader mode: infinite scrolling.**
   - Vertical continuous scrolling is the default priority for Manga, Webtoons, and Light Novel chapters on phones and foldables.
   - Automatic seamless chapter-to-chapter transition ("Next chapter" inline boundary + continuous scroll prefetch) keeps momentum across long runs.
   - Traditional RTL/LTR paged manga mode and 2-page foldable spreads are available as optional HUD mode toggles (implemented in Phase 2 / roadmap 1.6).
3. **Build order:** Phase 1 → Phase 2 → Phase 3 strictly in sequence.

## Blood Community Reuse (checked 2026-12-28 on Blood v0.0.25)

From [research note 16](../research/16-blood-ecosystem-2026-12-28.md) and GitHub:

| Project | Relevance | How to use |
|---|---|---|
| **`vinny/bloodread`** (v0.1.0, Blood 0.0.25) | Android reader for **CBZ/ZIP + `ComicInfo.xml`**, PDF, EPUB | Reference for CBZ zip entry sorting, `ComicInfo.xml` metadata extraction, and Android file patterns. |
| **`dallas-ng/bsoup`** (pure Blood, no caps, Blood 0.0.25) | Beautiful Soup 4 + Soup Sieve CSS selector port | Strong candidate for Phase 3 declarative source plugins (HTML/XML parse + CSS selectors without writing a parser from scratch). |
| **`anomalyco/psychoscript`** | Confined, resumable pure-Blood JS VM (`caps: []`, v0.22.0; vendored in `packages/vendor/psychoscript` + `packages/vendor/regex` — see [research 20](../research/20-psychoscript-0.22-fit-2026-12-30.md)) | **Adopted** as opt-in tier-2 `descriptor_type: "js"` runner (`sources_js.blood`) with `RedspineJsHost` egress bridge, scoped wildcard `*.domain.tld` allowlists, AVIF image proxy sniffing, and `plugins/hitomi-la.json`. |

*(No third-party plugin bundles or binary Mihon/LNReader compatibility.)*

## Phase 1 — Foundation (`media_kind` + Chapter Model) — `[DONE]`

- `[x]` Server DB migration (`work_chapter`, `user_chapter_progress`, `media_kind`).
- `[x]` Server API (`GET/POST /api/v1/works/{id}/chapters`, `PUT .../progress`, `media_kind` filter/edit).
- `[x]` Shared client `media_kind` filter pills, Chapters section (compact rows, `Check updates`), and `media_kind` edit.

## Phase 2 — CBZ Ingest, Infinite-Scrolling Reader & LN Lightbox — `[DONE]`

- `[x]` Server CBZ ingest (`cbz.blood`, `ComicInfo.xml` incl. Publisher, natural sort, PNG/JPEG/GIF/WebP/BMP dimension sniff, page-serving API).
- `[x]` Infinite-scrolling reader for CBZ/Manga/Webtoon + **online source chapters** (cached image proxy, fullscreen center-tap overlay HUD, pinch/double-tap-hold zoom bridge, 2-pass `inSampleSize` decode). Mihon-style priority prefetch, OverScroller spline fling/historical touch velocity, paint-only image texture updates and a 1536 px decode budget were added in M46; the Blood Android ecosystem survey is in `docs/research/18-blood-android-performance-survey-2026-12-29.md`.
- `[x]` Pure-Blood **online Light Novel text chapter reader** (`e50366d`).
- `[x]` Background `pthread` HTTP + decode queue & `BitmapRegionDecoder` tall-strip tiling (roadmap 1.1, 1.2: `AndroidImgQ` with 4-entry strip cache, generation cancellation, 1500px tiles decoded via `BitmapRegionDecoder`).
- `[x]` Pan-while-zoomed + double-tap-drag scroll lock (roadmap 1.3).
- `[x]` Seamless next-chapter scroll (roadmap 1.5a): the shared reader auto-appends the next readable CBZ/source chapter below the current chapter with boundary labels and inline end-card continuation.
- `[x]` Offline chapter downloads (roadmap 1.5b): persisted JobScheduler service (`OfflineDownloadJobService`, job 4206) completes queued CBZ/source downloads after process kill with atomic local pages; offline local page images and reader modes are verified on the emulator (M54).
- `[x]` Paged RTL/LTR manga mode & foldable 2-page spread (roadmap 1.6): HUD mode cycle, keyboard/tap/swipe turns, spread only on wide/landscape viewports and rotation page preservation verified on the emulator (M54).
- `[x]` CBZ upload/import approval marks the work as `manga` and attaches a `Ch. 1` chapter backed by the CBZ asset so approved CBZ files open directly in the shared chapter reader.
- `[x]` Illustration tap-to-zoom lightbox for EPUB/LN images (roadmap 2.4): tap an embedded image in the native EPUB/LN reader for a full-screen 50–400% zoom/pan lightbox, Back/Escape close, pinch/double-tap-drag bridge and on-demand 1024px hi-res decode.
- `[x]` Source image pipeline (M68): server image proxy offloaded to an 8-worker HTTP worker lane with per-request `ServerEnv` tickets; process-local pooled upstream TLS keep-alive (up to 64 idle connections, 20 s TTL, liveness check) with 3-attempt 429/5xx/network retry; Android source-browse covers decode at 256 px, reader slots 40..59 decode 1536/2048 px, and rank-0 exclusive scheduling applies only to reader pages with `max_dim > 256` (covers no longer block behind it). Cold live results: 25 covers ~25 s→2.0 s, 24 pages ~24 s→4.0 s, 8 concurrent pages 7.33 s→0.92 s; server **94/94**, full gate **PASS=26 FAIL=0** in 116 s.

## Phase 3 — Declarative-First Source Plugins — `[MOSTLY DONE]`

Remaining source-ecosystem items (repository/index, global source search/migration, authenticated login/WebView, dynamic runtime filter-option catalogs) are tracked in [17-feature-ux-parity-roadmap.md](17-feature-ux-parity-roadmap.md) Phase 5; the metadata/tag-search design is recorded in [research 30](../research/30-external-source-tags-search-2027-01-01.md) and its first three phases landed in M71 (see [M71](../measurements/M71-source-metadata-tags-filters.md)).

- `[x]` Typed server-first Source API (`manifest`, `search`, `popular`, `latest`, `chapters`, `pages`, `add-to-library`, `refresh-chapters`, cached `GET /api/v1/sources/{id}/image` with 1000-file eviction).
- `[x]` Declarative JSON & HTML descriptors (`sources.blood`, `sources_html.blood`), opt-in `asura-scans` **v1.4.0** (JSON API, `{offset}`, `is_premium` skipped) and `novgo-net` **v1.4.0** (`h3.tit a` titles, `div.con` covers, `ajax-chapter-option`, `{id_path}`/`{chapter_path}` placeholders).
- `[x]` Mihon-style `SourceBrowse` cover grid, Library origin badges, cover persistence + HTML stripping on add-to-library, external-source Work Detail cleanup, infinite-scroll feed pagination with a rolling 54-slot cover window (stable per-index modulo slots, isolated from Library/overview/reader slots) and eager 1200px next-page prefetch after the first page.
- `[x]` Repo porting skill at [`.agents/skills/port-source-plugin/SKILL.md`](../../.agents/skills/port-source-plugin/SKILL.md).
- `[x]` Two-step AJAX chapter fetching (`ajax-chapter-option`) for NovGo **v1.4.0** (roadmap 2.2).
- `[x]` New-chapter unread count badge on Library cover cards (roadmap 2.3).
- `[x]` Built-in public-domain source `gutendex-books` **v1.0.0** (roadmap 4.3).
- `[x]` Declarative source filter sheets (genre/status/order) (roadmap 1.4 follow-up): `filters` choices in descriptors, `{genre}`/`{status}`/`{order}` URL placeholders, filtered search/popular/latest requests, and shared `SourceBrowse` filter sheet.
- `[x]` M60 community-inspired source hardening: endpoint `fallback_urls` mirrors (max 8, allowlist-validated, aggregated errors) across search/feeds/chapters/pages/AJAX/backfill (`openpanama`); persistent per-source Cookie jar in `app_setting` captured from `Set-Cookie` across redirects and cleared on source delete (`blood-cookie`); extended HTML selectors with `+`/`~` combinators and `:first-child`/`:last-child`/`:only-child`/`:nth-child()`/`:not()` (`bsoup` v0.3.3).
- `[x]` Opt-in plugin templates shipped in `plugins/` and validated (8 opt-in built-in templates total, counting `asura-scans`/`novgo-net`/`gutendex-books` above): `flame-comics` **v1.0.0** (HTML catalog/chapters/reader + client-side title filter), `mangakakalot` **v1.2.0** (mixed HTML search/feeds/pages + JSON chapter API + `*.2xstorage.com` cover/page host + `manifest.referer`), `mangadex` **v1.2.0** (JSON API + uploads CDN with per-source non-browser UA + `includeExternalUrl=0`, author/artist/tag metadata, detail hook, language/status/content-rating filters), `hentai2read` **v1.1.0** (HTML cards/chapters + embedded JSON reader pages + `*.hentaicdn.com` + `manifest.referer`), `gutendex-books` **v1.1.0** (language/subjects/bookshelves metadata, detail hook, language/sort filters), `asura-scans` **v1.5.0** (author/artist/type/status/genres/tags, detail hook, status/type/order filters), and `hitomi-la` **v1.4.0** (tier-2 PsychoScript JS plugin: 25-item feed pages, parallel per-URL-header `fetchBatch`, binary `nozomi` Range feeds, full validated concurrent SHA-256 B-tree search with namespaced/negative terms, `galleries/<id>.js`, `gg.js` subdomain/hash routing, WebP covers + AVIF pages/WebP animated+tall strips; full grouped tags/item type/language/date and detail hook; language/order/include-tag/exclude-tag filters; in-memory source HTTP cache with longer gallery/index TTLs; native ID decoding helpers).
- `[x]` Tier-2 PsychoScript JS plugin runner (`packages/server/src/sources_js.blood` + vendored `packages/vendor/psychoscript` v0.22.0 `caps: []` + `packages/vendor/regex`): `descriptor_type: "js"`, `ps.run_pure` with `ps.NoOs`, 25 s timeout / 10,000,000 step / 64,000,000 byte heap / 128-request / 16 MiB total fetch bytes / 2,000,000 byte output & result budgets, max 32 URLs per `fetchBatch`, `RedspineJsHost` egress bridge (HTTPS-only, scoped `*.domain.tld` allowlists, DNS-pinned `block_private: true`, safe redirects), and ISO BMFF `image/avif` sniffing in the image proxy.
