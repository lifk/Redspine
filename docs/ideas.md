# Ideas parking lot

Historical idea parking lot: original notes, constraints and still-unscheduled ideas. **This file is not the TODO list.** [Design 15 — unified roadmap](design/15-unified-roadmap.md) is the single source for current Done/TODO work across all active areas; items promoted into active work (notably manga/light-novel source plugins) are implemented and tracked through [design 14](design/14-manga-and-light-novels.md) and design 15 instead of here.

## Manga / light-novel source plugins (Mihon / LNReader successor)

**Status updated 2027-01-01:** This idea was promoted to active work and is implemented through M68; see [design 14 — Manga, Webtoons & Light Novels](design/14-manga-and-light-novels.md) for architecture and [design 15 — unified roadmap](design/15-unified-roadmap.md) for the single current Done/TODO list. Both declarative descriptors and the confined tier-2 PsychoScript JS plugin runner (validated with Hitomi.la, plugin **v1.3.0**) shipped. The original phased framing below is retained as history:
1. **Phase 1:** Real `media_kind` + **one `Work` with ordered chapters inside** (for **both** Manga/Webtoons **and** Light Novels).
2. **Phase 2:** Server CBZ ingest (`ComicInfo.xml`, natural page sort, safe zip limits) + **infinite-scrolling** reader (priority) + LN illustration tap-to-zoom lightbox.
3. **Phase 3:** Redspine-native Source Plugin API below, **declarative-first** using `dallas-ng/bsoup` (pure Blood 0.0.25 CSS selector port); PsychoScript only as a later escape hatch after verifying compatibility with Blood v0.0.25+.

**Community references checked 2026-12-28 (Blood v0.0.25):**
- `vinny/bloodread` (v0.1.0) — Android CBZ/ZIP (`ComicInfo.xml`), PDF, EPUB reader patterns.
- `dallas-ng/bsoup` — pure-Blood, zero-capability BS4 + Soup Sieve CSS selector port for Phase 3 declarative sources.
- `anomalyco/psychoscript` — confined resumable JS VM (previously tested on 0.0.19; re-verify on 0.0.25 before relying on it).

**Goal:** let Redspine fetch manga/light-novel chapters from user-configured sources like Mihon and LNReader do, without breaking the Blood-native, self-hosted, library-of-record architecture.

### Recommended direction (original design notes; largely implemented server-first — see designs 14–15)

- **Redspine-native Source Plugin API, not binary compatibility.** Do not load Mihon Kotlin APK extensions or promise drop-in LNReader JS plugin support. Define a small typed source contract (manifest, search/popular/latest, details, chapter list, page/resource list) returning normalised Redspine DTOs. Port source logic/patterns as needed.
- **Two-tier sources:** declarative URL/selector/JSON-path descriptors first for simple sites; sandboxed JavaScript via **PsychoScript** as the escape hatch for dynamic logic.
- **PsychoScript is the plugin logic layer only.** Its pure-Blood runtime (`blood/psychoscript`, `caps: []`, host callbacks, limits, snapshots/resume, `ps.run_pure`) runs source JS; the **host owns all I/O**:
  - HTTP/TLS egress, cookies, retries, rate limits, domain allowlists, SSRF checks;
  - HTML/DOM parse + selector service (in Blood, not a browser/Cheerio inside the VM);
  - image/asset downloads straight into the blob store (never through JS memory);
  - per-plugin config/storage/log and execution limits.
- **Server-first runner:** plugins fetch and ingest on the Redspine server so all devices benefit and Android stays free of an interpreter/webview plugin attack surface. Evaluate on-device later only if offline source fetching is required.
- **Safety/operations:** manifest per plugin (id/version/language/allowed hosts/capabilities), signed/versioned plugin bundles, pure `run_pure` with narrow host functions (not generic OS `ps.run`), limits/timeouts, snapshots only where needed, optional worker-process isolation, recorded HTTP/HTML fixture tests. Keep third-party sources opt-in/off by default and respect site terms/rate limits.
- **Known limits:** Cloudflare/JS-challenge pages need a host WebView/browser fallback or stay unsupported; PsychoScript Blood port is young (targets Blood 0.0.19; verify against current pin/Android before relying on it); no bundle of sources; legal/copyright review before any catalogue.

### Open questions for later

- Plugin result DTOs and how chapters/pages map onto Work/Edition/Copy/Asset and reading progress.
- Plugin distribution/signing and update model; per-plugin permissions UX.
- Whether a declarative-only source format covers most targets before adding JS.
- Compatibility/performance of the PsychoScript Blood port on server and Android.
- Optional browser fallback for bot-protected sites; keeping it isolated and user-configured.

See also: [design 15 — unified roadmap](design/15-unified-roadmap.md) (single current TODO source), [design 14 — manga and light novels](design/14-manga-and-light-novels.md), [Blood community ecosystem research](research/08-blood-community-ecosystem.md) and [2026-12-24 update](research/09-blood-ecosystem-2026-12-24.md) (PsychoScript/Blade notes); the older [roadmap §10](design/08-roadmap.md#10-post-v1-candidates-not-scheduled) is historical.
