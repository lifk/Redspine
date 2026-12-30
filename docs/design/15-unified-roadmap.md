# 15 — Unified Roadmap & Gap Analysis (Grimmory + OpenBooks + Mihon + LNReader)

**Status:** living roadmap · updated 2026-12-30  
**Baseline:** current working tree as of 2026-12-29; Blood pinned to **v0.0.26** (M42).
**Core engineering rule:** **Blood-first.** Keep as much of Redspine in pure Blood as possible (UI, state, parsers, layout, business logic); use tiny C/JNI/Java host bridges only where Android/OS APIs have no Blood path. Before every big implementation, check GitHub (`topic:blood-lang`, `awesome-blood`, Blood Bank, and recent `docs/research/*` notes) for OSS Blood projects to borrow ideas or patterns from (re-verifying compatibility against the pinned Blood version).  
**Related:** [08-roadmap.md](08-roadmap.md), [14-manga-and-light-novels.md](14-manga-and-light-novels.md), [17-feature-ux-parity-roadmap.md](17-feature-ux-parity-roadmap.md), [gap-register.md](../gap-register.md), [ideas.md](../ideas.md), [port-source-plugin skill](../../.agents/skills/port-source-plugin/SKILL.md).

> **Detailed feature/UX parity backlog:** [17-feature-ux-parity-roadmap.md](17-feature-ux-parity-roadmap.md) holds the detailed 2026-12-29 comparison against Mihon/LNReader, requirements and acceptance checks. Work app/reader UX first; the plugin/source ecosystem is deliberately **last**. Items 1.5a and 1.6 below are existing bases whose chapter semantics / paged interaction are refined in design 17 (P1.2/P1.4). **Phases 1–4 implementation status (2026-12-29):** app/reader parity, personal metadata/History/Updates, Options sections, backup/diagnostics, privacy/app lock/share-target, AniList tracker (fixture-verified), i18n/accessibility groundwork, pull-to-refresh/haptics, per-tab library profiles/default library (attached on book add, import approve and source add-to-library via long-press tab manage sheet), Android JobScheduler background refresh with per-work/per-library refresh overrides and notification tap-through, background offline page transfer after process kill, offline orphan GC and free-space guards are implemented; RTL layout mirroring with Arabic translations and mirrored screenshots, static launcher shortcuts (Continue/Search/Downloads/Updates) and predictive Back are implemented; M53 added Arabic/Spanish secondary translations (storage/filter/Work Detail), a real Android virtual accessibility tree (`AccessibilityNodeProvider`), a portrait/landscape/fold/tablet/process-death emulator matrix and a reproducible soak harness. M54 fixed CBZ approval to create a readable manga chapter, offline local `file://` page decode/mode cycling, reader HUD polish and singleTask deep-link reuse, expanded reader QA (HUD/zoom/RTL/LTR/tap/swipe/spread/rotation/sheets/back), and ran the integrated 30-minute soak (167 cycles/1808s, stable PID, crash-free, peak PSS 121.7 MB). M55 cleaned up Work Detail by moving reading status/tags and external tracking into three-dot overlay sheets and added the persisted External tracking Settings opt-in (hidden by default; connected legacy AniList accounts auto-enable). Phase 4 emulator QA passed 136/136 checks on the final 0.2.158 build (integrated-soak run 113/113 on M54/0.2.157) (`phase4_runtime_test.py`), including clean Work Detail/actions sheets/external-tracking gate, storage server status, notification tap-through, background offline transfer after process kill, RTL/translated overflow screenshots, predictive Back navigation, accessibility labels/44pt targets, reader modes/sheets and rotation/fold/tablet viewport checks. Live tracker OAuth/device QA, full manual TalkBack sign-off, deferred app-wide secondary-copy translation/font scaling and share-provider grants remain open.

---

## Executive Summary

