# 30 — External sources: metadata, tags and tag search (Mihon / LNReader comparison)

**Date:** 2027-01-01  
**Scope:** Investigate how Mihon/Keiyoushi and LNReader model source metadata (author, artist, status, description, genres/tags), display it, and support searching/filtering by tags that differ from source to source; compare with Redspine's current source descriptors/UI and the 8 opt-in plugins as the main references. No implementation changes in this note.

**Upstreams inspected:** Mihon `mihonapp/mihon` @ `4656894` (0.21.3), Keiyoushi `keiyoushi/extensions-source` @ `a7ee475` (extension-lib 1.6), LNReader `LNReader/lnreader` @ `28b48a4` and `LNReader/lnreader-plugins` @ `0021152`. Redspine tree: `packages/server/src/sources*.blood`, `packages/client/src/{model_sources,model_parsers,ui_sources_options}.blood`, `plugins/*.json`.

## 1. Bottom line

- **Both Mihon and LNReader treat tags/genres as source-local vocabulary, not a global taxonomy.** Mihon standardizes one flat `genres: List<String>` on `SManga`; each Keiyoushi extension builds its own `FilterList` (text, select, checkbox, tri-state, sort, nested group) and maps tags to that site's query language (MangaDex tag UUIDs + include/exclude, Asura runtime genre/creator list, GalleryAdults scraped tag groups + `tag:"..."`, Mangago tri-state genre IDs). LNReader plugs in an arbitrary `filters` object per plugin (Text/Picker/Checkbox/Switch/ExcludableCheckboxGroup/MultiText) and plugins serialize site-specific params themselves; most novel sites merge tags into `genres` or drop them.
- **Display is consistently flat and mostly dead-end.** Mihon detail shows author/artist/status, expandable description and `genres` `SuggestionChip`s; tapping a tag only tries an exact top-level filter-name/value match (otherwise searches the tag as plain text). LNReader shows author, artist, status + plugin name, summary and non-clickable genre chips; source filters are hidden during text search and Latest.
- **Redspine already has a better typed item shape than it uses.** `SourceSearchItem` already carries `author`, `artist`, `status`, `genres`, `summary`, `url`; HTML/JSON descriptor specs have optional metadata paths/selectors, and add-to-library sends them to work creation. But current UI only shows title/author on cards and title/author/summary/chapters on detail; there is no source detail endpoint; only Hitomi declares filters; `SourceFilterSpec` is fixed to single-choice `{genre,status,order}`, which Hitomi misuses for language; and current descriptors leave most metadata unmapped.
- **Design implication:** keep `genres` for coarse work metadata/backward compatibility, add source-local structured tags/facets and a **generic per-source filter schema with dynamic option catalogs**, plus a **source details fetch** so list items don't have to carry every field. Tag click should select a source filter option/ID or emit a source-specific query template with include/exclude support (and fall back to library/source text search), rather than trying to normalize tag names globally.
- **Hitomi is the best current tag reference:** gallery info returns artists/groups/type/language/date/tags; its JS search already parses `namespace:term` and `-term` exclusions. Current `galleryToItem` caps tags at 12 and puts `type` in `status` (which add-to-library then drops), and its language choices are exposed under a "Genre" filter label.

## 2. Mihon / Keiyoushi

### 2.1 Metadata model

`source-api/.../model/SManga.kt` standardizes: `title`, `altTitles: List<String>`, `thumbnail_url`, `banner`, `artist`, `author`, `status: Int` (UNKNOWN/ONGOING/COMPLETED/LICENSED/PUBLISHING_FINISHED/CANCELLED/ON_HIATUS/DROPPED/UPCOMING), `language`/`originalLanguage` (BCP-47), `contentRating` (Everyone/Teen/Mature/Adults), `rating` (score 0..100 + votes), `description`, deprecated `genre: String` (splits on `", "`), `genres: List<String>`, `externalLinks`, `extraInfo` (label/value), `trackers`, `stats`, `readingMode`, `update_strategy`, `memo: JsonObject` (extension-private, e.g. slug/flags). There is **no separate tags field, tag ID, namespace or locale** on the app model; extensions fold site-specific categories into `genres` or append extra data into the description.

