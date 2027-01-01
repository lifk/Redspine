# Redspine Opt-In Source Plugins

These source descriptors (declarative JSON/HTML plus one confined tier-2 PsychoScript JS plugin) are **not** pre-installed or enabled on the server by default. The shared client includes them as opt-in one-click install templates (`builtin_source_templates()` in `packages/client/src/model_source_templates.blood`), or you can install any descriptor manually via **Options → Sources & plugins → + Add source** (single-line minified JSON) or `POST /api/v1/sources`.

| File | Site | Media kind | Descriptor type | Upstream / notes |
|---|---|---|---|---|
| `asura-scans.json` | `asuracomic.net` → `asurascans.com` | `manga` | `json` | Keiyoushi `AsuraScans.kt` (JSON API) |
| `novgo-net.json` | `novgo.net` | `light_novel` | `html` | LNReader-style HTML + AJAX chapter list |
| `gutendex-books.json` | `gutendex.com` | `book` | `json` | Project Gutenberg metadata |
| `flame-comics.json` | `flamecomics.xyz` | `manga` | `html` | Keiyoushi `flamecomics`; SSR HTML catalog/chapters/reader, client-side title filter on `/browse` |
| `mangakakalot.json` | `mangagoku.com` (MangaKakalot) | `manga` | mixed `html` + `json` | Keiyoushi `mangakakalot` / MangaBox; HTML search/feeds/pages + JSON chapter API |
| `mangadex.json` | `api.mangadex.org` | `manga` | `json` | Keiyoushi `src/all/mangadex`; MangaDex JSON API + uploads CDN |
| `hentai2read.json` | `hentai2read.com` | `manga` | `html` + embedded JSON pages | Live Inertia/React site (upstream Keiyoushi Hentai2Read selectors predate the redesign); NSFW |
| `hitomi-la.json` | `hitomi.la` | `manga` | `js` (PsychoScript) | Tier-2 confined JS plugin: 25-item feed pages, binary `nozomi` Range feeds, full validated concurrent SHA-256 B-tree search with namespaced/negative terms, per-URL-header parallel `fetchBatch`, `galleries/<id>.js`, `gg.js` subdomain/hash routing, WebP covers + AVIF pages/WebP animated+tall strips; NSFW |

All 8 opt-in descriptors above are validated in `api_tests.blood` and included in `builtin_source_templates()` (disabled by default).

## Installing via API

```bash
curl -X POST http://127.0.0.1:8080/api/v1/sources \
  -H 'Content-Type: application/json' \
  -H 'Authorization: Bearer <TOKEN>' \
  --data @plugins/flame-comics.json
```

All newly installed plugins default to `enabled: false`. Toggle them on in **Options → Sources (plugins)** or via `PATCH /api/v1/sources/{id}` with `{"enabled": true}`.

## Descriptor features used here

- **Mixed HTML/JSON endpoints:** `mangakakalot.json` uses HTML search/feeds/pages and the site's JSON chapter API in one descriptor. Validation and execution pick HTML for endpoints with an `html_*` spec and JSON otherwise.
- **`id_transform: "last_segment"`**: HTML search/chapter IDs extract the last URL path segment (e.g. `/series/1/token` → `token`, `/manga/slug` → `slug`, `/download/121639` → `121639`).
- **`filter_query: true`**: Flame Comics has no server-side search route; search fetches the full `/browse` catalog and filters by title tokens.
- **Embedded JSON pages:** Hentai2Read's reader renders only the first page in HTML and puts all page URLs in the Inertia `<script data-page="app">` JSON; `html_pages.json_selector` / `json_items_path` extract `props.images`.
- **JSON URL templates:** MangaDex covers use `cover_url_template` with `{id}` and `{cover}`; item/detail links and chapter pages use `url_template` with item/root paths plus `{id}`/`{value}` (`https://uploads.mangadex.org/data/{chapter.hash}/{value}`).
- **Source-local metadata, tags and detail hooks:** JSON paths support `[]` array projection (`attributes.tags[].attributes.name.en`), object-array tags with name/value/group paths, languages, item type, dates and content rating; HTML supports repeated-node `tags_selector`/`genres_selector` plus metadata selectors; JS returns `tags:[{name,value,group}]`, `item_type`, `language`, `published_at` and may export `detail(ctx)`. `detail`/`html_detail` raise list cards to full metadata (Hitomi tags/type/language/date, MangaDex author/artist/tags, Asura series page, Gutendex book record).
- **Filter schema v2 + persistence:** `filters.fields` defines `select`, `multi`, `tristate` include/exclude, `text`, `multi_text`, `switch`, `sort` and `header` controls with static options, defaults, `param`/`exclude_param`, `repeat`, `{filter.<key>}` placeholders, and `ctx.filters` for JS. Hitomi exposes Language/Order/Include tags/Exclude tags (full namespaced/negative tag queries), MangaDex Language/Status/Content rating, Asura Status/Type/Order and Gutendex Language/Sort; selections persist per source via `PUT /api/v1/sources/{id}/filters`.
- **JSON array filters and title fallbacks:** MangaDex cover relationships use `relationships[type=cover_art].attributes.fileName`; manga titles use `title_fallback_paths` because most MangaDex entries expose `ja-ro`/`ko-ro` rather than an `en` title.
- **Per-source User-Agent & Referer:** `mangadex.json` sets `manifest.user_agent: "Redspine/0.2"`; `mangakakalot.json` and `hitomi-la.json` set `manifest.referer` for hotlink-protected CDNs. Overrides apply to source text/JS fetch and image/cover proxy fetches.
- **Tier-2 PsychoScript JS plugins (`descriptor_type: "js"`):** `hitomi-la.json` runs inside the vendored pure-Blood PsychoScript VM (`caps: []`, `ps.run_pure` with `ps.NoOs`, 25s / 10M-step / 64 MB heap limits, 128-request / 16 MiB fetch budget, 32 URLs per batch; per-URL headers and base64 binary batches via `fetchBatchBytes` plus native `decodeU32Ids`/`decodeBTreeIds` helpers for B-tree JSON/ID pages). Every `fetch()`/`fetchBatch` request routes through Redspine's HTTPS-only, exact or scoped-wildcard (`*.domain.tld`) `allowed_hosts`, DNS-pinned `block_private: true` egress bridge. The image proxy also sniffs ISO BMFF `image/avif` alongside WebP/PNG/JPEG/GIF; M68 offloaded source-image fetches to an 8-worker lane with pooled upstream TLS keep-alive and retry on transient 429/502/503/504/network failures.

## Notes & Limits
- **HTTPS-only + strict allowlist:** Every request enforces `https://`, blocks loopback/RFC1918/link-local/private IPv6 hosts, and checks the source's `allowed_hosts`.
- **Site layout drift:** Selectors reflect live public markup at migration time and may need adjustment when sites redeploy.
- **Bot protection:** Sites behind Cloudflare/JavaScript challenges or CAPTCHAs cannot be fetched by the declarative or confined JS runners (Redspine does not bypass challenges). Use `manifest.user_agent` only for benign UA compatibility such as MangaDex; never to bypass a challenge.
- **Pagination limits:** MangaDex chapter feeds request up to 500 entries per sync; Hentai2Read and MangaKakalot page paths use `page-{page}` / `?page={page}` where supported.
- **Light novel chapter content:** `novgo-net.json` extracts chapter paragraph text from `#chapter-content p`. Full text-chapter ingestion into EPUB assets is a follow-up step beyond page-image listing.