Redspine currently covers all four pillars in a **single Blood-first app**:
- **Grimmory (Library & Books):** Mature — works/editions/copies, physical + digital tracking, FTS5 search, EPUB/PDF readers, highlights/sync, Calibre importer, backup/restore, personal libraries/shelves/facets.
- **OpenBooks (Acquisition):** Working and audited — durable `acquire.irc` job in detached Landlock-confined worker subprocesses, two-step search → select → DCC download → safe extract → staged import, persistent ≥10 s search pacing, per-job quarantine and retention TTL cleanup. IRC TLS certificate verification remains opt-in/off by default per operator constraint; see [design 16](16-acquisition-audit.md).
- **Mihon (Manga & Webtoons):** Live end-to-end — `asura-scans` **v1.4.0** JSON API (`{offset}` pagination, `is_premium` skipped), cached server image proxy (1000-file eviction), cover-first `SourceBrowse` grid, Library origin badges, CBZ ingest + page API, online chapter reading, fullscreen HUD, async `pthread` fetch/decode queue, `BitmapRegionDecoder` tall-strip tiling, and pinch/double-tap-hold zoom with pan.
- **LNReader (Light Novels):** Live end-to-end — `novgo-net` **v1.3.0** (`div.con` covers, Popular/Latest/Search, two-step AJAX chapter loading), pure-Blood online text chapter reader, shared `work_chapter`/`user_chapter_progress` model, new-chapter unread badges, and built-in `gutendex-books` public-domain source.

The clearest remaining gaps are now product depth and hardening rather than architecture: **offline chapter downloads**, **physical-book capture and offline catalog mirror**, **accessibility/hardware QA** (acquisition worker isolation, retention and final audit are complete; IRC TLS verification remains opt-in by operator constraint). Open items stay `[TODO]` until present in code.

---

## Priority Roadmap (Recommended Build Order)

### Tier 1 — Make Manga/Webtoons Feel Like Mihon (Highest User Impact)