Mihon detail header (`MangaInfoHeader.kt`): shows title, author (fallback "Unknown author"), artist only if different from author, status icon/label + source name, expandable Markdown description and `SuggestionChip` genre/tag row. Author/artist/title clicks invoke search: plain text global search; source-name click uses Mimihon library query syntax (`src:"..." lang:...`). Content rating/alt titles/external links/extra info are stored but not shown in the current header.

### 2.2 Filters and tag-based search

`Filter` primitives (`Filter.kt`): `Header`, `Separator`, `Text`, `Select<V>`, `CheckBox`, `TriState` (IGNORE/INCLUDE/EXCLUDE), `Group<V>` (nested), `Sort` (values + selection index + ascending). The app renders these generically in `SourceFilterDialog.kt`; filter state lives only in the BrowseSource ViewModel (reset on leave, not persisted). Coupling to URLs is entirely extension-owned.

Tag-click behavior (`MangaScreen.kt` `performGenreSearch` + `BrowseSourceViewModel.searchGenre`): if returning from BrowseSource it sends a `BrowseSearchEvent(genre, genre=true)`; otherwise it opens source search. Search tries a case-insensitive exact match against only top-level `Filter.Group` names (TriState -> include state 1, CheckBox -> true) or top-level Select string values; otherwise it searches the tag as a plain query string. It does not handle nested groups, top-level TriState/CheckBox, IDs/aliases, fuzzy names or exclusions. Global search passes only raw query + each source's default filter list; it never uses user filter-sheet state.

Representative Keiyoushi patterns (2027-01-01):
- **MangaDex:** static tag UUID->localized-name tables grouped by content/format/genre/theme; `Tag : Filter.TriState` in groups, include -> `includedTags[]=uuid`, exclude -> `excludedTags[]=uuid`, plus AND/OR mode groups, content rating/original language checkbox groups, publication demographic/status, author text filter (resolved via `/author`), sort, created-within. Query prefix syntax `id:`, `ch:`, `grp:`, `author:`, `usr:`, `list:`; details fetch adds author/artist relationships, description, tags, content rating, original language, external links, etc.
- **AsuraScans:** `supportsFilterFetching=true`; `fetchFilterData()` concurrently reads Astro `/browse` genre props and `/creators` authors/artists. Filters: sort, status select, type select, **runtime multi-select genre checkbox group** (comma-joined `genres=slug1,slug2`), creator select, min chapters text. Keiyoushi `KeiSource` caches the filter JSON for ~3 days and backgrounds a 3-attempt refresh; Mihon itself has no knowledge of this, so the first visit can show a "Tap Reset to load filters" hint until the cache fills.
- **Mangakakalot (MangaBox):** static ~170-entry genre Select, sort/status selects; **text search ignores filters** (UI Header warns "Ignored if using text search").
- **GalleryAdults / nhentai.to (tag-heavy):** runtime popular-tag fetch cached; genres grouped A-Z/`#` as nested checkbox groups; separate text filters for include tags/parodies/artists/characters/groups, language/type checkboxes, advanced query syntax `+tag:"name" -artist:"..."`, comma-separated query terms and `-term` exclusions. No Hitomi/E-Hentai extension exists in Keiyoushi at this commit.
- **Mangago:** runtime tri-state genre list -> include/exclude comma lists in path/query; text search ignores filters.
- **J-Novel Club:** select filters for label/status/rentals/sort; tags map directly from JSON to `genres`.

**Takeaway:** Mihon's app layer supplies only widget primitives + a naive tag-click bridge; real tag semantics are per-extension imperative code. Its weaknesses (dead-end nested tags, no persistence, no generic tag click for IDs/namespaces, dynamic fetch left to background cache) are exactly what a declarative Redspine filter schema can improve.

