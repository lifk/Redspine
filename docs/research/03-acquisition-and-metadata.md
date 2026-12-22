# 03 — Acquisition & Metadata Sources

**Sanguine (working title) · research brief · evidence cut-off 2026-12-22**

## 1. Scope, date and method

Scope: (a) how OpenBooks actually works today, (b) alternative book-acquisition channels, (c) metadata providers and how their data can be resolved. This is prior-art research only; it specifies no Sanguine schema, API or code.

**Evidence tags used throughout:** `[verified]` = read in official docs or source, or observed in a live probe on 2026-12-22 · `[vendor claim]` = provider's own marketing/plan page, not independently measured · `[inference]` = our conclusion, not stated by the source.

**Method.** Shallow clone of `evan-buss/openbooks` at HEAD `ad12382` (2025-04-22), full read of Go/CLI/server source and docs; GitHub API for release/repo status; live HTTP probes against Open Library, Internet Archive, Google Books (keyless), Hardcover (unauthenticated), Project Gutenberg, Standard Ebooks, Comic Vine pages, ISBNdb docs/plans, LibraryThing developer pages, W3C/OPDS/EDItEUR/LOC pages. Blocked or inconclusive probes: LibraryThing `/api` (Cloudflare 403), Comic Vine API-terms page (401), BISG/BISAC pages (Cloudflare 403; cited but not fetched through).

## 2. OpenBooks: end-to-end mechanics

