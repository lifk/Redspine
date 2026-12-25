# Ideas parking lot

Long-horizon ideas **parked** until the core book library/reader is properly taken care of. Nothing here is scheduled, committed or part of v1; entries record the idea and constraints so it can be picked up later without redoing the thinking.

## Manga / light-novel source plugins (Mihon / LNReader successor)

**Parked:** 2026-12-24. **Revisit only after** books (catalog, sync, EPUB/PDF reader, ingest/acquire) are solid.

**Goal:** let Redspine fetch manga/light-novel chapters from user-configured sources like Mihon and LNReader do, without breaking the Blood-native, self-hosted, library-of-record architecture.

### Recommended direction (not decided)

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

See also: [Blood community ecosystem research](research/08-blood-community-ecosystem.md) and [2026-12-24 update](research/09-blood-ecosystem-2026-12-24.md) (PsychoScript/Blade notes), and [roadmap §10](design/08-roadmap.md#10-post-v1-candidates-not-scheduled).
