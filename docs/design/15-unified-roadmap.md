# 15 — Unified Roadmap & Gap Analysis (Grimmory + OpenBooks + Mihon + LNReader)

**Status:** living roadmap · updated 2026-12-28 (`e50366d`)  
**Baseline:** `main` at `e50366d`. Blood pinned to **v0.0.25**.  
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

| # | Status | Gap | Why it matters | Approach | Effort |
|---|---|---|---|---|---|
| 1.1 | `[TODO]` | **Async background HTTP + decode queue** | `sync_client_covers` still runs blocking HTTP + WebP decode on the Android UI thread, causing stutter while scrolling. | Pure-C `pthread` worker pool in `android_platform_shim.c` (matching `rpDownloadUpdateApk` pattern); UI thread only uploads ready RGBA buffers. | M |
| 1.2 | `[TODO]` | **True tall-strip tiling (`BitmapRegionDecoder`)** | `900×16000` webtoon strips still get downscaled to fit a single `10.2 MB` buffer / `6144px` texture cap (2-pass `inSampleSize` helps GC/speed, not full 1:1 sharpness). | Slice images taller than `2048px` into native-width `~1200–1600px` tiles via `BitmapRegionDecoder` in `android_platform_shim.c` (or server-side slicing cached under `<blob_dir>/source-images/`). | L |
| 1.3 | `[DONE]` | **Pan-while-zoomed + double-tap-drag lock** | Pinch & double-tap-hold zoom bridge (`c714702`), scroll suppression during pinch/double-tap-hold drag, and horizontal `reader_pan_x` offset when zoomed above `100%`. | — | M |
| 1.4 | `[DONE]` | **`{offset}` pagination & `is_premium` skip (`e50366d`)** | Implemented in `sources.blood` + `asura-scans` **v1.4.0** (`offset={offset}`, skips `is_premium == true`). Remaining follow-up: optional source filter sheets (genre/status/order). | — | S–M |
| 1.5 | `[TODO]` | **Offline chapter downloads + seamless next-chapter scroll** | Online chapters require server reachability and show a manual end-of-chapter boundary. | Download chapter images to Android app storage with progress/cancel & storage cleanup; optionally auto-append next chapter at scroll end. | L |
| 1.6 | `[TODO]` | **Paged RTL/LTR manga mode & foldable 2-page spread** | Vertical webtoon scroll is great for manhwa, less ideal for traditional tankobon manga on foldables. | Per-work reading mode toggle (`Vertical` / `RTL paged` / `LTR paged` / `2-page spread`). | M |

---

### Tier 2 — Complete the LNReader Pillar (Light Novels)

| # | Status | Gap | Why it matters | Approach | Effort |
|---|---|---|---|---|---|
| 2.1 | `[DONE]` | **Online Light Novel text chapter reader (`e50366d`)** | Pure-Blood reflowable reader in `ui_chapter_reader_screen` (`max_w: 680`, warm dark surface, zoom-scaled typography, fullscreen HUD) + fixed `exec_pages_html` text mode (`decode_entities`, skips blanks, no `resolve_url`). | — | M |
| 2.2 | `[DONE]` | **AJAX chapter list support (`ajax-chapter-option`)** | Two-step AJAX chapter fetch in `sources.blood`, `sources_html.blood`, and `api.blood` (`data-novel-id` → `ajax-chapter-option?novelId={novel_id}`); `novgo-net` updated to **v1.3.0**. | — | S–M |
| 2.3 | `[DONE]` | **New-chapter unread badge** | `WorkView.unread_chapters` + `count_unread_chapters` SQL query + top-right crimson unread pill (`99+` cap) on Library cover cards. Optional Android push notifications remain post-v1. | — | S–M |
| 2.4 | `[TODO]` | **Illustration tap-to-zoom lightbox (EPUB/LN)** | Locked in [design 14](14-manga-and-light-novels.md) Phase 2, not yet wired. | Reuse the reader zoom overlay for embedded EPUB/LN images. | S |

---

### Tier 3 — Close the Grimmory / Physical-Library Gaps