## 3. LNReader

### 3.1 Metadata model and display

`SourceNovel` (app `src/plugins/types/index.ts`): `name`, `path`, `cover?`, optional `author`, `artist`, `status` (Unknown/Ongoing/Completed/Licensed/Publishing Finished/Cancelled/On Hiatus/STUB/Inactive), `summary`, `genres` as a **comma-separated string** (split by app), `chapters`, `totalPages?`. Listing/search `NovelItem` has only name/path/cover. The plugins repo type adds optional `rating`, `ratingCount`, `info` (label/value), but current app does not store/display them.

`NovelInfoHeader`/components: title (tap -> global text search; copy on long-press), author (text + pen icon, hidden if absent), artist (text + palette icon, hidden), status + ` • pluginName`, expandable summary, and a horizontal `NovelGenres` chip list. **Genre chips have no `onPress`** (dead end). Library genre filtering is local only: tri-state include/exclude genre rows persisted in library settings, requiring all included and no excluded genres, case/punctuation-normalized keys with most-common display spelling; separate taxonomy/genre stats screens exist.

### 3.2 Filters and tag-based search

`Filters = Record<key, Filter<T>>` with arbitrary keys and six types: `Text` (string, optional autocomplete), `Picker` (single option string), `Checkbox` (string[]), `Switch` (bool), `XCheckbox` (ExcludableCheckboxGroup: `{include?: string[], exclude?: string[]}` rendered as unchecked -> include -> exclude -> unchecked), `MultiText` (string[] chips, optional autocomplete). Plugin settings are a separate persisted concept (Text/Switch/Select/CheckboxGroup).

Important behavior:
- `popularNovels(page, {showLatestNovels, filters})` gets filters; **`searchNovels(searchTerm, page)` does not accept filters at all**. Filter FAB is hidden when Latest is selected or a query is submitted. Filter state is local, resets on leaving the screen, and defaults come from `plugin.filters`.
- `getFilterSuggestions(filterKey, query)` is the only dynamic filter helper (optional): 250 ms debounce, query >= 2 chars, 5 s timeout, max 6 suggestions, session cache/backoff; used by AO3 (five MultiText autocomplete fields) and NovelFire (tag name->numeric ID index).
- Real plugins demonstrate the tag patterns:
  - **AO3:** separate include `MultiText` fields for fandoms/characters/relationships/additionalTags/excludedTags with autocomplete; tags merged into `genres` for library filtering; search ignores filters.
  - **Royal Road / ScribbleHub / NovelUpdates / LightNovelWorld:** `XCheckbox` genres/tags/content warnings -> repeated include/exclude params (`tagsAdd/tagsRemove`, `gi/ge`, `genres_include[]/genres_exclude[]`); metadata tags merged into one comma `genres` string; search ignores filters.
  - **NovelFire:** MultiText tags + excluded tags, resolves names to IDs via cached tag-list API; category/genre/status/rating/sort filters on popular; search separate.
  - **Madara/LightNovelWP multisrc:** per-source JSON filter lists with `genre[]` checkboxes; generic query param loop; metadata parser merges Genre/Tags labels into `genres`; static options.
  - **No plugin uses a separate `tags` field or namespaced tags.**

**Takeaway:** LNReader proves a generic filter map + tri-state include/exclude + multi-text/autocomplete UI is compact and expressive for tag-heavy sources, but its architecture cannot filter text search and loses tag categories by flattening into a comma string. Redspine can keep its typed metadata while adopting a similarly generic declarative filter schema.


## 4. Redspine current state (our 8 sources as reference)

### 4.1 Descriptor and runtime