Repo status: MIT licence (Evan Buss, 2021), Go 1.19, ~2.4k stars, 43 open issues; **latest release v4.5.0 published 2023-01-08**; last commit 2025-04-22 (`fix: don't decompress an archive that contains multiple files...` #187); not archived `[verified]`.

### 2.1 Pipeline as implemented

| Stage | What the code does | Source |
|---|---|---|
| Connect | TLS TCP to `irc.irchighway.net:6697` by default (`--tls=true`); TLS uses `InsecureSkipVerify: true`; sends `USER`/`NICK`, waits 2 s, then `JOIN #ebooks`. | `irc/irc.go`, `core/irchighway.go`, `cmd/openbooks/main.go` |
| Nick / version | `--name` is required since v4.5.0 (no more random `noun_adjective` nicks). Answers CTCP `\x01VERSION\x01` with a NOTICE containing the configured user-agent; the default is `OpenBooks v4.3.0` (`ircVersion`) while the app version is 4.5.0. Docs say IRC Highway allow-lists approved version strings and blocks others. | `core/irchighway.go`, `cmd/openbooks/main.go`, `docs/docs/irc-notes.md`, `docs/docs/changelog.md` |
| Server list | Collects `353` NAMES lines until `366`, splits on spaces; nicks with prefix `~ & @ % +` are treated as "elevated" download servers, others as regular users. Shown in UI; CLI warns if a download line names an offline server. | `core/reader.go`, `core/server_parser.go`, `cli/util.go` |
| Search | Sends `PRIVMSG #ebooks :@<searchbot> <query>`; searchbot default `search`, documented fallback `searchook`. | `core/irchighway.go`, `docs/docs/configuration.md` |
| Reply classification | Every raw IRC line is matched by substring: `DCC SEND` + `_results_for` → search result; `DCC SEND` otherwise → book file; NOTICE with `Sorry` → no results, `try another server` → bad server, `has been accepted` → queued, `matches` → count; `PING` → PONG; `\x01VERSION\x01` → version reply. Handlers run as goroutines. | `core/reader.go` |
| Search results | The result DCC is downloaded and extracted, then each line starting `!` is parsed as `!Server Author - Title.<ext> ::INFO:: <size>`; known extensions: epub, mobi, azw3, html, rtf, pdf, cdr, lit, cbr, doc, htm, jpg, txt, rar, zip; for .rar/.zip the real format is guessed from the title; a `%hash%` author prefix is stripped in V2; lines without `::INFO::`/ext are logged as parse errors. | `core/search_parser.go`, `server/irc_events.go` |
| Download request | The client echoes the selected result's full line (e.g. `!Oatmeal - F. Scott Fitzgerald - The Great Gatsby.epub ::INFO:: ...`) back to `#ebooks`; the server/bot then offers a file via a `DCC SEND`. | `core/irchighway.go`, `cli.go`, `mock/irc_server.go` |
| DCC receive | Regex `DCC SEND "?(.+[^"])"? (\d+) (\d+) (\d+)`: filename, 32-bit-integer IPv4, port, byte size. Opens plain TCP to that IP:port and reads exactly `Size` bytes (no EOF reliance, no TLS, no deadline, no resume, no checksum/hash verification). | `dcc/dcc.go`, `core/file.go` |
| Extraction | Writes `<dir>/books/<filename>.temp`. If the name is a recognised archive (mholt/archiver v3), walks it: exactly one file → extract it and delete the archive; more than one file → deliver the archive itself (commit `ad12382`/#187). | `util/archiver.go`, `core/file.go` |
| Delivery | Server mode pushes file name/path over WebSocket for browser download, or serves `/library/*`; without `--persist` the file is deleted after serving. CLI writes to `--dir` with a progress bar. | `server/routes.go`, `server/messages.go`, `cli/handlers.go` |

### 2.2 Architecture, state, configuration, limits

- **Topology:** Go server (chi router, gorilla/websocket) embeds a React/Redux SPA; CLI is a separate interactive mode or one-shot `search`/`download` commands; an optional desktop webview build exists `[verified]`.
- **One IRC connection per WebSocket client; one client at a time.** A cookie `OpenBooks` (UUID) identifies a client; a second concurrent WebSocket, invalid UUID, or any existing client is rejected with HTTP 400. WebSocket close immediately disconnects IRC. Origin checking is disabled (`CheckOrigin = true`); no authentication beyond the cookie `[verified]`.
- **Persistence:** none beyond downloaded files. In memory: client map and `Repository{servers}` (NAMES list only). No database, no search/download history, no job records. `--persist` keeps files under `<dir>/books` (Docker default `/books`); `/library` just lists that directory and skips dot-files/`.temp` `[verified]`.
- **Rate limiting / queueing:** server holds a mutex-guarded `lastSearch`; searches closer than `--rate-limit` (default and enforced minimum 10 s) are rejected with a wait message. CLI uses mtime of `$TMPDIR/.openbooks` and sleeps until 15 s after the previous search. Docs state IRC Highway admins complained about excessive/searches without downloads and blocked automated tools; OpenBooks' mitigations are the 10 s limit and the allow-listed VERSION string. There is **no queue, no search timeout, no download timeout, no retry, and no reconnect** (listed in `todo`) `[verified]`.
- **Config:** command-line flags only — global `--name` (required), `--searchbot`, `--server`, `--tls`, `--useragent`, `--log`; server `--dir`, `--persist`, `--no-browser-downloads`, `--basepath`, `--port` (5228), `--rate-limit`; CLI `--dir`. Docker sets `BASE_PATH` env and entrypoint `server --dir /books --port 80`; config files/env vars are documented as future work `[verified]`.

### 2.3 Reuse and risk assessment

| Component | Reusable? | Risks / what must change for Sanguine |
|---|---|---|
| MIT licence | Yes, with attribution `[verified]` | Code is small and readable; porting/rewriting in another runtime is realistic. |
| IRC event classifier + CTCP VERSION + PING/PONG | Concept reusable | Substring matching is brittle; no real IRC line parser; TLS verification is disabled (MITM). Honest client identification is required by upstream; impersonating an allow-listed OpenBooks version is not acceptable `[inference]`. |
| DCC SEND receiver | Concept reusable | Connects to any IP:port advertised by an IRC peer (SSRF into private/loopback networks if Sanguine runs on a LAN server); unauthenticated/plaintext; declared size trusted; no hash; no timeout `[inference]`. Needs IP/port policy, size cap, deadlines, quarantine. |
| Archive extraction | Policy reusable (single file else archive) | Filename from DCC string and archive entries is attacker-controlled and joined into paths (traversal risk); archive bombs; no content-type checks `[inference]`. Needs basename sanitisation, sandboxed extractor, CPU/disk limits, extension allow-list. |
| Search-result parser | Reusable format knowledge | Only recognises a fixed extension list and `::INFO::`; real-world parse errors are logged and tolerated. |
| Server/UI layer | Low | Single-client, cookie-only, no progress, no persistence; Sanguine needs its own API/auth/job model. |
| Legal / channel | Do not depend on it | `#ebooks` distributes copyrighted ebooks without publisher authorisation; OpenBooks itself says it "does not host any content... single-purpose IRC client". Running the module shifts responsibility to the operator; keep it opt-in, user-configured and off by default `[inference]`. |

**Etiquette and abuse constraints:** rate limits and VERSION allow-listing exist because IRC Highway will block clients; volunteers' download servers go offline and requests then never complete; searches can sit in a queue; searches without intent to download were explicitly called out as abuse `[verified]` (OpenBooks `irc-notes`). Any Sanguine adapter should therefore serialise searches per instance, persist a visible "waiting for bot" state, cancel stale waits, and never poll or auto-retry searches `[inference]`.

### 2.4 Gaps and failure modes worth knowing

- **Release drift:** the last GitHub release is v4.5.0 (2023-01-08) even though master has a 2025-04-22 fix commit; docs tell users only the latest release is supported, so the unreleased archive fix #187 is not in the published binaries `[verified]`.
- **No lifecycle handling:** no search timeout (a dead bot or offline download server leaves the request pending forever), no download timeout, no resume, no retry, no IRC reconnect after WebSocket drop, and no download-progress events in server mode `[verified]` (code + `todo`).
- **Parser fragility:** `parseLineV2` loops over every extension without breaking and takes the last match, so titles containing extension-like substrings can be mis-split; result format depends on the bot's current output and parse errors are only logged `[verified]` (code) / `[inference]` (impact).
- **Version gate:** the allow-list is enforced upstream via the CTCP VERSION reply; a new client with a different string may be blocked until IRC Highway approves it, and faking an approved OpenBooks version would be impersonation `[verified]` (mechanism) / `[inference]` (policy).
- **Trust boundary:** the IRC peer, the DCC sender, the archive and the ebook file are all untrusted inputs to a process that runs on the owner's network; OpenBooks applies no sandboxing, type checks or scanning `[verified]` (absent from source) / `[inference]` (risk).

## 3. Acquisition sources

| Source | What it offers | Access / protocol | Legality and terms | Sanguine timing |
|---|---|---|---|---|
| **Project Gutenberg** | ~public-domain ebooks, EPUB/Kindle/HTML/text, daily-updated catalog | OPDS 1.x feed `/ebooks/search.opds/` (200, Atom XML); JSON OPDS2 "currently available for testing... contact us"; `pg_catalog.csv`, RDF and MARC dumps in `/cache/epub/feeds/`; `robots.txt` disallows `/ebooks/search`; terms: site is "intended for human users only", automated access may be blocked; bulk users must use mirrors | Public domain in the US; non-US users must check local law; Project Gutenberg trademark/licence terms apply | **v1** (public-domain catalog + OPDS; use dumps/mirrors, not scraping) `[verified]` |
| **Standard Ebooks** | Carefully produced public-domain ebooks | New-releases Atom feed `/feeds/atom/new-releases` is open (200); OPDS feed `/feeds/opds` returned **401** for anonymous fetch; docs state feeds other than new releases and bulk downloads require Patrons Circle membership | Content produced by Standard Ebooks is CC0; third-party site content may be copyrighted | **v1**: new-releases Atom/manual import; full OPDS only with user's own membership access `[verified]` |
| **Open Library / Internet Archive** | Metadata plus scanned books | Public-domain scans downloadable; lending items return `access-restricted-item: true`, private page/EPUB/PDF files and only ACS-encrypted PDF / LCP-encrypted EPUB are exposed; borrowing needs an IA/OL account and a DRM reader; metadata/search via IA APIs | Hachette v. Internet Archive: Second Circuit rejected the CDL fair-use defence on 2024-09-04 (Copyright Alliance summary); do not download restricted files or strip DRM | **v1**: public-domain scans and read-only links to borrow pages; **never** DRM bypass `[verified]` |
| **OPDS catalogs** | Browse/search/download from OPDS servers (Calibre Content Server, Calibre-Web, Gutenberg, member feeds, others) | OPDS 1.2 (Atom + Dublin Core, 2018) and OPDS 2.0 (Readium Web Publication Manifest, JSON-LD, living standard); some servers negotiate via `Accept: application/opds+json` | Depends on catalog; client must respect auth and catalogue terms | **v1**: user-added OPDS catalogs with optional basic/auth credentials `[verified]` |
| **Calibre / Calibre-Web** | Local library import and server | Calibre Content Server has OPDS; Calibre library = `metadata.db` (SQLite) plus OPF sidecars; `calibredb` supports `--as-opf`, `set_metadata`, `backup_metadata`, `embed_metadata`. Calibre-Web (GPLv3) serves `/opds` and uses a Calibre DB | User's own library; GPL applies only if Sanguine links its code (do not) | **v1**: read-only import (OPDS or DB/OPF files); not a metadata authority `[inference]` `[verified]` |
| **Readarr-style indexers** | Automated "want a book → grab a file" | Readarr was **retired** (Servarr wiki, 2025-06-27 announcement) because its metadata "has become unusable" and the Open Library migration stalled; community proxy `rreading-glasses` fronts other metadata; Prowlarr/Usenet/Torrent indexer ecosystem (Books category 7000/7020) draws heavily on unlicensed sources | Unlicensed redistribution; legal and malware risk | **Excluded**; no torrent/usenet indexer integration by default `[verified]` (projects/categories) / `[inference]` (assessment) |
| **DRM-free stores / publishers** | Purchased ebooks | No common catalog API found; Leanpub's API manages an author's own books, not store browsing; Baen Ebooks sells DRM-free files; bought files are imported manually (EPUB/PDF) | User's purchased copies; store terms vary | **v1**: manual file upload + embedded-metadata extraction; no store integration `[verified]` |
| **Shadow libraries** (Library Genesis, Z-Library, Anna's Archive, IRC Highway `#ebooks`) | Unauthorised copies | N/A | Copyright infringement; Sanguine must not host, index, bundle or auto-enable these | **Excluded from core**; optional user-configured IRC module is the only tie to such a channel `[inference]` |

**Recommendation.** v1 should be metadata-first: ISBN/manual entry, file-embedded metadata, Open Library + Google Books/Hardcover (with keys), plus *legal* ebook sources (Gutenberg catalog/OPDS, Standard Ebooks new-releases, user OPDS, manual DRM-free imports, public-domain IA items). The IRC acquisition module belongs in a separately deployed, disabled-by-default plug-in added after the catalog and reader are solid; its server/channel/bot/nick are user-entered configuration, never bundled content.

## 4. Metadata providers

| Provider | Accepted identifiers | Auth, quota, cost | Coverage and useful fields | Licence / terms / risks |
|---|---|---|---|---|
| **Open Library** | ISBN-10/13, OCLC, LCCN, OLID (Books API `bibkeys=`; `search.json` exposes `isbn`, `lccn`, `oclc`, `id_goodreads`, `id_librarything`, `ia`) `[verified]` | No auth. Default **1 req/s**; **3 req/s** with `User-Agent` naming app + contact email. Monthly dumps: editions ~9.2 GB, works ~2.9 GB, all 12.4 GB, complete 29.6 GB; ratings/reading-log dumps. Covers API (do not crawl; bulk on archive.org) `[verified]` | Very broad library/community catalogue; strong editions, identifiers, subjects, public-domain links; trade metadata uneven. Work subjects are uncontrolled/multilingual (e.g. "Fantastic Mr. Fox" has 31 subjects incl. "Interviews", "Welsh authors"); work `genres` are tag keys like `/tags/OL169T` `[verified]` | API docs: "not intended to serve as a data backend for third-party services", no HTML scraping, no multi-IP spreading, cache, don't bulk-download via API. Data: public-domain catalogue, contributions CC0 `[verified]` |
| **Google Books** | Volume ID; ISBN via `q=isbn:...`; `volumeInfo.industryIdentifiers` (ISBN_10/ISBN_13 etc.) `[verified]` | Public-data requests "must be accompanied by" an API key or OAuth token. Keyless probe on 2026-12-22 returned **HTTP 429** with `Quota exceeded ... Queries per day` on Google's shared consumer project. No published default quota; per-project quota is read in Cloud console (community reports ~1,000/day) `[verified]`/`[vendor claim]` | Huge catalogue incl. in-print trade books. Fields: title, subtitle, authors, publisher, publishedDate, description, pageCount, dimensions, printType, mainCategory, categories, averageRating, ratingsCount, imageLinks, language, previewLink, infoLink, canonicalVolumeLink. No series field in the Volume schema fetched; duplicate/ghost records and inconsistent categories are known `[verified]`/`[inference]` | Books API ToS: may not charge users without separate agreement/written permission; removal obligations for allegedly infringing content `[verified]`. Third-party summaries also report "Experimental" API status and branding rules requiring Google attribution and links `[vendor claim]` (branding page not fetched) |
| **Hardcover** | Book/edition HC IDs; editions carry `isbn_10`, `isbn_13`, `asin`, format, pages, publisher, release date, language, cover images; books carry `book_series` / featured series + position, `book_mappings`, `cached_tags`; search results expose genres (top 5), moods, ISBNs, series, ratings `[verified]` | GraphQL POST `https://api.hardcover.app/v1/graphql`; PAT from account settings (scoped, expiring) or OAuth; no Authorization → 400. Beta. Free: **5,000 req/day, burst 10, 60/min**; Supporter: **50,000/day, burst 15, 60/min**. Each top-level field counts as a request; burst overflow is 403; `RateLimit`/`RateLimit-Policy`/`Retry-After` headers; query timeout 30 s (search 2 s) `[verified]` | Strong reader-facing series, genres/moods, editions and covers; community-maintained. "API is still heavily in flux... may reset tokens without notice" `[verified]` | Commercial/public sites may not use user-owned data (libraries, reviews, lists, etc.) unless authorised; aggregate data allowed with attribution; data "at your own risk"; no LLM training; user-uploaded images → DMCA policy advised; recommendation to use OAuth rather than PAT for user-facing apps `[verified]` |
| **ISBNdb** | ISBN-10/13 only in documented endpoints (`/book/{isbn}`, `POST /books` bulk, `/books/{query}`, `/search/books`, Thema endpoints, `/feeds/books/updates`) `[verified]` | API key in `Authorization` header. Paid: Basic **$14.99/mo** (5,000 searches/day, 1 req/s), Premium **$35.99** (15,000, 3/s), Pro **$99.99** (50,000, 5/s), Academic $7.50/mo, Nonprofit $0; searches counted per result returned or per ISBN in bulk; daily reset 00:00 UTC; 429 + Retry-After `[vendor claim]` (docs/plans read 2026-12-22) | Vendor claims ~123M books and up to 20 fields incl. synopsis, genres, **Thema codes**, cover thumbnail, related ISBNs, weight/dimensions; bulk 100 ISBNs (Basic) / 1,000 (Premium+) `[vendor claim]` | Commercial paid service; terms/conditions not fully reviewed; cost and vendor lock-in for a personal server; no OCLC/LCCN |
| **Internet Archive** | IA identifier, ISBN, OCLC, LCCN via Metadata API `/metadata/{id}` and advanced search `advancedsearch.php?...&output=json`; records expose `collection`, `access-restricted-item`, `isbn`, `oclc`, `lccn`, `openlibrary_edition`, `creator`, `publisher`, `date`, `language`, `subject`, OCR files `[verified]` | No auth for metadata. Automated access policy: descriptive `User-Agent` (tool + version), delays for bulk, honour 429/`Retry-After`, cache, prefer bulk endpoints `[verified]` | Millions of scans, MARC/OCR/full text; quality varies by scanner/edition; lending status must be checked per item | Mixed: public domain/CC0-style items vs lending items under dispute; CDL fair use rejected on appeal (2024); borrowing produces DRM files only `[verified]` |
| **LibraryThing** | Tokenised `thingISBN` (ISBN → other edition ISBNs) and `thingTitle`; no general bibliographic data API ("does not offer bibliographic data"); JSON Books API listed as disabled until further notice (note dated 2024-12-09) `[verified]` | Account + developer token required; **1 req/s**, non-commercial only, access revocable `[verified]` | Useful only for work→edition clustering; not a core metadata source | API terms: non-commercial only, 1 req/s, revocable `[verified]` |
| **Goodreads** | No supported API. Goodreads IDs still appear inside Open Library edition `identifiers` and Hardcover links/mappings `[verified]` | No new developer keys since 2020-12-08; `goodreads.com/api` redirects to the homepage in our 2026-12-22 probe `[verified]` | Large reader data but unreachable officially; scraping conflicts with ToS `[inference]` | Do not build on it; carry the ID as a cross-reference only |
| **Comic Vine** | Comic Vine resource IDs; name search; `/volumes`, `/issues`, characters, credits etc.; issue fields include `issue_number`, `cover_date`, credits, description, image; no ISBN found in the issue resource fields read `[verified]` | Free API key tied to a logged-in account; JSON/XML. **200 requests per resource per hour**, plus velocity detection/blocks; cache responses `[verified]` | Good mainstream US comics volume/issue data; weak for ISBN-based book metadata or indie/foreign comics `[inference]` | **Non-commercial use only**; link back; no redistribution/"reproduce on any other medium"; refusal of access reserved `[verified]` |

### 4.1 Metadata inside ebook and PDF files

- **EPUB 3.3 (W3C Recommendation, 13 January 2026):** the package document (OPF) carries Dublin Core metadata — `dc:identifier`, `dc:title`, `dc:language` required; `dc:creator`, `dc:contributor`, `dc:date`, `dc:publisher`, `dc:subject`, `dc:description`, plus refined `meta` properties; `belongs-to-collection`/`group-position` can express series and volume `[verified]` (spec read). Calibre-specific series/sort fields are extensions not covered by the W3C spec `[inference]`.
- **PDF:** XMP metadata (ISO 16684-1) and DocInfo dictionaries typically expose `dc:title`, `dc:creator`, `dc:description`, `dc:subject`, `pdf:Keywords`; often missing or stale, so treat as low-confidence hints `[inference]`. PDF parsing is needed for ISBN extraction; do not assume ISBN presence `[inference]`.
- **Calibre:** library root holds `metadata.db` (SQLite); Calibre can write OPF sidecars and embed metadata into files (`calibredb --as-opf`, `set_metadata`, `embed_metadata` documented) `[verified]`. A Calibre/OPF importer is therefore a high-value migration path for self-hosters `[inference]`.
- **CBZ/CBR comics:** metadata is usually filename/pages only (ComicInfo.xml is a community convention, not verified here) `[inference]`; rely on Comic Vine + filename parsing.

### 4.2 Quick verdicts for Sanguine

| Provider | Verdict for Sanguine | Main caveat |
|---|---|---|
| File-embedded (EPUB OPF, XMP/PDF, Calibre OPF) | Always run first on uploaded files | Incomplete/inconsistent; low trust for descriptive fields |
| Open Library | Primary free backbone: identifiers, editions, subjects, covers, dumps | Rate limits and "not a backend" guideline; noisy subjects; cache + UA |
| Google Books | Secondary for descriptions/categories/covers of in-print titles | User API key required in practice; quota unclear; attribution/no-fee terms |
| Hardcover | Best free source for series, reading genres/moods, editions (ISBN/ASIN) and covers | Token required; beta instability; daily and burst limits; user-data restrictions |
| ISBNdb | Optional paid enrichment (Thema, synopsis, dimensions) if the quality gap justifies cost | Paid only, counted quotas, terms not fully reviewed |
| Internet Archive | Metadata, public-domain acquisitions, read-only loan links | Never fetch encrypted lending files; UA/backoff policy |
| Comic Vine | Comics metadata (volumes/issues/characters) | Non-commercial, link-back, 200 req/resource/hour, no ISBN on issues |
| LibraryThing | Optional `thingISBN` edition clustering | No general metadata API; non-commercial, 1 req/s |
| Goodreads | Do not depend on it | API closed to new keys since 2020 |

## 5. Metadata resolution: inputs and pitfalls

### 5.1 Identifier priority

1. **Local identity**: the user's manually entered record/override and the book's own file metadata (OPF/XMP) → never silently replaced.
2. **Exact edition identifiers**: valid ISBN-13 (check digit verified; normalise hyphens; convert to ISBN-10 where needed), ISBN-10 (from barcode scan, typed entry or file metadata), then ASIN (ebook/Kindle editions; Hardcover editions carry it).
3. **Work-level identifiers**: Open Library Work/OLID, Hardcover book ID, Internet Archive identifier, OCLC/LCCN (library records), Goodreads ID only as a cross-reference.
4. **Fuzzy match** on normalised title + author + year/publisher, only as last resort and always shown as a candidate.

Keep **edition** and **work** separate: ISBN/ASIN/pages/publisher identify an edition; series/genres/subjects usually belong to the work `[inference]`. Open Library's legacy Books API toggles between records by ISBN/OCLC/LCCN/OLID, while `search.json` is better for batched multi-field lookups `[verified]`. Reject invalid check digits and resolve ISBN-10/13 equivalence before querying; one scan can legitimately map to several source records `[inference]`.

### 5.2 Field-level provenance, conflicts, overrides

- Store every field with **source, source record ID, fetched timestamp, confidence, and method** (manual / embedded / identifier match / fuzzy); store the merged value separately from candidate observations `[inference]`.
- Precedence is per field, not per source: manual override > user-confirmed > file-embedded identifiers/publisher > ISBN-specific trade metadata > library/community metadata > fuzzy/aggregate `[inference]`. If two high-trust sources disagree (e.g. page count or publish date), keep both and flag the field "needs review" rather than picking silently `[inference]`.
- Manual overrides must be pin-able per field and survive re-enrichment; display "from Open Library / Google Books / Hardcover / user" with links/attribution where terms require it (Google, Hardcover aggregates, Comic Vine link-back, OL User-Agent) `[inference]` (terms `[verified]`).
- Respect source scope: do not accept a work-level subject/genre as edition fact, and do not copy ratings across providers `[inference]`.

### 5.3 Confidence inputs

Identifier type (ISBN exact > OCLC/LCCN > title/author > web search), exactness of identifier-to-record match (edition vs work), freshness, number of independent sources agreeing on the field, source authority per field type, whether value was parsed from a file or inferred, and user confirmation `[inference]`. Expose the reason, not just a number; use thresholds to decide auto-apply vs show-candidates `[inference]`.

### 5.4 Batch enrichment and polite caching

- One queue per provider with its own token bucket: Open Library 1 req/s (3 with UA+email), Hardcover daily + burst + per-minute budgets and per-field cost, ISBNdb plan limits, IA delays + Retry-After, Comic Vine 200/hour/resource `[verified]`. Batch where APIs allow (OL `search.json`, ISBNdb `POST /books`), key caches by provider+identifier, cache negative results, exponential backoff on 429/5xx `[inference]`.
- Prefer bulk datasets over API loops for initial seeding: Open Library monthly dumps and Gutenberg catalog CSV/RDF `[verified]`. Never block saving a physical book on network calls; mark records "enrichment pending" and run asynchronously `[inference]`.

### 5.5 Cover selection

Order: user-uploaded scan/photo → cover extracted from the ebook/PDF/CBZ → cover matched by exact ISBN (OL Covers API by ISBN; Google `imageLinks`; Hardcover edition image; ISBNdb thumbnail) → work/volume-level fallback; prefer portrait, deduplicate by content hash, cache thumbnails, and record provenance + "no cover" state `[inference]`. Do not crawl OL's covers API; use `covers.openlibrary.org` URLs/its bulk dump `[verified]`.

### 5.6 Genres vs subjects (do not collapse them)

| Vocabulary | Nature | What to expect |
|---|---|---|
| **BISAC** (Book Industry Study Group) | Trade/retail subject headings, alphanumeric codes (e.g. FIC…), publisher-assigned | Consistent codes when present, but marketing-oriented and sparse in free sources; BISG pages were Cloudflare-blocked to our probe `[verified]` (blocked) / `[inference]` |
| **BIC** | Older UK trade subject categories, largely superseded by Thema `[inference]` | Rare in modern APIs; site returned 403 to our probe |
| **Thema** (EDItEUR, v1.6) | International trade subject scheme, hierarchical codes | Offered by ISBNdb's subject endpoints and book metadata; good for international trade books `[verified]` |
| **LCSH** (Library of Congress) | Controlled library vocabulary, pre-coordinated headings with subdivisions | Authoritative but library-style strings (e.g. "Foxes — Fiction"); free files published by LOC `[verified]` |
| **Open Library subjects / genres** | Uncontrolled community tags, multilingual, duplicates; work `genres` are tag keys | Useful as search tags only; do not treat as a genre taxonomy `[verified]` |
| **Google Books categories / mainCategory** | Publisher/Google-supplied, BISAC-like strings | Inconsistent granularity and completeness `[inference]`; present on the Volume resource `[verified]` |
| **Hardcover genres / moods** | Curated reader-facing labels (top 5 in search results) | Good UX suggestions for fiction; not a library/trade standard `[verified]` (fields) / `[inference]` (quality) |
| **Comic Vine** | Issue/volume/character/story-arc taxonomy | Use for comics instead of book subject schemes `[verified]` |

**Design input:** keep a Sanguine/user-owned canonical genre taxonomy separate from raw provider subjects. Store raw terms with `scheme` (`bisac`, `bic`, `thema`, `lcsh`, `ol`, `google`, `hardcover`, `user`), code/label, provenance and confidence; map to canonical genres via explicit rules, and never auto-map noisy OL subjects into user-facing genres without review `[inference]`.

### 5.7 Pitfalls checklist

- **Edition ≠ work:** ISBN, ASIN, publisher, page count, cover and publication date belong to an edition; series placement, genres and subjects usually belong to the work `[inference]`.
- **Identifier hygiene:** normalise hyphens/spaces, validate ISBN-10/13 check digits, convert 978-prefixed ISBN-10↔13, keep leading zeros (ISBNdb's changelog records a Dec-2026 fix for dropped leading zeros in form posts — a reminder to send JSON and test 0-prefixed ISBN-10s) `[verified]`.
- **Same identifier, different records:** one ISBN can return different titles/publishers/dates at different providers; keep both observations and let field policies decide `[inference]`.
- **Quota accounting models differ:** requests/minute (OL, Hardcover), requests/day (Hardcover, ISBNdb), results returned (ISBNdb), per resource per hour (Comic Vine), per top-level GraphQL field (Hardcover); a budget made for one provider will overspend on another `[verified]`.
- **Key presence matters:** Google Books keyless calls can fail with daily-quota errors; Hardcover calls without a token fail; surface "provider not configured" instead of silently degrading `[verified]`.
- **Uncontrolled subjects:** OL subjects mix languages and roles (people, places, genres, library headings); never promote them to canonical genres automatically `[verified]` (sample data) / `[inference]` (rule).
- **Ratings/reviews are not portable:** they belong to each provider's community and should be shown with source attribution, not merged `[inference]`.
- **Bulk vs API:** OL dumps are 9–30 GB; Gutenberg catalog and OPDS are the lightweight public-domain bulk path `[verified]`.

## 6. Implications for Sanguine

### 6.1 Module boundaries

- **Catalog core** owns books, editions, files (hash, format, source), overrides, provenance and canonical genres; it must work fully offline with no metadata or acquisition modules `[inference]`.
- **Metadata module** = provider adapters (Open Library, Google Books, Hardcover, optional ISBNdb, IA, Comic Vine, file extractors, OPDS/Calibre importers) + normaliser + merge/conflict engine. Adapters are keyed plugins; unconfigured providers stay hidden; secrets live in server-side config, never in the client `[inference]`.
- **Acquisition module** = separate optional service/worker (own process recommended; language-agnostic sidecar so Blood isn't blocked, and because OpenBooks' Go code cannot run inside Blood) exposing search/submit/status APIs to the server. IRC transport, DCC receiver and archive extractor belong here, not in core `[inference]`.
- OpenBooks is MIT-licensed: its parser regexes, event identifiers and single-file archive rule can be reused with attribution, but the DCC/IRC code needs hardening before any use `[verified]` (licence) / `[inference]` (hardening).

### 6.2 Queues and job model

- Separate persistent queues: metadata enrichment (batched, low priority), cover fetch, import (file/OPDS/Calibre), acquisition-search (single-flight per provider; IRC one connection and ≥10 s between searches), acquisition-download (bounded concurrency, progress, cancel, deadline), extraction (sandboxed, resource-limited) `[inference]`.
- States: queued → running → waiting-for-remote (bot queue / DCC offer) → completed / needs-review / failed. Persist attempts, provider rate-limit windows, idempotency keys and next-retry time so restarts neither lose jobs nor double-search `[inference]`.
- Never search without a user-initiated intent; surface rate-limit/quota waits honestly; on provider 429/`Retry-After` pause the whole provider queue `[inference]`.

### 6.3 Safety requirements for the acquisition module

- No hard-coded upstream network/channel/bot: require user-entered server, channel, search bot, nick; require non-anonymous nick; refuse empty config; disabled unless explicitly enabled `[inference]`.
- Identify the client honestly (real product/version string); do not impersonate allow-listed OpenBooks versions; stop and surface upstream bans/errors `[inference]`.
- DCC/network: verify advertised IP is not loopback/private/link-local/multicast, allow-list ports or at least block privileged ports, enforce timeouts and byte cap, verify size/hash when provided, reject executable/MIME-mismatched payloads, extract only in sandbox with path-traversal protection and size/ratio limits, store downloads quarantined and never serve untrusted files inline from the app origin (force attachment, CSP, separate origin) `[inference]`.
- Run virus scanning if available; keep original + extracted file hashes; make "unverified external file" a visible state `[inference]`.

### 6.4 Policy

Sanguine does not host or redistribute copyrighted files, does not bundle or auto-enable IRC acquisition, and does not integrate shadow libraries, torrent/usenet indexers or DRM circumvention. The IRC module is user-configured, off by default, and documented with a clear notice that users are responsible for the legality of what they download and for upstream etiquette; IA lending items are linked, never fetched via their encrypted files. Provider terms apply per adapter (OL User-Agent/limits, Google key/attribution/no-charging, Hardcover OAuth for user-facing use, Comic Vine non-commercial + link-back, IA User-Agent/backoff) `[inference]` (terms `[verified]`).

### 6.5 Open questions to verify before building

- **ISBNdb terms and record schema** for a single-user paid account (the plans and API docs were read; the Terms and Conditions page was not).
- **Hardcover beta terms after OAuth launch:** docs list OAuth, deeper query limits and rate/plan changes on the roadmap; re-check limits and commercial rules near implementation `[verified]` (roadmap exists).
- **IRC Highway client acceptance today:** whether a non-OpenBooks client/version is welcome or blocked was not tested (no IRC connection was made for this research); this must be established with the upstream admins before shipping any module `[inference]`.
- **Gutenberg OPDS2 JSON access** ("contact us for details") and the announced sunset of XML OPDS feeds in 2027 `[verified]`; plan for both feed versions.
- **IA borrowing/DRM details beyond metadata** were not investigated further because the lending files are encrypted and CDL was rejected on appeal; treat as out of scope `[inference]`.

## 7. Sources

**OpenBooks** — https://github.com/evan-buss/openbooks · clone `ad12382` (2025-04-22): `core/irchighway.go`, `core/reader.go`, `core/search_parser.go`, `core/server_parser.go`, `core/file.go`, `irc/irc.go`, `dcc/dcc.go`, `util/archiver.go`, `server/routes.go`, `server/websocket_requests.go`, `server/irc_events.go`, `cli/cli.go`, `cmd/openbooks/cli.go`, `cmd/openbooks/main.go`, `mock/irc_server.go`, `LICENSE` `[verified]`
https://github.com/evan-buss/openbooks/releases/tag/v4.5.0 (2023-01-08) · https://api.github.com/repos/evan-buss/openbooks `[verified]`
https://github.com/evan-buss/openbooks/blob/master/docs/docs/irc-notes.md · `docs/docs/configuration.md` · `docs/docs/developers/architecture.md` `[verified]`

**Acquisition** — https://www.gutenberg.org/ebooks/offline_catalogs.html · https://www.gutenberg.org/robots.txt · https://www.gutenberg.org/policy/terms_of_use.html · https://www.gutenberg.org/ebooks/search.opds/ `[verified]`
https://standardebooks.org/feeds · https://standardebooks.org/bulk-downloads (OPDS 401 observed) `[verified]`
https://specs.opds.io/ · https://specs.opds.io/opds-2.0.html `[verified]`
https://archive.org/developers/ · https://archive.org/developers/md-read.html · https://archive.org/developers/bots.html · https://archive.org/metadata/fantasticmrfoxpu00roal · https://archive.org/advancedsearch.php `[verified]`
https://copyrightalliance.org/second-circuit-rejects-ia-controlled-digital-lending/ (2024-09-06 summary of 2024-09-04 ruling) `[verified]`
https://wiki.servarr.com/readarr (Readarr retirement) · https://github.com/blampe/rreading-glasses · https://manual.calibre-ebook.com/server.html · https://github.com/janeczku/calibre-web `[verified]`
https://manual.calibre-ebook.com/generated/en/calibredb.html · https://baen.com/t-faq · https://leanpub.com/help/api `[verified]`

**Metadata** — https://openlibrary.org/developers/api · https://openlibrary.org/developers/dumps · https://openlibrary.org/help/faq/using · https://openlibrary.org/dev/docs/api/books · https://openlibrary.org/dev/docs/api/covers · https://openlibrary.org/api/books?bibkeys=ISBN:9780140328721&format=json&jscmd=data · https://openlibrary.org/works/OL45804W.json `[verified]`
https://developers.google.com/books/docs/v1/using · https://developers.google.com/books/docs/v1/getting_started · https://developers.google.com/books/docs/v1/reference/volumes · https://developers.google.com/books/terms `[verified]` (keyless 429 observed 2026-12-22)
https://docs.hardcover.app/api/getting-started/ · https://docs.hardcover.app/api/guides/searching/ · https://docs.hardcover.app/api/graphql/schemas/books/ · .../editions/ · https://hardcover.app/policies `[verified]`
https://isbndb.com/isbndb-api-documentation-v2 · https://isbndb.com/isbn-database (plans) `[vendor claim]` (docs version 2.9.3, 2026-12-07)
https://www.librarything.com/developer · https://www.librarything.com/developer/terms · https://www.librarything.com/developer/documentation/thingapis · https://wiki.librarything.com/index.php/LibraryThing_JSON_Books_API `[verified]`
https://www.goodreads.com/api (now redirects; 2020 notice archived at https://web.archive.org/web/20221113053259/https:/www.goodreads.com/api) `[verified]`
https://comicvine.gamespot.com/api/ · https://comicvine.gamespot.com/api/documentation `[verified]`

**Vocabularies and formats** — https://www.w3.org/TR/epub-33/ (EPUB 3.3, W3C Recommendation 13 Jan 2026) · https://www.loc.gov/aba/publications/FreeLCSH/freelcsh.html · https://www.editeur.org/8/Thema · https://www.bisg.org/ (BISAC; Cloudflare-blocked) `[verified]`
