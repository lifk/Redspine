# Redspine

<p align="center">
  <img src="assets/redspine-logo-256.png" alt="Redspine logo: a book with a crimson spine" width="170">
</p>

> [!WARNING]
> **Personal test project — no guarantees.** Redspine is a random experiment built to try **Blood**; it is not production software. There is no guarantee of maintenance, compatibility, security or fitness for any purpose, and the project may be changed, paused or abandoned at any time. Use at your own risk.

**Redspine** is a self-hosted library of record plus a native Android reader that knows what you have actually read — built as a real-world test of **Blood**.

> **Naming note:** Redspine is the chosen name (Dec 2026). Code, package names, binaries, scripts, environment variables, docs and examples use Redspine / redspine; `docs/research/08-blood-community-ecosystem.md` is kept as the historical research note that led to the name change.

---

## Screenshots

Screenshots show the built-in preview/demo library (The Quiet River fixture plus public-domain classics), not a private library.

| Home | Library |
|---|---|
| ![Home in the Redspine Web library](docs/screenshots/web-home.png) | ![Library cover grid](docs/screenshots/web-library.png) |
| **Book detail** | **Mobile library** |
| ![Book detail with reading progress and highlights](docs/screenshots/web-book-detail.png) | ![Mobile library layout](docs/screenshots/web-mobile-library.png) |
| **Options** | **Mobile home** |
| ![Options for IRC book requests and metadata providers](docs/screenshots/web-options.png) | ![Mobile home dashboard](docs/screenshots/web-mobile-home.png) |

---

## Download and try it (no Blood toolchain needed)