- `SourceSearchItem` (`packages/server/src/sources.blood:51-64`, mirrored in `packages/client/src/model.blood` and `model_wire.blood`): `source_id, remote_id, title, author, cover_url, summary, url, in_library, artist, status, genres: Vec<str>`. No `tags`, `language`, `published_at`, `content_rating`, `alt_titles`, `external_links`, `rating`, or provenance/grouped tags. JS `published_at` from Hitomi is dropped by `parse_js_search_items`.
- Metadata mapping already exists in all three parsers:
  - **JSON** (`sources.blood:650-729`): optional `author_path`, `artist_path`, `status_path`, `summary_path`, `genres_path`, `url_path`, `cover_path`. `genres_path` handles arrays of scalar strings or comma-split scalar strings (`optional_path_genres`), **not object arrays** (MangaDex `attributes.tags[].attributes.name.en` cannot be read). Paths are untrimmed; result `url` falls back to the request URL when `url_path` is absent.
  - **HTML** (`sources_html.blood:1062-1103,1324-1397`): optional `author/artist/status/summary/genres_selector` + `_attr`; `genres_selector` extracts a **single** node and splits on commas; no repeated-node list extraction; missing `url_selector` falls back to request URL. Current HTML descriptors declare none of these metadata selectors.
  - **JS** (`sources_js.blood:19-30,800-817,935-982`): script receives `ctx` with `op, query, page, genre, status, order, remote_id, chapter_id, series_id`; can return `author, artist, status, cover/cover_url, summary, url, genres[]`. `exec_js_search` hardcodes page 1; JS feed passes page; search ignores `ctx.order`.
- **Filters** (`sources.blood:44-49,262-318,1126-1132`; `sources_api.blood:83-92,488-687`): only `SourceFilterSpec { genres, statuses, orders: Vec<SourceFilterChoice{label,value}> }`, each max 50 choices, single scalar selection. URL rendering percent-encodes scalar `{genre}`, `{status}`, `{order}` plus `{query}`, `{id}`, `{chapter_id}`, `{page}`, `{offset}`; arbitrary ≤80-char request values are not checked against declared options. JS gets only `ctx.{genre,status,order}`; no multi-select, include/exclude, text, toggle, arbitrary keys, dynamic choices or option serialization/encoding rules.
- **UI** (`packages/client/src/ui_sources_options.blood`, `model_sources.blood`): filter sheet appears only if a source declares choices and renders fixed single-choice `Genre / Status / Order` sections with an Any chip. State is global single strings `source_filter_genre/status/order` on Model, reset on source switch, not persisted per source. Filters are applied to both search and feed requests (`model_sources.blood:1283,1359`). Browse cards show only title + author; source detail shows cover/title/author/summary/chapters/Add to library — **no artist, status, genres/tags or clickable chips**.
- **Source detail has no fetch endpoint:** opening a result reuses the cached search/feed item; only chapters are fetched. Rich details are unavailable if search cards omit them. Add-to-library sends metadata and persists title, single author, description, cover, artist (≤300), status only when exactly `ongoing|completed|hiatus|cancelled|unknown` (other values dropped), genres (≤40, as work genres not personal tags), manifest language (item language unavailable), media kind, source link, chapters. Re-adding/syncing an existing linked work updates chapters/cover only and does not refresh metadata.
- **Library side:** `WorkDetail` has artist/publication_status/language/original_language/content_rating/external_links/alt_titles/genres, but the read-only Work Detail body only shows first genre chip and omits those fields (edit panel has them); personal tags live in a separate sheet, `work_search.tags` is not populated for personal/source tags, `?tag=` is exact personal-tag filtering, and `WorkView` omits language/artist/status/tags.

### 4.2 Per-plugin current reference matrix

