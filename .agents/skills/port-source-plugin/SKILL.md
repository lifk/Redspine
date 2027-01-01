---
name: port-source-plugin
description: Port Mihon/Keiyoushi (Kotlin) and LNReader (TypeScript) manga, webtoon, and light novel plugins into Redspine declarative JSON source descriptors (`plugins/*.json` and `builtin_source_templates()`). Use when adding, auditing, fixing, or migrating a Redspine source plugin.
---

# Porting Mihon & LNReader Plugins to Redspine

Redspine uses **declarative JSON/HTML source descriptors** (`descriptor_type: "json"` or `"html"`) first, and supports **tier-2 sandboxed JavaScript plugins** (`descriptor_type: "js"`, backed by pure-Blood PsychoScript in `packages/server/src/sources_js.blood`) when a site requires binary index parsing, crypto hashing, or dynamic URL derivation (like `hitomi-la.json`). All descriptors are validated by `packages/server/src/sources.blood` and executed server-side with strict HTTPS + `allowed_hosts` (exact or scoped `*.domain.tld`) + DNS-pinned SSRF checks.

## 1. Read the official upstream plugin first

Before guessing URLs or CSS selectors, inspect the official open-source plugin:

- **Mihon / Keiyoushi (manga & webtoons):**
  `https://api.github.com/repos/keiyoushi/extensions-source/contents/src/<lang>/<source>/`
  Fetch `<Source>.kt`, `Dto.kt`, and `Filters.kt` from `raw.githubusercontent.com/keiyoushi/extensions-source/main/...`.
- **LNReader (light novels):**
  `https://api.github.com/repos/LNReader/lnreader-plugins/contents/plugins/<lang>/`
  Also check `plugins/multisrc/readnovelfull/sources.json` (and other multisrc templates like `madara`, `lightnovelwp`) — many novel sites are multisrc clones sharing one `template.ts`.

Look specifically for:
1. **Hidden JSON/XHR API endpoints** (e.g. `AsuraScans.kt` uses `https://api.asurascans.com/api/series`, much faster and smaller than scraping 240 KB HTML).
2. **All required hosts** (API host, HTML host, cover/image CDN host) — every host fetched by Redspine must be listed in `manifest.allowed_hosts`.
3. **Chapter list loading mechanism** (e.g. LNReader `ajax-chapter-option`, inline `<ul class="list-chapter">`, or embedded Astro/Next.js JSON props).
4. **Anti-hotlink / lazy-load / scrambling traps**:
   - Lazy covers (`data-src`, `data-cfsrc`, `data-original`, `src`, ignore `data:` URIs).
   - Locked/premium flags (`is_premium`, `isLocked`, `platinum`).
   - Scrambled chapter images or custom `Referer` headers (flag these clearly — declarative descriptors cannot run JS/pixel descramblers).
   - Cloudflare/Turnstile/anti-bot gates (never bypass; mark the source unsupported or warn the user).

## 2. Live-probe the real endpoints

Verify live reachability, redirects, response size, and latency (do **not** bypass CAPTCHAs or bot challenges):

```bash
curl -sSL -w "\nHTTP=%{http_code} TIME=%{time_total}s SIZE=%{size_download}B\n" \
  -A "Mozilla/5.0" "<candidate_url>" | head -c 1500
```

Check:
- Does the domain 301-redirect? (e.g. `asuracomic.net` → `asurascans.com`). Use the final canonical HTTPS host.
- What is the **card wrapper element** that contains *all three* of `href`, `title`, and `img`? Never select bare `a[href*="/comics/"]` when a card has separate cover and title `<a>` tags — that produces duplicate `(untitled)` rows. Select the parent card (e.g. `div.series-card`).
- Does every endpoint template have a `/` before `{id}` / `{chapter_id}`? Redspine's `validate_endpoint_url` substitutes `"test-id"` / `"chapter-1"`:
  - **Bad:** `"https://example.com{id}"` → `https://example.comtest-id` → rejected with `url host is not allowlisted`.
  - **Good:** `"https://example.com/{id}"` → `https://example.com/test-id`.

## 3. Map into a Redspine descriptor (`plugins/<id>.json`)

Prefer `descriptor_type: "json"` whenever a clean public JSON API exists; fall back to `descriptor_type: "html"` when only server-rendered HTML is available.

