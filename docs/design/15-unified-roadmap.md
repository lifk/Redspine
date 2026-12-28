# 15 — Unified Roadmap & Gap Analysis (Grimmory + OpenBooks + Mihon + LNReader)

**Status:** living roadmap · created 2026-12-28  
**Baseline:** `main` at `ddcaae9` (+ uncommitted fullscreen overlay HUD, pinch/double-tap-hold zoom bridge, 2-pass `inSampleSize` decode). Blood pinned to **v0.0.25**.  
**Core engineering rule:** **Blood-first.** Keep as much of Redspine in pure Blood as possible (UI, state, parsers, layout, business logic); use tiny C/JNI/Java host bridges only where Android/OS APIs have no Blood path. Before every big implementation, check GitHub (`topic:blood-lang`, `awesome-blood`, Blood Bank, and recent `docs/research/*` notes) for OSS Blood projects to borrow ideas or patterns from (re-verifying compatibility against the pinned Blood version).  
**Related:** [08-roadmap.md](08-roadmap.md), [14-manga-and-light-novels.md](14-manga-and-light-novels.md), [gap-register.md](../gap-register.md), [ideas.md](../ideas.md), [port-source-plugin skill](../../.agents/skills/port-source-plugin/SKILL.md).

---

## Executive Summary

Redspine already covers the core of all four inspirations in a **single Blood-first app**:
- **Grimmory (Library & Books):** Mature — works/editions/copies, physical + digital tracking, FTS5 search, EPUB/PDF readers, highlights/sync, Calibre importer, backup/restore.
- **OpenBooks (Acquisition):** Working — durable `acquire.irc` job, two-step search → select → DCC download → safe extract → staged import.
- **Mihon (Manga & Webtoons):** Live end-to-end — `asura-scans` v1.3.0 JSON API, cached server image proxy, cover-first `SourceBrowse` grid, Library origin badges, online chapter reading, fullscreen HUD, zoom bridge.
- **LNReader (Light Novels):** Partial — `novgo-net` v1.2.0 (`div.con` covers, Popular/Latest/Search), shared `work_chapter` model, **missing the online text chapter reader & AJAX chapter loading**.

The clearest remaining gaps are **no longer missing architecture** — they are **reader responsiveness/sharpness on Android**, **online Light Novel reading**, **physical-book capture & library hygiene**, and **security/cache hardening**.

---

## Priority Roadmap (Recommended Build Order)

### Tier 1 — Make Manga/Webtoons Feel Like Mihon (Highest User Impact)

| # | Gap | Why it matters | Approach | Effort |
|---|---|---|---|---|
| 1.1 | **Async background HTTP + decode queue** | `sync_client_covers` still runs blocking HTTP + WebP decode on the Android UI thread, causing stutter while scrolling. | Pure-C `pthread` worker pool in `android_platform_shim.c` (matching `rpDownloadUpdateApk` pattern); UI thread only uploads ready RGBA buffers. | M |
| 1.2 | **True tall-strip tiling (`BitmapRegionDecoder`)** | `900×16000` webtoon strips still get downscaled to fit a single `10.2 MB` buffer / `6144px` texture cap (pixelation on very tall strips). | Slice images taller than `2048px` into native-width `~1200–1600px` tiles via `BitmapRegionDecoder` in `android_platform_shim.c` (or server-side slicing cached under `<blob_dir>/source-images/`). | L |
| 1.3 | **Pan-while-zoomed + double-tap-drag lock** | Zooming above `100%` scales `page_w` without horizontal panning, and `super.dispatchTouchEvent` still scrolls vertically during double-tap-hold drag. | Track `pan_x`/`pan_y` when `zoom > 100%` (clamped to zoomed bounds) and suppress vertical scroll during active double-tap drag in `RedspineActivity.java` / `abi.blood`. | M |
| 1.4 | **Source feed pagination, filters & premium filtering** | `api.asurascans.com` uses `offset=` (not `page=`), so page 2 currently repeats page 1; locked/premium chapters (`is_premium`) still appear in the list. | Add `{offset}` template placeholder in `sources.blood`, optional filter descriptors (genre/status/order), and `skip_if_true` / premium filtering on chapter JSON items. | S–M |
| 1.5 | **Offline chapter downloads + seamless next-chapter scroll** | Online chapters require server reachability and show a manual end-of-chapter boundary. | Download chapter images to Android app storage with progress/cancel & storage cleanup; optionally auto-append next chapter at scroll end. | L |
| 1.6 | **Paged RTL/LTR manga mode & foldable 2-page spread** | Vertical webtoon scroll is great for manhwa, less ideal for traditional tankobon manga on foldables. | Per-work reading mode toggle (`Vertical` / `RTL paged` / `LTR paged` / `2-page spread`). | M |

---

### Tier 2 — Complete the LNReader Pillar (Light Novels)