| Plugin | Type / version | What it currently returns | What the source exposes / gaps | Filters declared |
|---|---|---|---|---|
| `asura-scans` | JSON 1.4.0 | title, author (= API `artist`), cover, summary, url, id. No separate `artist`, status, genres. | API has separate artist/author, status, type, genres list (characters?), rating/bookmarks; see Asura extension: detail endpoint `/series/{slug}` has author/artist/status/genres/description/alt titles. | none |
| `mangadex` | JSON 1.1.0 | title (fallbacks), cover template, summary, status, id. No author/artist/genres/url. | API `attributes.tags[].attributes.name.en` (needs object-array extraction), author/artist relationship names, language/originalLanguage/contentRating, alt titles; status already mapped. | none |
| `mangakakalot` | HTML+JSON 1.2.0 | title, cover, url, id; JSON chapters via API. | Search card lacks author/status/genres selectors (could map if markup has them); detail page has author/status/genres/description; static genre list exists in Mihon. | none |
| `flame-comics` | HTML 1.0.0 | title (img alt), cover, url, id; `filter_query:true` client-side title filter on /browse. | No author/status/genres/summary selectors; SSR card/detail may expose type/status/genres. | none |
| `hentai2read` | HTML 1.1.0 | title, cover, url, id; pages from embedded Inertia JSON. | No metadata selectors; cards/detail may have tags/artists/parodies/groups; no detail fetch. | none |
| `novgo-net` | HTML 1.4.0 | title, cover, url, id; AJAX chapters. | No author/status/genres/summary selectors; LN detail page likely has author/status/genres/summary; AJAX chapters already proves detail-like fetch pattern. | none |
| `gutendex-books` | JSON 1.0.0 | title, author (`authors.0.name`), summary (`summaries.0`), id. | Gutendex has authors, languages, subjects/bookshelves, copyright, formats/cover URLs, download_count; current paths miss them. URL falls back to request URL. | none |
| `hitomi-la` | JS 1.3.0 | title, author (artists or groups fallback), artist, cover, summary (type · pages · language), url, status (= gallery type), genres = first 12 tags; `published_at` returned but dropped. | Gallery JSON has artists/groups/type/language/date/tags (full list); search script supports namespaced terms (`female:`, `male:`, `artist:`, `group:`, `language:`, etc.) and `-term` exclusions via B-tree/nozomi, but **search ignores order/status**, and language choices are mislabeled under `filters.genres`. | `genres` = 6 languages (English/All/Japanese/Chinese/Korean/Spanish) + `orders`; no statuses/tags |

**Current plugin metadata gaps are systemic:** 7/8 declare no filters; only Hitomi populates genres/artist/status in items; only MangaDex maps status; none expose a separate `tags` field; card-only search results cannot show details that live on the series page.

## 5. Recommended Redspine design

### 5.1 Keep source-local tag vocabulary, add structure (not one global tag enum)

- Keep `genres` (coarse work metadata, existing `work_genre`) and add source-native **tags/facets** on the source side, e.g. `SourceTag { name: str, value?: str, group?: str }` (or `tags: Vec<SourceTag>` + optional `tag_groups`) on `SourceSearchItem`/detail. Why: Mihon/LNReader flattening tags into `genres` loses whether "Action" is a genre, "Content warning" a warning, or a fandom/artist tag; Hitomi tags, AO3 fandoms, MangaDex tag groups, Royal Road tags/warnings and LNReader genre lists need different grouping/namespace. Store normalized lookup key (lowercase/alphanumeric like LNReader `getGenreKey`) alongside display label and source value/ID.
- Add descriptor extraction for grouped/object-array tags: JSON path projection for arrays of objects (e.g. `attributes.tags[].attributes.name.en`) plus optional `group_path`/value path; HTML repeated-node selectors (`genres_selector` should collect all matching nodes, not only the first, with configurable split/trim); JS already accepts `genres[]`, extend result contract with `tags` objects/groups and preserve `published_at`, `language`, `content_rating`, `alt_titles`, `external_links`, author/artist lists where available. Keep missing optional values empty (do not fabricate "unknown" like LNReader refresh does).
- Don't overload `status`: publication status enum is separate from site type/format (Hitomi `manga/doujinshi`, Asura `manhwa/manhua`, MangaDex format tags). Add optional `type`/`format` metadata (or a facet group) so add-to-library does not drop Hitomi types; map known aliases to publication status only where meaningful.
- Import policy: when adding a source work to the library, persist source tags either as library tags (new source-tag provenance, not personal tags) and/or selected genres; expose a predictable default and let user edit. Keep source metadata snapshot/provenance so a future refresh can merge only unlocked/missing fields without overwriting manual edits.

