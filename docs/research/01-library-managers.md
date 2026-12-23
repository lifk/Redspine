# 01 — Library management & cataloging prior art

**Checked:** 2026-12-22, against upstream repos, release pages, official docs and source trees.
**Tags:** `[V]` verified from source/docs I fetched · `[C]` vendor claim (README/marketing) · `[I]` my inference · `?` not verified.
Repo stats (stars, last push, licence) came from the GitHub API and [ungh.cc](https://ungh.cc) on the check date. Star counts are rounded and only meant as a health signal.

## 1. Scope

Self-hosted ebook/comic/audio servers (calibre, Calibre-Web, CWA, Kavita, Komga, Audiobookshelf, BookLore, Grimmory, BookOrbit, Readarr and successors); consumer physical-shelf catalogers (Libib, CLZ Books, StoryGraph, Goodreads, Hardcover); and open-source projects that split Work / Edition / Copy or track print alongside files (BookWyrm, Inventaire, Librarium, Library of Alexandria, uBiblio, Shelfkeep). Excluded: acquisition tooling beyond noting Readarr's retirement, OPDS clients, and the Android reader apps themselves.
**Evidence limits:** nothing here was installed or load-tested; "borrow/avoid" judgements come from docs, source and issue trackers. Where a page was bot-protected or script-rendered (CLZ, Goodreads help, one Hardcover blog post), the fact is tagged `[C]` and taken from the search-indexed copy.

## 2. Systems compared

### Self-hosted servers

| System (version, Dec 2026) | Licence | Stack | Physical + digital | Metadata sources | Classification | Sync / clients | Notable UX |
|---|---|---|---|---|---|---|---|
| **calibre** 9.21 | GPL-3.0 | Python/Qt, SQLite `metadata.db`, one folder per book | Only via file-less "empty book" records + custom columns; no copy model [V] | Built-in modules `amazon`, `google`, `openlibrary`, `edelweiss` in master [V]; manual text still names only Google Books + Amazon | Tags, series, custom columns (incl. yes/no), saved searches, Virtual libraries | No reading-progress sync found; content server, device drivers; file metadata written only on export or `embed_metadata` [V] | Add from ISBN, Add empty book, bulk edit with regex, full-text search |
| **Calibre-Web** 0.6.28 | GPL-3.0 | Python/Flask + `app.db` over calibre's `metadata.db` | Same empty-record workaround; no dedicated UI [I] | `amazon`, `comicvine`, `douban`, `google`, `lubimyczytac` modules [V tree] | Manual shelves, custom columns, per-user hiding by category/column | Kobo sync, OPDS, in-browser reader; edits stay in the DB, not embedded into files [C per CWA README] | Bootstrap 3 UI, send-to-e-reader, magic-link login |
| **Calibre-Web Automated (CWA)** v4.0.8 | GPL-3.0 | Python (CW fork) + Calibre CLI, Docker | No; physical-books request #677 open since Sep 2025 [V] | Auto-fetch on ingest: ordered provider list, **first success wins**; defaults google, douban, dnb, ibdb, comicvine; also hardcover, kobo, litres, ISBNdb, etc. [V wiki+source] | Magic Shelves (AND/OR rule builder incl. custom columns, Kobo-syncable) [V], manual shelves, batch edit | Kobo sync, built-in KOSync (progress only, partial-MD5 book IDs), auto-send email; roadmap still lists "more robust cross-device progress syncing (single source of truth)" [V] | Ingest folder (28 formats) with auto-convert, EPUB fixer, duplicate centre, stats centre; one Calibre library per instance [V] |
| **Kavita** v0.9.2 | GPL-3.0 | .NET 10 + Angular 22 [V wiki] | No (scanned files only) | Free: embedded / ComicInfo. Paid Kavita+: Hardcover, ComicBookRoundup, Mangabaka; 50 automatic matches/day [V wiki] | Collections, reading lists, Want to Read, smart filters, tags/genres | Kobo Sync (kepubify, annotation sync), OPDS; KOReader and other clients listed in wiki [V] | EPUB/comic/PDF web readers, annotations/highlights; README still calls it beta pre-1.0 [V] |
| **Komga** 1.30.3 | MIT | Kotlin/JVM | No | `ComicInfo.xml` in CBZ/CBR, EPUB embedded metadata, local assets, manual edit; no online provider found [V docs] | Collections, read lists (CBL import), user/library labels for restrictions | Kobo Sync, KOReader Sync, OPDS v1/v2, REST API [V] | Duplicate file/page detection, multi-user per-library access |
| **Audiobookshelf** v3.0.0 | GPL-3.0 | Node.js; v3 replaces the Vue web client with a new React one [V release notes] | No; **one library item can hold audio and ebook files** kept in the same folder [V docs] | Local-first priority order (metadata.json > OPF > NFO > folder); online matching is manual; built-ins google/openlibrary/itunes/audnexus; community providers by URL (e.g. abs-agg: Goodreads, Hardcover, StoryGraph) [V docs] | Collections, series, genres/tags | Official Android/iOS apps (beta), multi-device progress sync [V README] | Audio-first: chapters, m4b merge, embed metadata; limited ebooks (EPUB/PDF/CBR/CBZ; AZW3/MOBI do not track progress) [V docs] |
| **BookLore** v2.4.0 | AGPL-3.0 | Java + MariaDB [V README] | **Yes**: Add Physical Book form or bulk ISBN import, "PHYSICAL" badge, no file needed [V docs] | Google Books, Open Library, Amazon [C README] | Shelves, Magic Shelves, tags/categories | Kobo, KOReader, OPDS | BookDrop review queue; in **maintenance mode**, successor BookOrbit [V README] |
| **Grimmory** v3.6.0 | AGPL-3.0 | Java + MariaDB (BookLore community fork, created Mar 2026) [V README] | **Yes**: same physical-books docs, "PHY" badge, no reader for them [V docs] | Google Books, Open Library, Amazon [C README] | Magic Shelves, shelves, series | Kobo, KOReader, OPDS | Active fork, ~5.1k stars |
| **BookOrbit** v3.13 | AGPL-3.0 | TypeScript (pnpm server + client) + PostgreSQL [V] | **No**: physical-book request #67 closed, #1849 open and marked stale with no maintainer commitment [V issues] | 12 built-ins (Google Books, Open Library, Amazon, Goodreads, Kobo, Hardcover, Audible, Audnexus, Libro.fm, iTunes, ComicVine, RanobeDB) + external providers [C README] | Scopes/collections (rule filters), genres/tags, custom fields | Kobo + KOReader + web + iOS/Android/Apple Watch; progress and annotation sync four ways [C README] | In-app barcode/shelf scan, editions + duplicate merging, book requests/automation; created May 2026, ~8.7k stars |
| **Readarr** | GPL-3.0 | C#/.NET (Servarr) | n/a (acquisition, not cataloging) | Upstream metadata unusable, README announces retirement; repo archived Jun 2025 [V] | — | — | One format per book, two instances needed for ebook + audiobook [V README]; community alternatives: Bindery (MIT, Go, v1.57.0 Dec 2026) [V], readarr-rresurrected [V] |

### Consumer catalogers and Work/Edition/Copy projects

| Project | Licence / status | Data model | Fast add | Organisation | Notes |
|---|---|---|---|---|---|
| **Libib** | Proprietary SaaS | Item in one collection; tags | Mobile camera scanner + typed ISBN/UPC + manual entry [V]; batch scan ? | Free Basic ≤ 5,000 items, 100 collections; Pro $9/mo or $99/yr; batch edit Pro only [V] | FAQ: collections are "a logical or physical separation"; "for categorizations (such as genres) we recommend using tags" [V] |
| **CLZ Books** | Proprietary subscription | Flat book records | Built-in camera ISBN scanner; add by author/title [C]; CLZ Scanner app funnels bulk scans into the Add Books screen [C] | Genres/subjects; collections ? | ~US$19.95/yr mobile, US$39.95/yr desktop per CLZ shop pages (bot-protected; figures from search snippets) [C] |
| **StoryGraph** | Proprietary | Edition-level reading records + "owned" flag | Barcode scanner since 2023-12-25, incl. an "Owned Books" scanner that adds books as owned immediately [V changelog] | Tags, moods/pace/content warnings [C] | No public API; CSV import/export [I, from third-party guides] |
| **Goodreads** | Amazon; proprietary | Edition records | In-app scanner reads cover or barcode [V help article] | Exclusive read-status shelves + custom shelves [I] | Public API closed to new keys since 2020-12-08 [V archived API notice] |
| **Hardcover** | Proprietary app/API (SDK and docs repos MIT) | Work / Edition / user_books / reading journal / lists | Barcode scanning added (vendor report, Jan 2026) [C] | Statuses: want to read, currently reading, read, did not finish [V site] | GraphQL API is in beta; scoped PATs/OAuth since Aug 2026; free tier 5,000 req/day, burst 10, 60/min; `?like`/`ilike`/regex filters disabled; 30 s query timeout [V docs] |
| **BookWyrm** | Anti-Capitalist Software License v1.4; GitHub repo read-only, moved to Codeberg (Dec 2026) [V] | Work → Edition → Author, plus ReadThrough; ActivityPub federation [V source] | No scanner found ? | Default status shelves To Read / Currently Reading / Read / Stopped Reading + custom shelves [V docs] | Django/PostgreSQL/Celery; README says it is not primarily a cataloging tool; no physical-copy concept [I] |
| **Inventaire** | AGPL-3.0; GitHub archived May 2025, active on git.inventaire.io (commits Dec 2026) [V] | Works and editions as entities, ISBN-driven, Wikidata links [V wiki] | ? | User inventories and lists | Open bibliographic data, self-hostable (CouchDB + Elasticsearch) [V README] |
| **Librarium** | AGPL-3.0; early beta, ~22 stars (API repo) [V] | "FRBR-style work/edition model", print-first [V README] | iOS barcode scan that says whether you already own it [C README] | Libraries, roles, jobs page | Ebooks/PDFs stored as a **path reference only**; Go + Postgres + React + SwiftUI [V READMEs] |
| **Library of Alexandria** | Source-available, free only for private non-commercial home use [V README] | Work → Edition → Copy, with location and per-copy valuation [C README] | ISBN, barcode photo, or title/author; duplicate check tells you where it is shelved [C README] | Wishlist, collections, reading status, 3D shelf map | Opt-in enrichment (Open Library, Google Books, LoC, DNB, Greek catalogues) with review/diff before saving; 2 stars, last push Sep 2026 [V] |
| **uBiblio** | GPL-3.0 | Book record + loan/withdraw state | ISBN typed or by phone camera [C README] | Reading lists, wishlist, two custom fields | Physical + ebook; ~136 stars, active Nov 2026 [V] |

## 3. What to borrow / what to avoid

**calibre**
- Borrow: ISBN-first add and "Add empty books"; Virtual libraries as saved filters over one table; `embed_metadata` as an explicit, separate operation from DB edits [V].
- Borrow: custom columns with typed values (yes/no with three states) plus search syntax over them [V].
- Avoid: the flat "one book row + formats" model — it cannot express two editions or a print copy plus an ebook; physical tracking becomes zero-byte dummy formats or custom-column conventions [I, seen in forum practice].
- Avoid: relying on documented provider names only; the manual's text lags the source tree [V].
- Note: `calibredb add` compares duplicates by title + authors, has `--duplicates` to bypass and `--automerge`; `--empty` always creates a new record [V CLI docs]. That is the whole duplicate policy of the reference implementation.

**Calibre-Web / CWA**
- Borrow: the ingest-folder pipeline (auto-convert, EPUB repair, backups) and batch edit [C README]; Magic Shelves' rule builder with AND/OR groups, cached counts, and Kobo collections [V wiki].
- Borrow: CWA's explicit duplicate workflow — candidate groups, merge-keep choice, auto-resolve strategies — and its metadata-apply modes (direct replacement vs "smart": only replace title/description if longer, publisher only if empty, cover only if higher resolution) [V wiki].
- Avoid: "first success wins" auto-fetch with no per-field provenance: the first provider in the order supplies everything and the rest are never consulted [V wiki]. No conflict view exists.
- Avoid: duplicate keys built from normalized title + primary author (+ optional language/series/publisher/format) with no ISBN or file hash in the key [V source]; README calls it "hybrid SQL + fuzzy matching", but the index is exact-key grouping [V].
- Avoid: auto-ingest that deletes the source file and warns against downloading straight into the ingest folder (duplicate imports, possible DB corruption) [V README]; SQLite locking under NFS/SMB needs a special mode [V README].
- Borrow: KOSync details that make e-reader sync work without an app — KOReader-compatible partial-MD5 book IDs generated on import, HTTP Basic auth against existing accounts, and the plugin served from `/kosync` [V README]. It moves only position/status, not per-page reads or annotations.
- Note: stock Calibre-Web edits are not written into the ebook files (CWA adds that) [C]; a fast-moving CWA-compatible fork (Calibre-Web-NextGen, v4.1.92, ~420 stars) and a "new Svelte frontend / new web reader" CWA roadmap item show UI and sync are still churning [V].
- Caveat on evidence: the auto-metadata wiki page is dated Nov 2025 and marked "currently only in :dev version", while the v4.0.8 README lists it as shipped — docs trail code [V].

**Kavita**
- Borrow: scrobbling plus rich matching controls — auto-accept only a single 100% match or a single ≥90% match, "bad match" reset, per-series provider override, "do not match" opt-out [V wiki]; reader-side annotations; "Continue From" OPDS entries [V wiki].
- Avoid: making external metadata a paid add-on with daily quotas if metadata quality is a core promise [V]; avoid claiming precise EPUB progress — Kavita's own docs admit "some drift" in its in-page progress [V].
- Note: Kavita's free tier is entirely local-file driven (embedded metadata, ComicInfo); the paid tier is also how the lead developer is funded, so provider access is a business boundary, not just a feature flag [V README/wiki].

**Komga**
- Borrow: a small, well-factored REST API, OPDS v1+v2, Kobo and KOReader sync endpoints in an MIT codebase [V]; duplicate file and duplicate page detection [V].
- Avoid: metadata confined to embedded files plus manual edits [V] — fine for pre-tagged comics, not for ISBN-first cataloging.

**Audiobookshelf**
- Borrow: local-metadata precedence as an ordered, per-library list (sidecar file first, then OPF, NFO, folder) [V] — a clean model for deterministic field resolution from local sources; a URL-based plugin contract for third-party metadata providers [V]; storing ebook and audio files of the same book as one item [V].
- Borrow: mirroring database metadata into `metadata.json` sidecars per item "for convenience / easier scripting" [V docs] — cheap, portable, user-visible state.
- Avoid: manual-only online matching, limited ebook formats and no progress for AZW3/MOBI [V]; v3.0.0 was a breaking release (legacy tokens removed, new web client) [V] — upgrades need migrations.
- Context: ABS is an audiobook/podcast server first; its community provider list is long but explicitly "not maintained or checked" by the team [V docs].

**BookLore / Grimmory**
- Borrow: physical books as regular catalog rows with a badge, discoverable by search, shelved, and filtered by magic shelves; a minimal "Title or ISBN" requirement; autocomplete of authors/categories from the existing collection; bulk ISBN paste with a review step [V docs].
- Avoid: bolting print on after the fact — it works here, but BookOrbit's maintainer wrote "I wish I had designed for this feature from the beginning" [V issue #67].
- Avoid: betting on BookLore itself (maintenance mode); the ecosystem already split between the official successor BookOrbit and the community fork Grimmory, with different capabilities (Grimmory has physical books, BookOrbit does not) [V].

**BookOrbit**
- Borrow: editions and duplicate merging that keep per-format files and progress; importer from four rival systems; API keys with scoped permissions; a jobs page with pause/reorder/cancel; annotation hub with export [C README].
- Borrow: publishing a status/progress sync target for a platform with no API by driving its web session (BookOrbit's StoryGraph constants read a session cookie and throttle requests) [I, from source snippet]; it works but is brittle and should be an optional adapter, never a dependency.
- Borrow: listening/progress push to Hardcover and StoryGraph, showing sync is usually built as adapters into closed platforms rather than waiting for their APIs [C README].
- Avoid: building this surface area (AI companion, read-along, requests, audiobook player, Apple Watch app) unless it is the product — it is a moving target that shipped v3.x in seven months [V].
- Caveat: nearly all rich feature statements above are README claims I did not test [C].

**Readarr and successors**
- Lesson: metadata-source dependency is an existential risk — Readarr retired because its metadata became unusable and the Open Library migration stalled [V README]. Keep multiple providers and own the canonical records. Acquisition lives in Bindery and similar tools [V].

**Hardcover, StoryGraph, Goodreads, Libib, CLZ**
- Borrow from Libib: explicit guidance that collections are physical/logical containers and genres belong in tags [V]; generous free tier with clear quotas [V].
- Borrow from CLZ: a separate scanner app whose only job is rapid bulk scanning into an add queue [C].
- Borrow from StoryGraph: an "Owned Books" scan mode that sets ownership at scan time, and barcode scanning that covers both reading records and ownership [V]; from Goodreads: cover-or-barcode scanning [V].
- Borrow from Hardcover: every public API needs scopes, per-plan rate limits, burst limits and documented query restrictions from day one [V].
- Avoid: closed catalogs with no open API (StoryGraph has none; Goodreads closed its API in 2020 [V]) — any integration will be scraping or CSV [I].
- Avoid: pricing ambiguity for bulk features (Libib's batch editing is Pro-only [V]).

**BookWyrm / Inventaire / Librarium / Library of Alexandria / uBiblio**
- Borrow from BookWyrm: reading status as four named shelves with a linear progression and "Stopped Reading" as a first-class state [V docs]; merge machinery for duplicate works/editions/authors [V source tree].
- Borrow from Inventaire and Open Library: ISBN-keyed edition entities linked to works, with open dumps (Open Library publishes separate editions, works, authors, ratings and reading-log dumps) [V].
- Borrow from Librarium: "do I already own this?" answered at scan time; ebook files kept in place by path rather than moved [C].
- Borrow from Library of Alexandria: copies as their own layer (location, valuation) and enrichment that shows a diff before writing [C].
- Avoid: BookWyrm is a social network first (README says so) and its licence is not OSI-style open source; Inventaire is heavy (CouchDB + Elasticsearch) for a household server [V README]; the small print-first projects are 1–136 stars and unproven — borrow patterns, not code [I].

## 4. Cross-cutting lessons

- **Data model.** Every file-first system hits the same wall: Calibre fakes print books with empty records, CWA has an open request for them, BookOrbit grew to 8k stars before admitting print was not designed in, BookLore/Grimmory added a print flag without copies. Only the print-first projects explicitly model works and editions (Librarium's README) and only Library of Alexandria and uBiblio add a copy/loan layer. Of the projects reviewed, none combine copies, ebook files, per-user reading state and metadata provenance in one open model [I].
- **Metadata conflicts.** Approaches range from manual-only matching (Audiobookshelf) to first-provider-wins (CWA) to rule-based "improve only if better" (CWA smart mode) to human-reviewed diffs (Library of Alexandria). None of the servers I inspected stores a per-field source/date or offers field-level conflict resolution [I]; CWA and AudioBookshelf at least expose ordered provider lists.
- **Genres vs tags vs shelves.** Libib's own FAQ separates containers (collections) from genres (tags) [V]; CWA and BookLore/Grimmory model rule-based dynamic shelves as views, separate from manual shelves [V]; Calibre collapses all of it into tags and custom columns. Reading status is consistently modelled as a small state machine (Goodreads, StoryGraph, Hardcover incl. DNF, BookWyrm's four shelves) rather than a tag [V/I].
- **Fast add UX.** The repeated pattern is camera scanning straight into a queue with immediate duplicate/ownership feedback, plus bulk entry for existing collections: StoryGraph's Owned scanner [V], CLZ Scanner into an add screen [C], Libib's scanner [V], BookLore/Grimmory bulk ISBN import [V], Librarium's "already own it" check [C], Library of Alexandria's barcode photo [C]. Calibre is the only one that makes typed ISBN entry a first-class desktop dialog/command ("Add from ISBN", `calibredb add --isbn`) [V].
- **Ingestion.** Mature systems stage first and commit second (BookLore BookDrop, BookOrbit "Library Dock": detect, enrich, review, import [C]); CWA's folder deletes files and documents failure modes [V]. Local disk and SQLite WAL assumptions bite on network shares, and projects ship explicit workarounds [V].
- **Churn and portability.** In 2026 alone: Readarr was archived, BookLore went to maintenance mode, Grimmory forked it, BookOrbit launched and reached v3, BookWyrm moved to Codeberg, Inventaire's GitHub went read-only, StoryGraph still has no API. Export/import paths and stable IDs matter as much as features [I].
- **Trust boundary.** Every polished system treats online metadata as manual or optional (Audiobookshelf, Library of Alexandria) or applies it with rules (CWA), because automatic matching misfires; only Kavita quantifies acceptance (single 100%/≥90% match) [V]. A personal catalog should make acceptance thresholds and "do not match" visible.
- **Gaps none of them fill.** (1) Per-locator read tracking: the sync servers keep a single position or percentage (KOSync, Kavita in-page with drift, Audiobookshelf progress, CWA's roadmap item); none documents a set of locators that are marked read independent of jumping ahead [I, from docs above]. (2) One catalog that treats a print copy, an owned ebook and a borrowed copy as copies of the same edition with reading state attached. (3) Field-level provenance and conflict UI over multiple providers. (4) Physical-first cataloging without SaaS lock-in, at personal scale, with an open API. (5) Buy-time duplicate checks across formats ("you own the paperback, not the ebook").

## 5. Implications for Redspine (ranked)

1. **Model Work → Edition → Copy before writing storage code.** Copy carries medium (print/ebook/audio), identifiers, location, condition, lending state and an optional link to files; reading state hangs off the user × edition/copy pair. This is the one thing that cannot be retrofitted cheaply (BookOrbit #67, CWA #677, calibre's empty books) and it is Redspine's clearest differentiator against every file-first server.
2. **Store metadata with provenance and make resolution explicit.** Keep raw provider payloads plus a per-field chosen value, source, timestamp and a user-locked flag. Offer CWA-style smart-apply rules and a Library-of-Alexandria-style diff on enrich, but never first-success-wins silently. This also makes new providers safe to add later.
3. **Design fast add around the scan queue.** Android scanning must work offline: continuous barcode/cover scan, local ISBN lookup, instant "already owned / wishlist / not owned" answer, queue sync to the server; server-side bulk ISBN paste, Goodreads/StoryGraph CSV import, and a review queue before anything is filed. Fetch metadata asynchronously after the ISBN is accepted.
4. **Give copies identity and lifecycle from the start.** A copy should be addable without any file (ISBN or manual), carry an ownership state (owned / borrowed / lent / sold / lost), optional shelf location, and later absorb a file (or be linked to a different edition's file) without becoming a new record. This is the union of BookLore/Grimmory's physical row, Library of Alexandria's copy layer and uBiblio's loan state, none of which combines all three.
5. **Keep three classification axes plus one state machine.** Controlled genres on the Work/Edition, free tags, manual collections (many-to-many, usable for physical locations), rule-based saved views (Magic-Shelf style, never as stored membership), and a per-user reading status (to read / reading / on hold / finished / did-not-finish / stopped) with dates and reread records. Do not encode read status as a tag or custom column.
6. **Make the reader protocol the source of truth for reading state.** Since no prior system offers per-locator read sets, define an append-only sync log of reading events (locator ranges, timestamps, device, tombstones for deletes) so the server can compute "read so far" without trusting a single percentage; publish it as versioned API. Implement a KOSync-compatible endpoint, Kobo sync and OPDS as gateways so existing devices work without the Android app.
7. **Deduplicate on two levels.** File level: content hash (SHA-256), byte size, format — catches re-downloads. Record level: ISBN/identifier match first, then normalized title + author + language + format like CWA, with a manual merge that carries files, copies, progress and annotations. CWA shows that candidate lists, merge-keep choice and dismissals are needed UX, not an afterthought.
8. **Treat metadata providers as a pluggable registry with quotas and contracts.** Baseline open sources (Open Library, Google Books), a strong social catalogue (Hardcover GraphQL: beta, scoped tokens, 5k requests/day on free tier, 60/min), and optional scrapers that are clearly labelled as fragile. Each provider should declare which fields it can supply, so one provider's good cover can combine with another's identifiers instead of being discarded.
9. **Plan the exit and the entrances from day one.** Calibre-compatible import (or at least reading Calibre's `metadata.db`), CWA/BookLore/BookOrbit importers, CSV/JSON full export including copies and read events, and a documented HTTP API. The 2026 churn (Readarr, BookLore → BookOrbit/Grimmory, CWA forks) shows users will move and expect data to survive.
10. **Do not compete on surface area.** BookOrbit already bundles audiobook playback, read-along, AI recaps, indexer requests and native iOS/Android/Watch apps; Audiobookshelf owns audio. Redspine should stay an efficient physical-first catalog + honest reader-sync core, and integrate rather than reimplement.

## 6. Sources (fetched 2026-12-22)

- calibre: <https://github.com/kovidgoyal/calibre> · manual <https://manual.calibre-ebook.com/metadata.html>, <https://manual.calibre-ebook.com/gui.html>, <https://manual.calibre-ebook.com/generated/en/calibredb.html> · source modules under `src/calibre/ebooks/metadata/sources/`
- Calibre-Web: <https://github.com/janeczku/calibre-web> · provider tree <https://github.com/janeczku/calibre-web/tree/master/cps/metadata_provider>
- CWA: <https://github.com/crocodilestick/Calibre-Web-Automated> (README at v4.0.8) · <https://github.com/crocodilestick/Calibre-Web-Automated/wiki/Auto-Metadata-Fetch-System> · <https://github.com/crocodilestick/Calibre-Web-Automated/wiki/Magic-Shelves> · <https://github.com/crocodilestick/Calibre-Web-Automated/issues/677> · source `cps/duplicates.py`, `cps/duplicate_index.py`, `cps/metadata_helper.py` · fork <https://github.com/new-usemame/Calibre-Web-NextGen>
- Kavita: <https://github.com/Kareadita/Kavita> · <https://wiki.kavitareader.com/getting-started> · <https://wiki.kavitareader.com/kavita+/metadata> · <https://wiki.kavitareader.com/guides/readers/epub> · <https://github.com/Kareadita/Kavita/releases/tag/v0.9.2>
- Komga: <https://github.com/gotson/komga> · <https://komga.org/docs/guides/scan-analysis-refresh>
- Audiobookshelf: <https://github.com/advplyr/audiobookshelf> · <https://audiobookshelf.org/docs/documentation/libraries/book-library/book-metadata> · <https://audiobookshelf.org/docs/documentation/community/community-providers> · <https://audiobookshelf.org/docs/documentation/libraries/book-library/ebooks> · <https://api.audiobookshelf.org/> · <https://github.com/advplyr/audiobookshelf/releases/tag/v3.0.0>
- BookLore: <https://github.com/booklore-app/booklore> · <https://github.com/booklore-app/booklore-docs/blob/master/docs/library/physical-books.md>
- Grimmory: <https://github.com/grimmory-tools/grimmory> · <https://grimmory.org/docs/library/physical-books/>
- BookOrbit: <https://github.com/bookorbit/bookorbit> · <https://github.com/bookorbit/bookorbit/issues/67> · <https://github.com/bookorbit/bookorbit/issues/1849>
- Readarr: <https://github.com/Readarr/Readarr> · Bindery <https://github.com/vavallee/bindery> · fork <https://github.com/ricetim/readarr-rresurrected>
- Hardcover: <https://docs.hardcover.app/api/getting-started/> · <https://hardcover.app/> · <https://hardcover.app/blog/hardcover-report-for-january-2026> · <https://github.com/hardcoverapp/hardcover-docs>
- Libib: <https://libib.com/pricing> · <https://support.libib.com/faqs.html> · <https://support.libib.com/getting-started/quickstart-mobile-app.html>
- CLZ: <https://clz.com/books/mobile>, <https://shop.clz.com/books>, <https://app.clz.com/books/manual/1/en/topic/clzscanner> (pages bot-protected; values from search-indexed copies) · <https://clz.com/books/mobile/whatsnew>
- StoryGraph: <https://roadmap.thestorygraph.com/changelog/barcode-scanner> · <https://apps.apple.com/us/app/storygraph-reading-tracker/id1570489264>
- Goodreads: <https://help.goodreads.com/s/article/000001705> (JS-only page; text via search result) · API notice archived at <https://web.archive.org/web/20221113053259/https://www.goodreads.com/api>
- BookWyrm: <https://codeberg.org/bookwyrm-social/bookwyrm> (README, LICENSE.md, `bookwyrm/models/book.py`) · <https://docs.joinbookwyrm.com/shelves.html>
- Inventaire: <https://git.inventaire.io/inventaire> · <https://inventaire.io> README via <https://github.com/inventaire/inventaire> · <https://wiki.inventaire.io/wiki/Entities_data/en> · <https://data.inventaire.io>
- Librarium: <https://github.com/FireBall1725/librarium> · <https://github.com/FireBall1725/librarium-api>
- Library of Alexandria: <https://github.com/Statisticonomicon/library-of-alexandria> · uBiblio <https://github.com/seanboyce/ubiblio> · Shelfkeep <https://github.com/Jstaud/shelfkeep>
- Open Library dumps (works/editions/authors/ratings/reading log): <https://openlibrary.org/developers/dumps>