| # | Status | Gap | Why it matters | Approach | Effort |
|---|---|---|---|---|---|
| 1.1 | `[DONE]` | **Async background HTTP + decode queue** | Detached `pthread` workers (`AndroidImgQ` in `android_platform_shim.c`) run HTTP(S) fetches + `BitmapRegionDecoder` decodes off the UI thread with a thread-safe pinned 4-entry strip byte cache and generation-based cancellation. Blood (`abi.blood`) manages cached center-out payload priority, stale-job retention, zero-copy ownership adoption, and non-blocking GPU texture uploads; Vulkan copies only changed visible slots into a separate per-frame pixel buffer (M43). Vertical pages are virtualized around the current page with cached scroll metrics, zoom preserves scroll position, double-tap zoom requires a clean tap and does not trigger on scroll, and image workers reuse keep-alive/TLS sessions with 4-way parallel decoding (M45). Prefetch now covers 8 pages ahead / 4 behind with a matching render band, using a payload-ranked native queue (current page alone first, then next/prev, then further ahead before far behind), aborts out-of-window downloads, polls from a cached payload, uses AOSP OverScroller spline fling with historical touch samples, dispatches touch scrolls directly to the scene, invalidates page/window changes, uploads textures with paint-only frames and direct WindowHost calls, and targets 1536 px reader decode within the 160 MiB image budget (M46). | — | M |
| 1.2 | `[DONE]` | **True tall-strip tiling (`BitmapRegionDecoder`)** | Client slices strips `> 2200px` tall into `1500px` vertical tiles (`&y=&h=`), Android decodes each via `BitmapRegionDecoder` at native width (`5.4 MiB` RGBA under Blood's `16 MiB` cap) with a 1-entry raw byte cache in `abi.blood`. | — | L |
| 1.3 | `[DONE]` | **Pan-while-zoomed + double-tap-drag lock** | Pinch & double-tap-hold zoom bridge (`c714702`), scroll suppression during pinch/double-tap-hold drag, and horizontal `reader_pan_x` offset when zoomed above `100%`. | — | M |
| 1.4 | `[DONE]` | **`{offset}` pagination, `is_premium` skip & source filter sheets** | `asura-scans` **v1.4.0** (`offset={offset}`, skips `is_premium == true`) plus declarative source filters: descriptors declare `filters.genres/statuses/orders` choices, `{genre}`/`{status}`/`{order}` placeholders render into search and popular/latest URLs server-side, and the shared `SourceBrowse` screen has a Filters sheet with Any/choice chips, Apply/Clear and request wiring (client model tests 118/118, server tests 68/68). | — | S–M |
| 1.5a | `[DONE]` | **Seamless next-chapter scroll** | Shared chapter reader auto-appends the next readable chapter (CBZ asset or online source pages) below the current chapter with labelled chapter boundaries, loading/error/retry states, per-chapter asset page URLs, and inline next-chapter append at the end card without resetting the reader; client model tests 119/119. | — | M |
| 1.5b | `[DONE]` | **Offline chapter downloads v1** | Persistent chapter download queue/manifests (queued/downloading/paused/error/complete), page-by-page local `file://` reads, per-row/reader actions, download-unread, app-private `downloads/` storage, cache usage/clear controls, completion notifications, orphan/partial-directory prune and low-free-space guards. Android JobScheduler periodic background refresh (15 min, Keystore token decrypt, private new-chapter notification with tap-through and per-work/per-library override cadence) and persisted background offline page transfer (job 4206, asset/source manifest + page bytes after process kill, M52) are implemented and emulator-verified; auto-download-ahead/remove-after-read remain optional follow-ups. | M–L |
| 1.6 | `[DONE]` | **Paged RTL/LTR manga mode & foldable 2-page spread** | Shared chapter reader now cycles `Vertical` / `RTL paged` / `LTR paged` / `2-page spread` from the reader top bar, renders single pages or two-page spreads with bounded window/page slots, and provides Prev/Next page plus end-of-chapter controls; model tests verify mode cycling, bounded stepping, spread pairing and text-chapter rejection (client 117/117). | — | M |

---

### Tier 2 — Complete the LNReader Pillar (Light Novels)

| # | Status | Gap | Why it matters | Approach | Effort |
|---|---|---|---|---|---|
| 2.1 | `[DONE]` | **Online Light Novel text chapter reader (`e50366d`)** | Pure-Blood reflowable reader in `ui_chapter_reader_screen` (`max_w: 680`, warm dark surface, zoom-scaled typography, fullscreen HUD) + fixed `exec_pages_html` text mode (`decode_entities`, skips blanks, no `resolve_url`). | — | M |
| 2.2 | `[DONE]` | **AJAX chapter list support (`ajax-chapter-option`)** | Two-step AJAX chapter fetch in `sources.blood`, `sources_html.blood`, and `api.blood` (`data-novel-id` → `ajax-chapter-option?novelId={novel_id}`); `novgo-net` updated to **v1.3.0**. | — | S–M |
| 2.3 | `[DONE]` | **New-chapter unread badge** | `WorkView.unread_chapters` + `count_unread_chapters` SQL query + top-right crimson unread pill (`99+` cap) on Library cover cards. Optional Android push notifications remain post-v1. | — | S–M |
| 2.4 | `[DONE]` | **Illustration tap-to-zoom lightbox (EPUB/LN)** | Native EPUB/Light-Novel reader images are tappable and open a full-screen lightbox with 50–400% zoom +/-/reset, pan controls, Back/Escape close, pinch/double-tap-drag gesture wiring through the existing reader zoom bridge, and an on-demand 1024px high-resolution decode for the opened plate (Android core 56/56, arm64 cdylib build OK). | — | S |

---

### Tier 3 — Close the Grimmory / Physical-Library Gaps

| # | Status | Gap | Why it matters | Approach | Effort |
|---|---|---|---|---|---|
| 3.1 | `[TODO]` | **Camera ISBN scanner + "Review scans" queue** | Biggest remaining friction for cataloging physical shelves (still listed open in [08-roadmap.md](08-roadmap.md) M4). | Thin CameraX/ZXing JNI bridge + Blood scan queue UI with offline ISBN pending list and batch metadata resolve. | L |
| 3.2 | `[DONE]` | **Duplicate Center & merge UI** | `GET /api/v1/duplicates` groups works by shared ISBN or normalized title+author; `POST /api/v1/works/{id}/merge` moves editions/copies/assets, chapters, authors (deduped), series/genres/tags, collections, metadata scores/claims/locks, reading status and source links to the survivor and soft-deletes the duplicate; Activity now includes a Duplicate Center panel with merge actions (verified in live ingest 105 checks, client 114/114). | — | M |
| 3.3 | `[DONE]` | **Watched inbox folder + CSV/JSON export** | `REDSPINE_INBOX_DIR` watcher scans stable regular EPUB/PDF/CBZ files, stages them (duplicate-aware) with `auto_approve` default off, enqueues `ingest.analyze`, and moves handled/unsupported files to `.processed/`/`.rejected/`; `GET /api/v1/export?format=json|csv` exports catalog + reading progress fields (auth required; verified in live ingest 98 checks). | — | S–M |
| 3.4 | `[PARTIAL]` | **Full offline catalog mirror on Android** | Host GET mirror fallback now covers works/overview/collections/libraries; mutations queue and full catalog snapshot mirror remain. | Read-only local cache/bsqlite mirror synced from `/api/v1/sync/catalog` with clear offline banner. | L |
| 3.5 | `[DONE]` | **Reading stats & sessions screen** | `GET /api/v1/reading/stats` derives total time/sessions/units, reading/finished counts, annotations, current streak, daily rows and monthly aggregates from sync-store sessions/daily stats/reading states; shared Reading stats screen (sidebar/rail/More/palette) shows summary cards, monthly progress bars and recent days (client 115/115, server live sync 86 checks). | — | S–M |
| 3.6 | `[TODO]` | **PDF reader polish** | PDF lacks rotation, pinch-drag zoom, and highlights/notes. | Reuse the new `RedspineActivity` zoom bridge for PDF; add PDF highlights/notes. | M |
| 3.7 | `[DONE]` | **Genre-tree & tag admin** | `GET/POST/PATCH/DELETE /api/v1/genres` + `POST /api/v1/genres/{id}/merge` and `GET/POST/PATCH/DELETE /api/v1/tags` + `POST /api/v1/tags/{id}/merge`; work creation now shares genre slugs; Activity has a Genres & tags panel for create, rename/merge target, merge and empty delete (live ingest 120 checks, client 116/116). | — | S–M |

---

### Tier 4 — Hardening, OpenBooks & Operations

| # | Status | Gap | Why it matters | Approach | Effort |
|---|---|---|---|---|---|
| 4.1 | `[DONE]` | **Source image cache eviction / size cap (`e50366d`)** | Added `SOURCE_IMAGE_CACHE_MAX_FILES = 1000` and `source_image_cache_prune` pruning oldest excess files by mtime on cache writes. | — | S |
| 4.2 | `[DONE]` | **Acquisition worker isolation, retention & final audit** | Background/explicit jobs run in detached worker subprocesses with fail-closed Linux Landlock filesystem confinement (DB/blob RW + system CA/DNS RO), cleaned per-job quarantine directories, retention TTL (`REDSPINE_ACQUISITION_RETENTION_S`, default 7 days), persistent ≥10 s search pacing, bounded IRC lines/result DCC, direct-file magic checks, honest `SERVICE_VERSION` CTCP VERSION, and completed audit in [design 16](16-acquisition-audit.md). IRC TLS verification remains opt-in/off by default per operator constraint; enable with CA when TLS 1.2+ is available. | — | M–L |
| 4.3 | `[DONE]` | **Direct public-domain sources (no IRC needed)** | Added built-in opt-in `gutendex-books` **v1.0.0** JSON source (Project Gutenberg via Gutendex API, `media_kind: "book"`). | — | S |
| 4.4 | `[PARTIAL]` | **Accessibility (TalkBack) & hardware-device QA** | Expanded click descriptions/labels, 200% font clamp, reduce motion, English/Spanish/Arabic i18n and RTL detection are in place; M53 exposes shared UI through an Android `AccessibilityNodeProvider` (verified by `uiautomator dump` and 44pt target checks), adds Arabic/Spanish secondary-copy overflow screenshots, and automates portrait/landscape/fold/tablet/process-death QA. M54 integrated and completed the 30-minute soak inside the live-server QA fixture (167 cycles, 1808s, stable PID, crash-free, peak PSS 121.7 MB). Written manual TalkBack sign-off and remaining secondary-copy/widget font-scale polish (deferred) remain before v1 tag. | Run manual TalkBack checklist; finish remaining secondary-copy/widget font-scale polish. | M |
| 4.5 | `[DONE]` | **Blood v0.0.26 upgrade** | Upgraded 2026-12-29 (M42): pin/locks to v0.0.25 → v0.0.26, explicit manifest deps, root CLI wrappers in `packages/cli`, refreshed Android host/headers preserving local hooks, full offline gate **PASS=20 FAIL=0** and Android core **56/56**. | — | M |

---

## Suggested Immediate Next Sprints

Only genuinely open items are listed; completed work is not rescheduled.

1. **Sprint A (Reader & offline):** Item **1.5b** (offline chapter downloads).
2. **Sprint B (Capture & library hygiene):** Item **3.1** (camera ISBN scanner + Review scans queue).
3. **Sprint C (Platform & hardening):** Items **3.4** (full offline catalog mirror on Android) + **3.6** (PDF reader polish, deprioritized) + **4.4** (accessibility/TalkBack & hardware QA).

*(Also note: [08-roadmap.md](08-roadmap.md) remains a pre-2026-12-28 snapshot; [14-manga-and-light-novels.md](14-manga-and-light-novels.md) tracks the manga/LN phases. Treat this document as the current prioritized gap list.)*