### 5.2 Source detail fetch (needed for tags/author/status)

- Add a descriptor/detail hook (JSON/HTML/JS) like Mihon `getMangaUpdate` / LNReader `parseNovel`: separate list/search card schema from series-detail schema, with detail URL template (`{id}`, `{url}`, `{slug}`) and metadata fields (author/artist/status/genres/tags/description/language/alt titles/external links/rating). Endpoint `POST /api/v1/sources/{id}/details` (or `series`) returns normalized `SourceSeriesDetail`; cache per source+remote_id with TTL; UI opens detail page and fetches enrichment; add-to-library uses detail if loaded (or can fetch it server-side) instead of relying only on a thin search card. This directly matches Mihon extensions where list items are sparse and `getMangaUpdate` fills metadata.
- For HTML sites this allows detail selectors; for JSON MangaDex/Asura use API fields; for JS Hitomi `fetchGallery` already has full gallery info, expose full tags/type/language/date from detail while keeping list cards lean.

### 5.3 Generic declarative filter schema (replacing fixed genre/status/order)

Proposed shape (legacy `genres/statuses/orders` accepted and compiled to it):

```json
"filters": [
  {"key":"language","label":"Language","kind":"select","default":"english","options":[...]},
  {"key":"order","label":"Order","kind":"select","options":[...]},
  {"key":"tags","label":"Tags","kind":"tristate-group","group_by":"group","options":[...]},
  {"key":"author","label":"Author","kind":"text"}
]
```

- Kinds: `select` (single), `checkbox` / `multi-select` (one or repeated param), `tristate` / `excludable-group` (ignore/include/exclude per option, LNReader XCheckbox + Mihon TriState), `text`, `multi-text` with optional autocomplete, `switch`, `sort` (field+direction), `group`/`header` for sectioning. Options can be static (descriptor) or **dynamic** from a fetch hook (Keiyoushi `fetchFilterData` / LNReader autocomplete/NovelFire tag index): descriptor `filter_sources` or JS `fetchFilters(ctx)`/autocomplete callback with cached per-source option catalogs (TTL, stale fallback, retry).
- Generalize request/URL serialization: filter payload as a typed map; placeholders such as `{filter.<key>}`, `{filter.<key>.include}`, `{filter.<key>.exclude}`, or per-filter `param` / repeated-array / comma-join / path style + URL encoding. Support arbitrary query params/headers; JS gets full `ctx.filters` object and must validate/serialize to site syntax (Hitomi namespaced queries, MangaDex `includedTags[]`/AND-OR, Asura comma genres, Gutendex language/subject queries).
- Server validates filter keys/values against declared schema/options (with dynamic catalog snapshot); invalid/stale values fall back safely. Preserve current behavior of applying filters to both search and feed where source supports it, plus declarative metadata like "filters ignored when text query is present" (Mangakakalot/Mangago/LNReader popular-only behavior) or "search query + filters both apply" (MangaDex/Asura). Keep `{page}/{offset}` for search too so JS/JSON search can paginate.
- Per-source persistence: save selected filter state + schema/options version keyed by source id in app settings; reset to defaults on source/schema change; UI shows active count/summary; dynamic option loading should not block opening the sheet (show cached/local defaults + refresh indicator, like Keiyoushi background cache but with explicit reload).

### 5.4 Tag search UX and import