Prebuilt Linux and Android artifacts are published on the **[Releases page](https://github.com/lifk/Redspine/releases)**:

| Asset | What it is | Start here |
|---|---|---|
| `redspine-preview-linux-x86_64.tar.gz` | Self-contained demo: real server + WebView + EPUB/PDF fixtures, seeded automatically | **Best first test** |
| `redspine-server-linux-x86_64.tar.gz` | Real server + WebView + native backup helper for your own empty library | For actual use |
| `redspine-android-arm64-debug.apk` | Debug-signed Android reader (arm64) | Pair from WebView → Devices |
| `*.sha256` | Checksums for each asset | `sha256sum -c file.sha256` |

The **`edge`** release is updated from `main` on every push; tagged releases (`v*`) are snapshots. Each asset also appears under the run's Actions artifacts.

**Requirements for the Linux bundles:** Linux x86-64 with glibc 2.39+ (Ubuntu 24.04 or newer). Python 3 is only needed for the optional Calibre import helper; backup/verify/restore/gc is the native `redspine-backup` binary. Runtime libraries (libsodium, OpenSSL and their non-glibc dependencies) are bundled in `lib/`. No compiler, Blood toolchain, Node or Docker is required.

### Try the seeded preview bundle

```bash
tar xzf redspine-preview-linux-x86_64.tar.gz
cd redspine-preview
./scripts/preview.sh
```

Open <http://127.0.0.1:8090/view/> and sign in with **demo / redspine-demo**. The launcher seeds an EPUB, a PDF and a catalog-only work, and prints a single-use Android pairing code. The demo library is stored in `./.preview`; pass `--reset` for a fresh seed or `--smoke` for a quick health check.

### Run with Docker Compose (server + WebView)

From the repository root, with Docker installed:

```bash
cp .env.example .env        # optional: edit port/IRC settings
bash scripts/docker-up.sh   # passes the shared commit-count version into the image build
```

Open <http://127.0.0.1:8080/view/> and create the owner account on the first visit. Everything is in one container: the Blood server, the JSON API and the embedded WebView. Data persists in the `redspine-data` named volume (`/data`); the image builds the server with the pinned Blood toolchain, so Docker is the only host requirement. The server reports the same `0.2.<commit_count>` version as the Android APK; `scripts/docker-up.sh` computes that from git (or set `REDSPINE_VERSION_NAME` / `REDSPINE_COMMIT_COUNT` yourself, e.g. `REDSPINE_COMMIT_COUNT="$(git rev-list --count HEAD)" docker compose build`).

```bash
docker compose logs -f redspine   # follow logs
docker compose down               # stop (data volume is kept)
docker compose down -v            # stop and delete data/backups volumes
```

Useful container commands:

```bash
# Back up the library while the container is running (online snapshot under /backups)
docker compose exec redspine redspine-backup backup --data-dir /data --out /backups/latest
docker compose exec redspine redspine-backup verify --backup /backups/latest
docker compose cp redspine:/backups/latest ./redspine-backup-latest
```

IRC acquisition is disabled by default; set `REDSPINE_IRC_HOST` (and optional port/channel/CA file) in `.env` and run `docker compose up -d` again to enable it. The server listens on `0.0.0.0` only inside the container network; publish it on a LAN address only behind your own firewall/reverse proxy.

### Run your own library with the server bundle

```bash
tar xzf redspine-server-linux-x86_64.tar.gz
cd redspine-server
./scripts/run-server.sh
```

Open <http://127.0.0.1:8080/view/>. The first visit creates the owner account and library. Data lives under `./data/` (`redspine.db` and `blobs/`). For network or internet access, put Caddy/nginx in front for HTTPS and forward to `http://127.0.0.1:8080`; the server binds to loopback only.

---

## What it does

**WebView**

- Viewing-first WebView: Home and Library are for browsing by default, with a warm near-black Obsidian & Crimson Blood Web design (ambient gradient surfaces, line icons, responsive sidebar/nav, cover-forward grid, search/sort/filter, Continue reading and work-detail reading progress). Library management screens (Imports, Activity, Devices, Options) live directly in the sidebar/More navigation, and work/copy/metadata editors open cleanly from book detail action sheets.
- Add books manually or via Open Library, Google Books, optional Hardcover, plus optional scraped Goodreads and Amazon providers, by title, author or ISBN. Candidate results preview title/subtitle, authors, description, cover, rating, publisher, publish date, language, pages, ISBN-10/13, series and genres; Use result fills the Add book form (core fields plus expandable publisher/date/pages/ISBN/series/genres/description fields) and creating the work stores publisher, date, language, pages, ISBNs, series and genres on its edition/work records. Provider ratings are persisted per work during metadata enrichment and exposed as rating filters/sort and score aggregates in catalog lists and detail.
- Options page to enable/configure IRC book requests in the browser (host, port, channel, search bot, nick, optional CA file, TLS certificate verification toggle (off by default; opt in when the IRC server supports verified TLS 1.2+), and timeout), save optional Google Books API key and Hardcover API token, toggle the Goodreads and Amazon scraped providers, and inspect metadata-provider status. Settings and keys are stored in the database (never returned to the browser), with environment variables still supported as defaults/fallback. The top **Server version** panel shows the running server version so you can see if it is behind.
- Work detail **Import & update metadata** panel: search providers by optional title/author/ISBN (blank fields reuse the book's title and author), re-enrich, review per-field suggestions with confidence and source, accept claims, lock/unlock fields, and edit title/subtitle/authors/description directly.
- **Personal libraries and shelves:** create/rename/delete personal libraries and curated shelves/collections, toggle work membership from work detail, and filter the catalog by library or shelf. The WebView sidebar shows **All books**, expandable libraries with their intersecting shelves nested beneath them (with per-library counts), and global shelves when no library is selected. Libraries/shelves stay private to the single owner (no sharing).
- **Automatic classification and score filters:** catalog facets group books by author, series and genre (clickable filters); provider ratings from Goodreads/Amazon (and any provider score persisted on enrichment) feed minimum-rating filters (4.0+/4.5+) and rating sort. Combine text search, library/shelf, author, series, genre, rating and sort in the Web and Android catalogs. A quick **Files only** toggle hides catalog-only works that have no readable ebook asset.
- Upload EPUB/PDF/CBZ files through a chunked browser upload; background analysis extracts metadata, contents, text coordinates and embedded covers (CBZ ingest extracts `ComicInfo.xml` metadata and natural page order). CBR is not supported.
- Staged Imports inbox with review/edit/approve/reject, duplicate detection, and an opt-in auto-approve toggle for complete EPUBs.
- Rich work detail: editions, copies, assets, synced reading progress and annotations, metadata provenance claims with locks/accept/re-enrich, and interactive cover management.
- Cover pipeline: provider fetch, embedded EPUB/PDF/PDF-page covers, allowlisted URL replace, local PNG/JPEG/WebP upload with EXIF orientation handling, authenticated content-addressed serving with ETag/304, and server-generated `thumb` (180×270 max) and `large` (720×1080 max) WebP variants used by Web cards and work detail.
- Physical copy tracking: add physical copies and edit ownership, condition, location, notes and borrower (`lent_to`), with automatic borrower clearing when returned. Works without an ebook asset can be marked **read** or **unread** from work detail; manual physical reads count toward the dashboard Finished and Unread totals.
- Jobs screen for durable background jobs (metadata enrichment, cover fetch retries, ingest analysis, IRC acquisition) with run/cancel/retry controls.
- IRC acquisition: request a book from the Imports screen; the background worker connects over TLS (certificate verification is opt-in and off by default), runs the search, shows matching EPUB/PDF/CBZ results in a picker, downloads your selected result via DCC with sender/address/size policy, extracts it safely and stages it in Imports for review. Enable and configure it from the Options page (off by default).
- Devices screen to create pairing codes, revoke paired Android readers, and inspect/compact the reading sync log (archived ops + snapshot baseline; older cursors resync from a fresh snapshot).
- Manga, webtoons and light novels: `media_kind` + ordered chapter model, a source browser with declarative JSON/HTML descriptors and confined PsychoScript JS plugins (eight opt-in built-in templates including public-domain Project Gutenberg via Gutendex and Hitomi.la), declarative genre/status/order filter sheets, persistent per-source cookies, add-to-library and chapter refresh, an offloaded cached source-image proxy with pooled upstream TLS keep-alive and transient-error retries, an online infinite-scrolling/paged manga-webtoon chapter reader with seamless auto-appended next chapters, and a pure-Blood online light-novel text chapter reader.

**Android reader**

- Pair with the server using a single-use code; stores the token encrypted in Android Keystore.
- Connects over HTTPS with platform certificate/hostname verification. An explicit CA file (stored in app config) replaces platform trust for private/test CAs; there is no in-app CA picker yet.
- **Merged shared shell:** when paired, the Android app opens the same `redspine_client` Home/Library/Imports/Activity/Devices/Options shell as the Web app (one skeleton; sidebar on wide screens, mobile top bar + bottom navigation on phones), with a platform-adapted **Redspine Reader** panel in Options for server/device/app info, reader appearance, app update check and Unpair. The app detects Android vs browser: Continue/Read actions hand off to the native reader on the phone, while the browser keeps view-only detail and Download actions. Native pairing appears when the device is unpaired.
- **Native media bridges:** the shared screen actions use a tiny Android host bridge (`RedspineActivity extends NativeActivity`, no UI) for the system document picker (EPUB/PDF upload with chunked progress and Cancel, cover image upload), MediaStore Downloads save with Share chooser, and the Android share sheet. The superseded native Catalog/Reading/Settings UI is retired; only pairing, the native EPUB/PDF reader, reading sync/outbox and platform bridges remain native.
- Downloads and reads reflowable EPUB 2/3 books offline with cover and inline illustrations (tap any illustration for a full-screen 50–400% zoom/pan lightbox), **immersive text-only reading by default** with **infinite vertical scrolling**, table of contents (nav/NCX/headings), in-book search, page bookmarks, highlights and notes. **Tap the text to open options** (Library, title, Marks, Aa, progress, Contents/Search/Highlight/Bookmark/Refresh) and tap again to hide them; the **Aa Display** panel adjusts font size, line spacing, margins, paragraph spacing, Dark/Sepia/Light theme and Scroll/Pages mode, persisted in app config.
- Reads PDFs with on-device PDFium rasterization and a Vulkan image pass, plus outline contents, in-book text search, and zoom/pan controls (100–400%); PDF pages open page-first and tap to reveal controls.
- Syncs reading truth: only content visible for a dwell window counts as read; resume positions are per-device; offline changes queue in a persistent outbox and sync when online.
- **Paged manga reader:** the shared chapter reader cycles `Vertical` / `RTL paged` / `LTR paged` / `2-page spread` from the HUD, with bounded page slots, Prev/Next page controls and end-of-chapter actions.
- **Genres & tags admin:** Activity includes a Genres & tags panel to create comma-safe slugs, rename, merge works' genre/tag links into a target, and delete unused entries, backed by `/api/v1/genres` and `/api/v1/tags` CRUD+merge endpoints.
- **Reading stats:** a dedicated shared Reading stats screen (sidebar/rail/More/palette) shows total time read, current streak, sessions, units read, reading/finished counts, annotations, monthly progress bars and recent active days derived from synced device sessions.
- **Duplicate Center:** Activity lists duplicate work groups by shared ISBN or normalized title+author and merges a duplicate into the kept work (moving editions/copies/assets, chapters, shelving, reading state and metadata while soft-deleting the duplicate).
- **Watched inbox & export:** set `REDSPINE_INBOX_DIR` to auto-stage dropped EPUB/PDF/CBZ files into Imports (with `.processed`/`.rejected` move-aside) and download authenticated catalog + reading-progress exports from `/api/v1/export?format=json` or `format=csv`.
- **Management screens** in the shared shell reveal the same admin actions as Web (Imports, Activity, Devices, Options, Add/Edit): catalog add/edit, metadata, libraries/shelves, jobs, acquisition and device pairing codes use the paired device token online.
- **Options → App updates → Check for updates** checks the public `edge` release `update.json` on GitHub for a newer build; **Download & install** downloads and SHA-256-verifies the APK in-app, saves it to Downloads, and opens the Android installer (prompting for "Install unknown apps" permission if needed). **Unpair device** clears the local token/config and returns to native pairing.
- The shared management screens require a server connection; the native reader and reading-progress sync/outbox continue to work offline and retry when connectivity/shared shell refresh returns.

**Backup helper**

- `redspine-backup` (native Blood CLI in `packages/cli/src/backup.blood`) makes online-consistent SQLite + blob backups, verifies checksums, detects tampering, restores into a fresh data directory, and reclaims orphaned blobs. `scripts/backup.py` remains as a compatible legacy Python implementation. See [Backup and restore](#backup-and-restore).

---

## Connect the Android reader

1. Install `redspine-android-arm64-debug.apk` on an arm64 Android device (or an emulator with ARM translation). Debug builds are for testing and share a stable project debug signing key so later updates install over earlier builds; if an older test build signed with a different key is installed, uninstall it once first.
2. In the WebView, open **More → Devices** (or **Devices** in the fold/desktop sidebar) and create a pairing code.
3. Open the Redspine app, enter the server base URL (for example `http://192.168.1.20:8080`, or your HTTPS reverse-proxy URL) and the pairing code.
4. The app pairs, stores the token in Keystore, and loads your library.

For HTTPS, use a certificate trusted by Android. Private/test CAs require an explicit CA bundle in app config (no in-app picker yet). Plain HTTP sends Bearer tokens in clear text and is only sensible on a trusted LAN for testing.

---

## Configuration (server)

| Variable | Default | Meaning |
|---|---|---|
| `REDSPINE_PORT` | `8080` | Listen port (set by `--port`) |
| `REDSPINE_BIND` | `127.0.0.1` | Listen address (`127.0.0.1` default; `0.0.0.0` for Docker/LAN behind a firewall) |
| `REDSPINE_DB` | `./data/redspine.db` | SQLite database path |
| `REDSPINE_BLOB_DIR` | sibling `blobs/` of the DB | Uploaded book and cover blobs |
| `REDSPINE_WEB_DIR` | packaged `web/` | WebView static bundle |
| `REDSPINE_SECURE_COOKIE=1` | off | Mark session cookies Secure when behind HTTPS |
| `REDSPINE_INGEST_AUTO_APPROVE=1` | off | Default auto-approve for complete EPUB uploads |
| `REDSPINE_METADATA_FIXTURE=1` | off | Offline deterministic metadata/cover fixture (testing only) |
| `REDSPINE_IRC_HOST` | unset | Optional IRC server hostname fallback until acquisition is saved in Options |
| `REDSPINE_IRC_PORT` | `6697` | IRC-over-TLS port |
| `REDSPINE_IRC_CHANNEL` | `#ebooks` | Search channel (must start with `#`) |
| `REDSPINE_IRC_BOT` | `search` | Search bot nick |
| `REDSPINE_IRC_NICK` | `Redspine` | Client nick |
| `REDSPINE_IRC_CA_FILE` | system trust | Optional explicit CA bundle for private/test CAs |
| `REDSPINE_IRC_VERIFY_TLS` | `0` (off) | Verify IRC TLS certificate and hostname; leave off for legacy/self-signed servers, enable with a CA when the server supports verified TLS 1.2+ |
| `REDSPINE_IRC_TIMEOUT_MS` | `15000` | Connect/offer timeout in milliseconds |
| `REDSPINE_IRC_JOIN_DELAY_MS` | `8000` | Wait after channel NAMES before sending `@search`/result echo (IRC Highway drops messages sent <~5s after JOIN) |
| `REDSPINE_IRC_ALLOW_LOOPBACK=1` | off | Allow loopback DCC peers for local mock testing only |
| `GOOGLE_BOOKS_API_KEY` / `REDSPINE_GOOGLEBOOKS_KEY` | unset | Optional Google Books API key (can also be saved in Options; without it lookups fall back to Open Library when Google rate-limits) |
| `HARDCOVER_API_KEY` / `REDSPINE_HARDCOVER_KEY` | unset | Optional Hardcover GraphQL API token (can also be saved in Options; adds editions, series, genres, pages and covers) |
| `REDSPINE_GOOGLEBOOKS_FIXTURE=1` | off | Offline deterministic Google Books fixture (testing only) |
| `REDSPINE_INBOX_DIR` | unset | Optional watched directory for auto-staging dropped EPUB/PDF/CBZ files (`.processed`/`.rejected`) |
| `REDSPINE_INBOX_SETTLE_MS` | `1000` | Quiet settle window (ms) before ingesting a dropped inbox file |
| `REDSPINE_ACQUISITION_RETENTION_S` | `604800` | Retention TTL (seconds, default 7 days) for pruning terminal acquisition requests and quarantine leftovers |
| `REDSPINE_SOURCE_REFRESH_S` | `21600` | Automatic source chapter refresh interval in seconds (`0` disables; clamped 900–604800) |
| `REDSPINE_JOB_WORKER_TIMEOUT_S` | `600` | Per-job worker timeout in seconds (clamped 1–3600) |
| `REDSPINE_IRC_SEARCH_SPACING_MS` | `10000` | Minimum spacing between IRC channel searches in ms (clamped 10000–600000) |
| `REDSPINE_ANILIST_CLIENT_ID` / `REDSPINE_ANILIST_CLIENT_SECRET` | unset | AniList OAuth client credentials for external tracking (fixture mode needs none) |
| `REDSPINE_TRACKER_REDIRECT_URI` | `http://127.0.0.1:8080/api/v1/tracker/anilist/callback` | AniList OAuth redirect URI |
| `REDSPINE_TRACKER_FIXTURE=1` | off | Offline deterministic AniList tracker fixture (testing only) |
| `REDSPINE_WORKER_ALLOW_UNSANDBOXED=1` | off | Allow job workers without Landlock on kernels lacking it (testing only; logs a warning) |
| `REDSPINE_WORKER_RO_PATHS` | unset | Optional newline-separated extra read-only paths for Landlock-confined job workers |
| `REDSPINE_WORKER_RW_PATHS` | unset | Optional newline-separated extra read-write paths for Landlock-confined job workers |

Data layout: one SQLite database (`redspine.db`) plus content-addressed blobs for uploads and covers. Keep both together when backing up or moving the library. The server binds loopback only; terminate TLS with a reverse proxy for remote access.

---

## Backup and restore

`redspine-backup` is a native Blood binary with no Python runtime dependency (the legacy `scripts/backup.py` still reads/writes the same `redspine-backup-v1` format):

```bash
# build the CLI once from the repository root
blood build --release redspine_cli.backup.main -o ./redspine-backup

# consistent online snapshot (server can stay running)
./redspine-backup backup --data-dir ./data --out ./backups/latest
./redspine-backup verify --backup ./backups/latest

# stop the server before restoring; restore into an empty directory by default
./redspine-backup restore --backup ./backups/latest --data-dir ./data-restored
```

A backup contains `redspine.db`, `blobs/`, and a `manifest.json` with SHA-256 checksums and blob count. `verify` checks every checksum, SQLite integrity, expected tables and unlisted files; `restore` refuses non-empty targets without `--force`, clears stale SQLite WAL/SHM files, and rotates the sync log epoch so paired clients resnapshot safely. Reclaim unreferenced blobs offline with `./redspine-backup gc --data-dir ./data [--dry-run]`. Inside the `redspine-server` release bundle, use `./scripts/redspine-backup` (the launcher loads bundled libraries) with `--data-dir ./data`; in Docker use `redspine-backup`.

---

## Import from Calibre

`scripts/calibre_import.py` migrates an existing Calibre library through the public Redspine API without writing to the Calibre folder (Python 3 standard library only):

```bash
python3 scripts/calibre_import.py \
  --library "/path/to/Calibre Library" \
  --base-url http://127.0.0.1:8080 \
  --username owner --password 'your-password'
```

- Imports EPUB/PDF files through the upload → analysis → staged-import pipeline, preserving Calibre titles, authors, publisher/language hints, sanitized descriptions and `cover.jpg` covers (uploaded as work covers).
- Multiple supported formats for one Calibre book become multiple digital assets under one work.
- Records with only unsupported formats (for example MOBI/AZW3) are imported as catalog-only works so your catalogue is complete; skipped formats are reported in the JSON summary.
- The source library is opened read-only (`sqlite3` `mode=ro`) and journal writes are refused inside the library folder. A journal (`--journal`, default `~/.local/state/redspine/calibre-import.json`) keeps reruns idempotent. Use `--dry-run` to preview, `--limit`/`--book-id` for partial imports, and `--skip-covers`/`--no-catalog-only`/`--no-description` to tune behavior.

---

## Current limits

- **Personal prototype:** single-owner first, no production hardening or multi-user permissions yet. Do not expose it directly to the internet.
- **PDF reader:** fixed-page PDFium reading with outline contents, in-book text search, dynamic fit, button zoom/pan (100–400%), page scrubber and Dim/Bright veil; PDF rotation, pinch/drag zoom gestures, PDF text selection/highlights/notes and TTS are not implemented yet.
- **EPUB/reader formats:** reflowable EPUB 2/3 and rasterized PDF work in the native reader; fixed-layout EPUB and CBR comic archives are not supported. CBZ ingest, online manga/webtoon/light-novel chapter reading, paged RTL/LTR/2-page-spread modes, and offline chapter downloads (persisted background transfer + local `file://` page reads on Android) are implemented; optional auto-download-ahead/remove-after-read preferences remain open.
- **Metadata providers:** Open Library, Google Books (optional API key), Hardcover (optional API token), and optional scraped Goodreads + Amazon providers (toggleable in Options, enabled by default with graceful fallback when blocked or layouts change), with automatic fallback between providers, expanded candidate fields (description, publisher, publish date, language, pages, ISBN-10/13, series, genres, rating) and offline test fixtures. Current gaps: edition fields are filled at Add book time and provider enrichment covers work-level fields + cover (edition-level re-enrichment is not exposed in the review UI yet); provider ratings are persisted but not merged into one cross-provider average; paid ISBNdb, audiobook/comic specialists and custom external provider HTTP plugins are not implemented.
- **Acquisition:** IRC search/DCC acquisition is implemented and stages results in Imports for manual review; searches return a multi-result picker for EPUB/PDF/CBZ matches before downloading the chosen item, and Options saves the server settings in the database (off by default). IRC TLS certificate/hostname verification is off by default (opt-in; useful for legacy/self-signed servers). Acquisition jobs run in detached Landlock-confined worker subprocesses with cleaned per-job quarantine directories, retention TTL cleanup, persistent ≥10 s search pacing, and a completed final audit ([design 16](docs/design/16-acquisition-audit.md)). Remaining limits: no IRC SASL/auth options and live validation uses the mock TLS server rather than public networks; IRC TLS verification stays opt-in/off by default.
- **Covers:** server generates `thumb` and `large` WebP variants on demand (with EXIF orientation applied to uploads); no client-side crop, additional sizes, or AVIF cover output yet.
- **Android:** emulator-verified; no physical-device test suite or written TalkBack sign-off yet, and soft-keyboard/IME behavior is covered on the emulator rather than hardware. Catalog/management screens require a server connection (downloaded books and reading sync/outbox work offline); cleartext HTTP is only for trusted LAN/testing, use HTTPS for real use.
- **Calibre import:** read-only migration covers EPUB/PDF assets, catalog-only records for other formats, covers and core metadata; Calibre custom columns, tags/series/ratings and full identifier mapping are not migrated.
- **Metadata/sources/operations:** edition-level re-enrichment UI, merged cross-provider ratings, paid ISBNdb/audiobook/comic providers, custom external metadata provider HTTP plugins, source login/authenticated-account flows (Cloudflare/JS challenges are not bypassed), camera ISBN scanning, full Android offline catalog mirror, and hardware v1 acceptance/TalkBack sign-off remain open. See [design 15](docs/design/15-unified-roadmap.md) for the current TODO list.

---

## Documentation

- **[Development, architecture and verification](docs/DEVELOPMENT.md)** — Blood architecture, build/test commands, CI/release workflows, verification counts, repository layout, product/design decisions, research index and roadmap.
- [Synthetic benchmarks](docs/benchmarks/README.md) — repeatable binary size, memory/CPU, feature latency and throughput measurements (`scripts/benchmark.sh`)
- [Design documents](docs/design/) — product, domain model, server, reading/sync, Android, cataloging/acquisition, API contract, roadmap.
- [Measurements and milestone evidence](docs/measurements/README.md).
- [Decisions (ADRs)](docs/decisions.md) and [gap register](docs/gap-register.md).
- [Research notes](docs/research/) (including the historical naming note 08).
- [Security policy and threat model](SECURITY.md) and [operations guide](OPERATIONS.md).
- [Third-party notices](THIRD_PARTY_NOTICES.md). No project license has been chosen yet.