### Required fields
- `manifest`: `id`, `name`, `version` (bump on selector/host changes so installed clients see `Update vX.Y.Z`), `media_kind` (`"manga" | "webtoon" | "light_novel"`), `language`, `allowed_hosts`, `descriptor_type`.
- **HTML descriptors:** `html_search`, `html_chapters`, `html_pages` (plus optional `html_popular` and `html_latest` with `{page}`).
- **JSON descriptors:** `search`, `chapters`, `pages` (plus optional `popular` and `latest`).
- **Optional filter sheets:** top-level `filters: { genres?: [{label, value?}], statuses?: [{label, value?}], orders?: [{label, value?}] }`; use `{genre}`, `{status}`, `{order}` placeholders in search/popular/latest URLs (values are URL-encoded; omitted selections become empty strings).
- **Optional mirror fallbacks:** add `"fallback_urls": ["https://mirror.example/..."]` (max 8) to any JSON/HTML search/popular/latest/chapters/pages endpoint spec. Mirrors use the same placeholders, must appear in `manifest.allowed_hosts`, and are tried in order when the primary fails; total failure reports each mirror's error.
- **Persistent cookies:** the server automatically stores `Set-Cookie` values per source (scoped by domain/path/`Max-Age`, cleared when the source is deleted) and sends matching `Cookie` headers on later source requests — descriptors need no cookie configuration, and Cloudflare/login cookies survive across search/chapter/page fetches.
- **Mixed HTML + JSON endpoints:** `html_*` specs take precedence per endpoint; `search`/`chapters`/`pages` JSON specs are used when the corresponding `html_*` is absent. E.g. `mangakakalot.json` uses HTML search/feeds/pages plus a JSON `chapters` endpoint. Still set `manifest.descriptor_type` to the primary mode (`"html"` or `"json"`).
- **Per-source User-Agent:** `manifest.user_agent` overrides the default browser UA for both source text and image/cover fetches. Use it for benign UA compatibility (e.g. MangaDex rejects browser-like UAs with a JS challenge but serves `"Redspine/0.2"`); never to bypass a bot challenge.
- **HTML `id_transform: "last_segment"`:** extracts the last path segment from an id/href (e.g. `/series/1/token` → `token`, `/manga/slug` → `slug`). Useful when card/chapter links are root-relative paths.
- **HTML `filter_query: true` (search only):** for sites with client-side search and no server query route; fetches the full catalog URL then filters titles case-insensitively by all query tokens (e.g. Flame Comics `/browse`).
- **HTML embedded JSON pages:** `html_pages.json_selector` selects a `<script>` element, parses its text as JSON, and reads `json_items_path` (plus optional `json_url_path`) into page URLs. Script nodes are kept only for this path; normal HTML parsing still skips `<script>`/`<style>`. Hentai2Read reader pages use `script[data-page="app"]` → `props.images`.
- **JSON URL templates and filters:**
  - `cover_url_template` on JSON search/feed specs substitutes URL-encoded `{id}` (remote id) and `{cover}` (value at `cover_path`), e.g. `https://uploads.mangadex.org/covers/{id}/{cover}.512.jpg`.
  - `pages.url_template` substitutes `{value}` (the page item) and any dotted root JSON path `{chapter.hash}` / `{baseUrl}`, e.g. `https://uploads.mangadex.org/data/{chapter.hash}/{value}`.
  - JSON paths support array filters like `relationships[type=cover_art].attributes.fileName` (first array item whose `type` equals `cover_art`).
  - `title_fallback_paths` tries extra paths when a search item's `title_path` is missing (MangaDex often exposes only `ja-ro`/`ko-ro` titles instead of `en`).

### Common Redspine gotchas
- `render_url_template` **percent-encodes** `{query}`, `{id}`, and `{chapter_id}` (so `/` in an extracted ID becomes `%2F`). Prefer bare slugs or verify how the target server accepts encoded paths.
- `exec_search_html` skips blank-title items and deduplicates repeated `remote_id`s, but still pick the cleanest card selector (`div.series-card`, `div.novel-item`, etc.) for speed.
- HTML selectors support tag/`#id`/`.class`, attribute operators (`=`, `*=`, `^=`, `$=`, `~=`, `|=`) and presence, combinators (` `, `>`, `+`, `~`), comma lists, and structural pseudo-classes `:first-child`, `:last-child`, `:only-child`, `:nth-child(odd|even|N)`, `:not(<simple>)`.
- Keep `packages/client/src/model_parsers.blood`'s `builtin_source_templates()` **byte-identical** to minified `plugins/*.json` when shipping a built-in opt-in template, and add the id/name in `source_display_name` / `work_origin_label`. Update `packages/client/src/model_tests.blood` counts/order.
- **Tier-2 PsychoScript JS plugins (`descriptor_type: "js"`):** When a site cannot be expressed declaratively (e.g. `hitomi-la.json`: binary `nozomi` Range index, SHA-256 B-tree search, `galleries/<id>.js`, `gg.js` subdomain/hash mapping), set `manifest.descriptor_type: "js"` and provide a `script` string exporting `const plugin = { async search(ctx), async popular(ctx), async latest(ctx), async chapters(ctx), async pages(ctx) }`. Scripts run in `ps.run_pure` (`ps.NoOs`, no FS/env/process/raw sockets) with strict step/heap/time/request budgets, and every `fetch()` is enforced by `RedspineJsHost` against `manifest.allowed_hosts` (exact or scoped `*.domain.tld`) and `block_private: true`. Keep declarative JSON/HTML as the default for simple sites.

## 4. Validate and test

1. **Byte-for-byte template sync** (for built-in templates):
   Verify minified `plugins/<id>.json` equals the string in `builtin_source_templates()` in `packages/client/src/model_parsers.blood`.
2. **Server descriptor validation test**:
   Add or update a test in `packages/server/src/sources_html_tests.blood` (or `sources_tests.blood`) that decodes the descriptor into `SourceInstallRequest` and asserts `validate_source_descriptor(...).is_ok()`.
3. **Run checks**:
   - `blood check`
   - `blood test packages/client/src/model_tests.blood packages/client/src/model_jobs_tests.blood --engine native`
   - `cd packages/server && blood test src/sources_html_tests.blood` (native — 5 tests use host effects)
   - Rebuild `packages/web/web/surface.wasm` if client code changed.
4. **Update docs/caveats**:
   Record upstream repo reference, any unsupported features (scrambled images, AJAX chapter pagination, premium locks), and tested URLs in `plugins/README.md` or commit message.