- **Source detail / browse cards:** show author/artist (artist omitted if equal like Mihon), status, language/type, description, and tag/genre chips grouped by facet; missing fields hidden or explicit localized fallback (not fabricated).
- **Tap a tag:** if the active source has a matching filter option (by value/ID or normalized label), open source search with that filter selected (include; optionally long-press/exclude); otherwise run a source search using a source-configured query template (Hitomi `female:...`/`-...`, AO3 freeform tags, text fallback). Offer Copy/search actions; in library, tap tag filters local catalog by normalized tag/genre. This is better than Mihon's exact top-level filter-name match and LNReader's dead chips while respecting per-page differences.
- **Work Detail and library:** display source-imported tags/genres/artist/status/language (and keep personal tags separate); make imported tags searchable via `?tag=`/catalog filters and populate `work_search`/facets appropriately.
- **Hitomi-specific reference:** promote language filter to `Language`, expose full tag list/group facets from gallery info (no 12-tag cap), map type separately from publication status, preserve `published_at`, and wire tag click to namespaced search terms/exclusions; allow order/status on search where supported.

### 5.5 Phases

1. **Descriptor metadata + detail endpoint + UI display** (medium): extend JSON/HTML/JS metadata paths/selectors (object arrays, repeated nodes, tags/groups, language/type/date), add source details endpoint + cache, render metadata/chips on source detail and Work Detail, fix URL fallback, preserve metadata on add-to-library/refresh.
2. **Filter schema v2 + dynamic option catalogs** (medium-high): generic filter definitions/widgets, typed payload, URL/JS serialization, option cache/autocomplete, per-source persistence, membership validation, source UI generic filter sheet; migrate Hitomi (language/order/tags), then MangaDex/Asura/Gutendex/HTML sources.
3. **Tag interactions + library provenance** (medium): clickable source tags -> filter/search/exclude, library tag/genre facets and imported-vs-personal tags, metadata refresh with user-edit locks, plugin fixtures/tests per source.

See [design 14](../design/14-manga-and-light-novels.md), [design 15](../design/15-unified-roadmap.md), [plugins/README.md](../../plugins/README.md) and the source tests `packages/server/src/{sources_tests,sources_html_tests,sources_js_tests}.blood`, `packages/client/src/model_tests.blood`.

## 6. Implementation status (M71, 2027-01-01)

Phases 1–3 landed in M71 (`docs/measurements/M71-source-metadata-tags-filters.md`):

- **Metadata/detail:** `SourceSearchItem`/`SourceSeriesDetail` carry grouped `tags`, `language`, `item_type`, `published_at`, `alt_titles`, `content_rating`, `external_links`, `rating`; JSON `[]` path projection + tag object fields, HTML repeated-node tag selectors/detail hook, JS detail/tags contract; `POST /api/v1/sources/{id}/details` caches per source version+remote id (600 s); source detail UI renders artist/status/type/language/date/ratings and clickable grouped tags; Work Detail shows source metadata + source tags separately from personal tags.
- **Filters v2:** `filters.fields` supports `select`, `multi`, `tristate`, `text`, `multi_text`, `switch`, `sort`, `header`, defaults, static options, `param`/`exclude_param`/`repeat`, `{filter.<key>}` placeholders and JS `ctx.filters`; server validates/normalizes selections; `PUT /api/v1/sources/{id}/filters` persists per-source state; shared filter sheet renders v2 fields with include/exclude chips and text editors; Hitomi/MangaDex/Asura/Gutendex migrated.
- **Tags/library:** tapping source tags runs matching source filters or falls back to a namespaced source search query; `GET /api/v1/works?tag=` matches imported source tags; migration 25 stores `works.item_type` + grouped `works.source_tags`, imported/refreshed from detail metadata with metadata-lock respect for descriptions.
- **Remaining follow-up:** dynamic runtime option catalogs (e.g. full Asura genre/creator list or MangaDex tag catalog fetched/cached from source) and authenticated source login/WebView.