| # | Status | Gap | Why it matters | Approach | Effort |
|---|---|---|---|---|---|
| 3.1 | `[TODO]` | **Camera ISBN scanner + "Review scans" queue** | Biggest remaining friction for cataloging physical shelves (still listed open in [08-roadmap.md](08-roadmap.md) M4). | Thin CameraX/ZXing JNI bridge + Blood scan queue UI with offline ISBN pending list and batch metadata resolve. | L |
| 3.2 | `[TODO]` | **Duplicate Center & merge UI** | Importing from Calibre + scans + IRC + sources inevitably creates duplicate works. | Server similarity check (ISBN, normalized title+author) + side-by-side merge sheet moving copies/chapters/progress to the surviving work. | M |
| 3.3 | `[TODO]` | **Watched inbox folder + CSV/JSON export** | Drop EPUB/PDF/CBZ files into a folder for auto-staged import; portable export for backup/ownership. | Polling watcher feeding `ingest.analyze` + `/api/v1/export` (CSV/JSON catalog + reading progress). | S–M |
| 3.4 | `[TODO]` | **Full offline catalog mirror on Android** | Management/Library screens are currently online-only; browsing physical books on the go without VPN fails. | Read-only local cache/bsqlite mirror synced from `/api/v1/sync/catalog` with clear offline banner. | L |
| 3.5 | `[TODO]` | **Reading stats & sessions screen** | No dedicated stats view (streaks, pages/chapters read, monthly chart). | Derive from existing reading progress/sessions + compact charts in shared client. | S–M |
| 3.6 | `[TODO]` | **PDF reader polish & genre/tag admin** | PDF lacks rotation, pinch-drag zoom, and highlights/notes; no dedicated genre-tree/tag merge UI. | Reuse the new `RedspineActivity` zoom bridge for PDF; add lightweight admin tag/genre management screen. | M |

---

### Tier 4 — Hardening, OpenBooks & Operations

| # | Status | Gap | Why it matters | Approach | Effort |
|---|---|---|---|---|---|
| 4.1 | `[DONE]` | **Source image cache eviction / size cap (`e50366d`)** | Added `SOURCE_IMAGE_CACHE_MAX_FILES = 1000` and `source_image_cache_prune` pruning oldest excess files by mtime on cache writes. | — | S |
| 4.2 | `[TODO]` | **Acquisition worker isolation & TLS strictness** | `acquire.irc` currently runs in-process inside `redspine_server` rather than an isolated worker, and IRC TLS defaults/retention need final audit. | Isolate into a separate subprocess/RPC worker with quarantine-only filesystem access; enforce TLS cert verification by default; add retention TTL. | M–L |
| 4.3 | `[DONE]` | **Direct public-domain sources (no IRC needed)** | Added built-in opt-in `gutendex-books` **v1.0.0** JSON source (Project Gutenberg via Gutendex API, `media_kind: "book"`). | — | S |
| 4.4 | `[TODO]` | **Accessibility (TalkBack) & hardware-device QA** | Foldables + regular phones need written TalkBack pass and real-device soak testing before v1 tag. | Refresh emulator E2E scripts, run 30-min reading soak, complete TalkBack checklist. | M |
| 4.5 | `[TODO]` | **Blood v0.0.26 upgrade watch** | `v0.0.26` is in release prep on `dev` with breaking changes. | Stay pinned to **v0.0.25** until tagged; upgrade on a dedicated branch using `blood rewrite`. | M |

---

## Suggested Immediate Next Sprints

1. **Sprint A (Manga smoothness & sharpness):** Items **1.1** (async `pthread` fetch/decode) + **1.2** (`BitmapRegionDecoder` tall-strip tiling) + **1.3** (pan-while-zoomed & scroll lock).
2. **Sprint B (LNReader completion):** Items **2.1** (online text chapter reader) + **2.2** (`ajax-chapter-option` for NovGo) + **2.3** (new-chapter unread badge).
3. **Sprint C (Plugin polish & safety):** Items **1.4** (`{offset}` pagination + `is_premium` filtering) + **4.1** (source image cache eviction) + **4.3** (public-domain sources).
4. **Sprint D (Grimmory capture & hygiene):** Items **3.1** (camera ISBN scanner) + **3.2** (Duplicate Center) + **3.3** (watched inbox + export).

*(Also note: [08-roadmap.md](08-roadmap.md) and [14-manga-and-light-novels.md](14-manga-and-light-novels.md) reflect pre-2026-12-28 snapshots; treat this document as the current prioritized gap list.)*