| # | Gap | Why it matters | Approach | Effort |
|---|---|---|---|---|
| 2.1 | **Online Light Novel text chapter reader** | `novgo-net` extracts `#chapter-content p` text, not images — opening an online LN chapter currently hits the image/CBZ reader path. | Add a dedicated reflowable Blood text-chapter reader (continuous vertical scroll, font size, line height, Obsidian/Paper/OLED themes, live `user_chapter_progress` sync) backed by `POST /api/v1/sources/{id}/pages` (text mode). | M |
| 2.2 | **AJAX chapter list support (`ajax-chapter-option`)** | Per official LNReader `readnovelfull/template.ts`, `novgo.net` (`anf.net`) uses AJAX for full chapter lists; inline `ul.list-chapter li a` can miss chapters on long novels. | Support an optional two-step chapter fetch (extract `data-novel-id` → fetch AJAX endpoint) in `sources_html.blood` and update `plugins/novgo-net.json`. | S–M |
| 2.3 | **New-chapter unread badge & Android notifications** | The `sources.refresh_chapters` durable job exists, but users get no visible badge or notification when followed manga/LN get new chapters. | Track `new_chapter_count` per work since last read; show subtle badge on Library cover cards and optional Android summary notification. | S–M |
| 2.4 | **Illustration tap-to-zoom lightbox (EPUB/LN)** | Locked in [design 14](14-manga-and-light-novels.md) Phase 2, not yet wired. | Reuse the reader zoom overlay for embedded EPUB/LN images. | S |

---

### Tier 3 — Close the Grimmory / Physical-Library Gaps

| # | Gap | Why it matters | Approach | Effort |
|---|---|---|---|---|
| 3.1 | **Camera ISBN scanner + "Review scans" queue** | Biggest remaining friction for cataloging physical shelves (still listed open in [08-roadmap.md](08-roadmap.md) M4). | Thin CameraX/ZXing JNI bridge + Blood scan queue UI with offline ISBN pending list and batch metadata resolve. | L |
| 3.2 | **Duplicate Center & merge UI** | Importing from Calibre + scans + IRC + sources inevitably creates duplicate works. | Server similarity check (ISBN, normalized title+author) + side-by-side merge sheet moving copies/chapters/progress to the surviving work. | M |
| 3.3 | **Watched inbox folder + CSV/JSON export** | Drop EPUB/PDF/CBZ files into a folder for auto-staged import; portable export for backup/ownership. | Polling watcher feeding `ingest.analyze` + `/api/v1/export` (CSV/JSON catalog + reading progress). | S–M |
| 3.4 | **Full offline catalog mirror on Android** | Management/Library screens are currently online-only; browsing physical books on the go without VPN fails. | Read-only local cache/bsqlite mirror synced from `/api/v1/sync/catalog` with clear offline banner. | L |
| 3.5 | **Reading stats & sessions screen** | No dedicated stats view (streaks, pages/chapters read, monthly chart). | Derive from existing reading progress/sessions + compact charts in shared client. | S–M |
| 3.6 | **PDF reader polish & genre/tag admin** | PDF lacks rotation, pinch-drag zoom, and highlights/notes; no dedicated genre-tree/tag merge UI. | Reuse the new `RedspineActivity` zoom bridge for PDF; add lightweight admin tag/genre management screen. | M |

---

### Tier 4 — Hardening, OpenBooks & Operations

| # | Gap | Why it matters | Approach | Effort |
|---|---|---|---|---|
| 4.1 | **Source image cache eviction / size cap** | `<blob_dir>/source-images/` grows unbounded as users browse sources and read chapters. | Add configurable max size (e.g. `2 GB`) + LRU/age eviction inside a durable maintenance job. | S |
| 4.2 | **Acquisition worker isolation & TLS strictness** | `acquire.irc` currently runs in-process inside `redspine_server` rather than an isolated worker, and IRC TLS defaults/retention need final audit. | Isolate into a separate subprocess/RPC worker with quarantine-only filesystem access; enforce TLS cert verification by default; add retention TTL. | M–L |
| 4.3 | **Direct public-domain sources (no IRC needed)** | Many users want legal classics with one click without configuring IRC. | Add built-in declarative JSON plugins for Standard Ebooks / Project Gutenberg / Internet Archive OPDS. | S |
| 4.4 | **Accessibility (TalkBack) & hardware-device QA** | Foldables + regular phones need written TalkBack pass and real-device soak testing before v1 tag. | Refresh emulator E2E scripts, run 30-min reading soak, complete TalkBack checklist. | M |
| 4.5 | **Blood v0.0.26 upgrade watch** | `v0.0.26` is in release prep on `dev` with breaking changes. | Stay pinned to **v0.0.25** until tagged; upgrade on a dedicated branch using `blood rewrite`. | M |

---

## Suggested Immediate Next Sprints

1. **Sprint A (Manga smoothness & sharpness):** Items **1.1** (async `pthread` fetch/decode) + **1.2** (`BitmapRegionDecoder` tall-strip tiling) + **1.3** (pan-while-zoomed & scroll lock).
2. **Sprint B (LNReader completion):** Items **2.1** (online text chapter reader) + **2.2** (`ajax-chapter-option` for NovGo) + **2.3** (new-chapter unread badge).
3. **Sprint C (Plugin polish & safety):** Items **1.4** (`{offset}` pagination + `is_premium` filtering) + **4.1** (source image cache eviction) + **4.3** (public-domain sources).
4. **Sprint D (Grimmory capture & hygiene):** Items **3.1** (camera ISBN scanner) + **3.2** (Duplicate Center) + **3.3** (watched inbox + export).

*(Also note: [08-roadmap.md](08-roadmap.md) and [14-manga-and-light-novels.md](14-manga-and-light-novels.md) reflect pre-2026-12-28 snapshots; treat this document as the current prioritized gap list.)*
