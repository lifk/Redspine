# 17 — Feature & UX Parity Roadmap (vs Mihon and LNReader)

**Status:** living roadmap · created 2026-12-29; baseline refreshed 2027-01-01 (M68)
**Baseline:** current tree Blood **v0.0.30**, M70; original comparison baseline commit `0dc2b83` / release **0.2.144**.
**Source:** three read-only comparison audits against Mihon `main` (`/tmp/opencode/mihon`) and LNReader `master` (2.1.5 + plugin repo), synthesized with the current Redspine codebase.  
**Related:** [15-unified-roadmap.md](15-unified-roadmap.md), [14-manga-and-light-novels.md](14-manga-and-light-novels.md), [13-screen-catalog.md](13-screen-catalog.md), [11-visual-revamp-obsidian-crimson.md](11-visual-revamp-obsidian-crimson.md), [18-blood-android-performance-survey-2026-12-29.md](../research/18-blood-android-performance-survey-2026-12-29.md).

## Implementation status (2026-12-29 session; current status M68 2027-01-01)

- **Current status (M70, 2027-01-01):** Blood v0.0.30 (M63–M70), migrations 24; 8 validated opt-in built-in source templates (`asura-scans` **v1.4.0**, `flame-comics` **v1.0.0**, `gutendex-books` **v1.0.0**, `hentai2read` **v1.1.0**, `hitomi-la` **v1.3.0** tier-2 JS, `mangadex` **v1.1.0**, `mangakakalot` **v1.2.0**, `novgo-net` **v1.4.0**); offline chapter downloads (job 4206), paged RTL/LTR/spread, seamless next-chapter scroll, EPUB/LN lightbox, SourceBrowse filters and the M68 image pipeline are shipped. The P1/P2/P4 notes below remain the 2026-12-29 implementation record.
- **M68 image pipeline:** server image proxy offloaded to an 8-worker HTTP worker lane with per-request tickets and pooled upstream TLS keep-alive (up to 64 idle, 20 s TTL, liveness check) with 3-attempt 429/5xx/network retry; Android source-browse covers decode at 256 px and fan out without rank-0 lock; reader slots 40..59 decode 1536/2048 px and rank-0 exclusive scheduling applies only to reader pages with `max_dim > 256`. Cold live results: 25 covers ~25 s→2.0 s, 24 pages ~24 s→4.0 s, 8 concurrent pages 7.33 s→0.92 s; server **94/94**, full gate **PASS=26 FAIL=0** in 116 s.

**Phase 1 — core implemented (partial where noted):**
- **P1.1/P1.2 done in model + Android host:** per-chapter local progress/debounce/flush on close and scroll stop, restore saved page/scroll, combined-index spans with per-span local counters and titles, on-demand next-chapter append near the last 5 pages, per-chapter finished writes, HUD Next without completion, transition card/loading/error/retry, offline outbox progress writes; model tests cover restore, debounce payload, local vs combined indices, close flush, completion, paged transition.
- **P1.3 done in model + Android persistence:** shared reader prefs file (`shared_reader_prefs.txt`) with theme (Obsidian/Sepia/Paper/OLED/Warm), typeface, real font size, line/paragraph/margin/alignment, default manga mode, per-work mode overrides, double-tap toggle, keep-awake, progress visibility, tap-zone scheme, auto-scroll, Wi-Fi-only prefetch, haptics/reduce-motion, pinned/favorite/catalog view state, locale, app pull-to-refresh and system-font-scale toggle; shared Options wired live and reset; native reader prefs stay compatible.
- **P1.4 done in model + shared scene (M54 emulator pass):** horizontal paged reader with drag/swipe snap, edge resistance, tap zones/keys, RTL/LTR mapping, spread pairing only on wide/landscape/foldable viewports, transition page, logical-page preservation. M54 verifies on the emulator against an offline local CBZ chapter: HUD mode cycle vertical→RTL→LTR→spread, RTL left/right keys, RTL left/right tap zones, LTR right key and swipe turns, short-drag guard, single-page phone portrait vs 2-page spread on landscape rotation, and page preservation across rotation.
- **P1.5 implemented (M54 reader controls verified; M67/M68 current):** unified 50–300% zoom, pan X/Y clamping to edges, anchored double-tap, pan while zoomed, native pinch pan Y plumbing, 2048px active-page decode when zoomed (1536px otherwise), resize/fold pan clamp and scroll anchor. M67 keeps ordinary 2203×2880 pages whole (only ratio≥3 tall strips slice) with AVIF region crop fallback; M68 decodes Android source-browse covers at 256 px without rank-0 reader lock, while reader slots 40..59 decode 1536/2048 px and rank-0 exclusive scheduling applies only to reader pages with `max_dim > 256`. Android M54 verifies local offline page decode/display, HUD zoom in/reset, and reader rotation; full multi-corner pinch measurement remains model/host tested.
- **P1.6 implemented (except long-press; M54 HUD/sheets verified):** HUD chapters drawer, scrubbable progress bar, chapter/download/page actions sheet, settings sheet (tap zones, volume invert, auto-scroll, keep awake, progress visibility, brightness dim), one-time tap hint, theme/background, hardware keys/volume mapping, keep-awake flag, host auto-scroll, bookmark toggle (local persisted). M54 emulator QA opens the HUD via page tap, verifies Chapters/Settings/Page actions sheets (including settings labels and bookmark/download actions), and closes reader back to Work Detail; long-press context actions and cover-from-page/source-browser open remain follow-ups.
- **P1.7 implemented (M68 server image pipeline):** per-page loading/error/retry state wired to image queue failures, tried-key cleanup, immediate manual retry, metered-network detection + Wi-Fi-only ahead window (3/1 vs 8/4) and HUD notice. M68 offloads the server image proxy to an 8-worker HTTP lane with per-request tickets and pooled upstream TLS keep-alive/retry (25 covers ~25 s→2.0 s, 24 pages ~24 s→4.0 s, 8 concurrent pages 7.33 s→0.92 s).
- **P1.8 partial:** system font scale plumbed to reader text with clamp and app `Use system font scale` toggle, labels/click descriptions on reader and navigation controls/images, width/fold re-anchor and cutout-aware HUD insets; Android publishes the shared accessibility tree through an `AccessibilityNodeProvider` (labels/roles/bounds/actions; verified with `uiautomator dump` and the 44pt target check), while the full manual TalkBack checklist and app-wide widget font scaling remain pending/deferred.
- **Verification (historical M62 snapshot — current counts live in [`AGENTS.md`](../../AGENTS.md#current-state) and [`docs/measurements/`](../measurements/README.md)):** Phase 4 emulator QA **137/137** checks on the final 0.2.165 build (M62 rerun) via `packages/android/scripts/phase4_runtime_test.py` (includes clean Work Detail/three-dot personal + tracker sheets + External tracking Settings opt-in, CBZ approval/offline reader, HUD/modes/sheets/rotation, virtual accessibility tree, translation overflow, rotation/fold/tablet matrix and process-death restore); M54 integrated 30-minute soak **167 cycles/1808s, stable PID, crash-free, peak PSS 121.7 MB** via `phase4_soak_test.py`.

**Phase 2 — offline chapters/cache implemented; offline catalog mirror partial:**
- **P2.1 implemented (M54 offline local-image fix):** persistent chapter download queue/manifest (queued/downloading/paused/error/complete), page-by-page download via `OFFLINE_PAGE` into app-private `downloads/`, per-row and reader download/remove/pause/retry actions, offline chapter open using local `file://` pages, download-unread, JSON persistence across restart, completion notifications/haptics; image queue reads local files (M54 fixed `file://` URLs so async page decode no longer prefixes the server URL and verified local pages load without errors). Orphan/partial download directories are pruned against active manifests (`offline_prune_orphans`); periodic background refresh runs on Android via JobScheduler (see P3.8). True background page transfer while the app process is killed is implemented via persisted `OfflineDownloadJobService` (job 4206): it decrypts the Keystore token, fetches asset/source manifests + page bytes through the same server/proxy routes, writes atomic local page files and updates the manifest for relaunch (M52). Source offline queueing persists `remote_series_id` and uses the source image proxy; optional auto-download-ahead/remove-after-read preferences remain future polish.
- **P2.2 implemented:** bounded on-device image disk cache (atomic writes, 7-day TTL, 200 MiB LRU prune, clear + usage), local `file://` support, storage summary/clear UI. Server ETag/Cache-Control honoring remains a follow-up.
- **P2.3 implemented (host GET mirror):** successful GETs for works/overview/collections/libraries are mirrored per path; offline/failed requests fall back to cached JSON (used for Library/Work Detail/Chapters when server unreachable). Offline banner styling and mutation queue UX remain.
- **P2.4 implemented:** dedicated Downloads & storage Options section with server-status line (URL, version, connected state, server DB/blob sizes from `/api/v1/backup/status`), platform storage-folder line, storage summary (downloaded chapters, cache MiB, tracked downloads, free device MiB), numbered offline rows, per-device clear cache, bulk delete-all and numbered delete-by-range with two-step danger confirmation, low-space warning (<256 MiB) and a 64 MiB download guard; clearing the cache preserves downloaded chapters. Emulator QA seeds two offline entries, loads server status, deletes one by range and confirms the remaining count.

**Phase 3 — implemented (partial where noted):**
- **P3.1 implemented:** unread/reading/finished/started/downloaded/has-chapters/favorite/tracked/source/language filters, field search tokens (`author:`, `series:`, `genre:`, `source:`, `lang:`, `unread:`, `downloaded:`, `reading:`, `finished:`, `rating:`), plain search sanitized for server, expanded sorts (title/author/series/rating/unread/updated/random + direction), persisted view state, clear/reset. Library renders 24-work batches with sentinel-driven infinite scroll (web + Android hosts), and the default `Recent` order is most recently read first (`reading_history` latest activity, `updated_at` fallback) in server catalog queries.
- **P3.2 implemented:** library top tabs with counts/selected state, pinned-first ordering, favorites toggle/filter persisted; per-tab persisted sort/filter/group profiles, filter-sheet `Set default`, and a ★ default marker stored in shared prefs; entering Catalog applies the default library and its profile once. The default library id is now sent as `library_id` on manual book creation, staged-import approval (new and existing work) and source add-to-library; the server validates ownership and inserts membership in the same request (unknown/foreign ids never attach). On fold/desktop, long-press on any library or shelf tab (shared `on_input` timer, 450 ms, 12 pt slop, haptic, Back closes) opens a manage sheet with Open, Set/Clear default, Pin/Unpin and Delete; normal tap still selects the tab. On phones M61 moved library/shelf selection into the Filters sheet (`Manage` per library/shelf opening the same manage sheet with refresh override; tap the selected chip again to clear). Verified by model tests, server tests and Phase 4 emulator QA.
- **P3.3 implemented on phone/fold:** selection mode toggle, select page, invert page, bulk mark read/unread, add to library/shelf, delete with confirm/undo-ready notices; mobile bulk bar visible; selection haptics respect setting.
- **P3.4 implemented:** chapter search/filter/sort, volume/scanlator parsing/display, gap detection notice, bookmark indicator/filter, multi-select and sequential batch mark read/unread, mark-previous, download action. Server migration 22 and chapter API/descriptor schema now persist `scanlator` (JSON `scanlator_path`, HTML `scanlator_selector/attr`, source import); 1000-row chapter-list virtualization remains unverified.
- **P3.5 implemented:** personal work status (five-state), 0–10 score, notes, tags reusing taxonomy, `GET/PATCH /api/v1/works/{id}/personal`, `?tag=` filter; rich work metadata editing (artist, publication status, language, original language, content rating, external links, alt titles, genres, series name and series position with existing-series autocomplete) server + shared UI; source descriptor metadata mapping for artist/status/genres.
- **P3.6 implemented:** reading history API (auth, pagination, search, delete-one, clear-all), progress hooks, dedupe; shared History screen grouped by date, search, load-more, resume/open/remove, clear confirm, top-level nav/rail/More/palette/Home discoverability, offline-friendly.
- **P3.7 implemented:** deduped updates feed and read state (`GET/PATCH /api/v1/updates`, `POST /api/v1/updates/read-all`), source chapter imports record updates; shared Updates screen with unread/kind/source/downloaded filters, mark read/unread/all, refresh sources, badges, top-level nav entries. **M72 redesign:** Mihon-style flat date-grouped feed in `ui_updates.blood` with top-bar filter/calendar/refresh icon actions, "Library last updated: … ago", collapsible filter/upcoming panels, cover thumbnails via the shared cover slot pipeline, title + chapter line with unread dot, dimmed read rows, subtle mark read/unread check icon and circular per-row download/progress/pause/retry actions; Updates API carries cover/chapter metadata and `last_updated_at`/`now_ms`; direct Updates row downloads queue through `offline_queue_update_entry`.
- **P3.8 implemented:** Options refresh interval/smart-skip/Wi-Fi-only/notification/quiet-hour/upcoming settings validated and persisted; scheduler uses effective settings with `last_checked_at`/`last_error` per work link, deduped jobs and retry backoff; upcoming endpoint/cadence estimates; Android notification channel/bridge with private visibility, quiet hours, baseline guards and tap routing. Per-work and per-library refresh overrides persist via `PUT /api/v1/works/{id}/refresh-override` and `PUT /api/v1/libraries/{id}/refresh-override` (work override > smallest containing-library override > global; exposed in Work Detail and the library manage sheet and reflected in scheduler/JobScheduler cadence). Android registers a persisted 15-minute JobScheduler periodic job (`RefreshJobService`, id 4204, network constraint with `ACCESS_NETWORK_STATE`) that decrypts the stored token via AndroidKeyStore, fetches `/api/v1/options`, honors interval/smart-skip/Wi-Fi-only/quiet hours/override cadence, runs `/api/v1/sources/refresh-chapters` + `/api/v1/updates?unread=1`, records `last_refresh_ms`/`last_error` and posts a private new-chapter notification. `RedspineActivity.onNewIntent` plus distinct PendingIntent request codes route notification taps to `work/<id>` or Downloads & storage (`storage`), verified on the emulator from a background JobScheduler notification (`04b-notification-work.png`).

**Phase 4 — implemented (partial where noted):**
- **P4.1 implemented (dark-only by design):** Options hub reorganized into Account/server & updates, Reader & library, Downloads & storage, Privacy & security, Sources & plugins, Metadata & requests, Updates & notifications, Backup/export/diagnostics, External tracking, Accessibility & language; search index jumps to every section; persisted prefs include haptics, reduce motion, system font scale toggle, pull-to-refresh, locale, lock/secure screen and shared reader prefs; reset defaults. App chrome remains Obsidian & Crimson dark-only intentionally; reader themes stay selectable per book.
- **P4.2 implemented:** Phone More sheet + Home tiles expose History/Updates with unread badges; desktop sidebar/fold rail/palette entries; tab reselect refreshes/scrolls to top; Android pull-to-refresh on refreshable screens with setting toggle; haptic feedback for selection/delete/confirm/completion/error respecting setting; reduced-motion preference wired to UI engine; explicit Refresh buttons remain. Phone layouts keep labels readable at 390 px: Updates header/filters/kind/source grids split into 2–3 columns, the compact library filter sheet uses 2-column Status/More sorts chip grids, and Work Detail phone chapter controls/bulk actions use 2-column grids. Predictive Back is enabled (`android:enableOnBackInvokedCallback="true"`) with an API 33+ `OnBackInvokedCallback` routing into the shared Back handler; emulator QA verifies Back closes Options → hub without exiting. Launcher shortcuts (`Continue`, `Search`, `Downloads`, `Updates`) are packaged as static shortcuts with deep-link routing (M51).
- **P4.3 implemented for AniList (fixture emulator verified):** generic tracker schema (migration 21), encrypted token storage (libsodium secretbox), OAuth authorize/callback/token exchange (fixture + live HTTPS path), per-work link/search/update/unlink with conflict warning/local-state comparison, outbound queue with exponential backoff/retry, server auto-progress on chapter finish, client auto-sync/drafts, tracked Library filter, Work Detail tracking sheet opened from the three-dot menu (hidden unless enabled in External tracking Settings; legacy connected AniList accounts auto-enable), Options External tracking connection/sync UI, `redspine://` OAuth deep link. Emulator QA verified Connect AniList → callback deep link → encrypted token storage (74/48-byte sealed token/nonce) → search/link (`remote_id=1001`) → status update → chapter-finish auto-push to progress 1 on the fixture server. Live AniList OAuth/device QA remains to be run with real credentials.
- **P4.4 implemented:** `/api/v1/backup/status` sanitized sizes/commands/notes; Options export JSON/CSV with Android save/share chooser and Web download, inline errors, backup status/restore CLI guidance, diagnostics report with secret redaction + Android copy/share; backup restore/GC 26-check script and UI guidance.
- **P4.5 implemented (emulator verified, remaining external caveats):** incognito skips progress/history/save paths; Android FLAG_SECURE secure-screen toggle, SHA-256 PIN app lock with delay + device credential fallback, notification private visibility, OAuth redspine deep link, share-target ACTION_SEND for EPUB/PDF/CBZ/images into the upload/import pipeline with confirmation screen, redspine work/updates/history/imports deep links; IRC TLS remains opt-in/off default; Android signing/update behavior untouched. Emulator QA (`phase4_runtime_test.py`) verified deep links (updates/history/imports/work), launcher shortcut targets (Search, Downloads + packaged Continue/Updates XML), share-target EPUB upload staging (`needs_review`), SHA-256 PIN hash + delay + wrong/correct PIN unlock dialog, FLAG_SECURE black screenshots (0.27% status-bar pixels) and private new-chapter notifications. Static launcher shortcuts (Continue, Search, Downloads, Updates) are now packaged and routed (M51); External DocumentsProvider share URI grant and device-credential fallback QA remain.
- **P4.6 partial (secondary copy, virtual accessibility tree and hardware matrix improved in M53; M54 soak + reader polish):** localization table now covers English, Spanish and Arabic with system-locale inherit, locale switching, RTL detection and date/state labels; M53 translated the Downloads & storage panel, filter panel/status+sort chips/active-filter banner and Work Detail topbar/actions/personal/tracker panels, and added Arabic/Spanish overflow checks and screenshots. Android implements a real view accessibility bridge: shared UI semantic nodes are packed by `blood_ui_a11y_update` in the NDK host and exposed through `RedspineActivity.RpA11yNodeProvider` (`AccessibilityNodeProvider`, roles/bounds/checked/enabled/click/focus actions, touch-exploration hover), routing `rpNativeA11yAction` back through `BLOOD_ANDROID_EV_A11Y_ACTION`; QA verifies `uiautomator dump` renders shared navigation/buttons and 44pt targets. Hardware matrix QA checks portrait (411x914), landscape rotation (914x411), fold width (686x914), tablet/desktop width (1067x914), display reset, process-death relaunch and crash-free logcat. M54 integrated the 30-minute soak into the live-server QA fixture and completed **167 cycles / 1808s** with stable PID, crash-free logcat, and PSS plateauing at **121.7 MB peak** (100.7 MB startup -> 117-122 MB steady state). M55 moved the Work Detail personal/tracking panels into three-dot overlay sheets and added the persisted External tracking Settings toggle; new labels remain English pending the deferred translation pass. M56 ran Gemini Helium / Antigravity visual review across phone/unfolded/desktop main views and fixed selected-cover/badge occlusion, unfolded Work Detail layout, Work Detail actions/Read CTA parity, fold-rail active state, danger styling and format/page/plural/copy polish; Web reader HUD/fit-height, desktop max-width and filter/Activity consolidation remain deferred follow-ups. M57 raised source add-to-library body cap to 1 MiB for large series chapter lists and made delete actions/confirm copy/notices follow media kind. M58 switched source add to metadata-only followed by an automatic chapter-sync request, and fixed post-delete Android library refresh (optimistic removal + forced Works/Overview refresh). M59 decluttered the external-source Work Detail with a compact cover header, single page without redundant tabs, collapsible synopsis, compact shelves row, lean chapter rows with icon-only download/read actions, Chapter options sheet for sort/filter/search/select/download/refresh override and a sticky next-chapter CTA. M61 simplified the phone Library top (header Filters pill, search-only toolbar, single media strip; library/shelf selection + Manage moved into the Filters sheet) and added Home Quick access tiles for Books, Light Novels, Manga and Webtoons. M62 removed the Home Quick access section again (Home leads with Continue reading), enlarged the Work Detail chapter download/read icons with clearer stroke geometry and a trash affordance for downloaded chapters, and made Explore author/series/genre taps open a clean Library filtered to that author/series/genre (clearing conflicting filters and refreshing works). Translations and app-wide widget font scaling are explicitly deferred; full manual TalkBack audit/focus-order sign-off and remaining untranslated secondary copy remain tracked before v1.
- **Post-Phase-4 milestones (M63–M68, 2027-01-01):** Blood **v0.0.29** with community `blood-webp`/`blood-exif`/`whatwg-url`, native `redspine-backup` CLI, Blood Android background jobs and typed client wire decoders (M63–M64); upstream Web host restored (M65); native/fast test lanes and CI gates (M66); Hitomi parity/crop fixes (M67); M68 image pipeline (8-worker server image lane, pooled TLS keep-alive/retry, 256 px Android source-browse covers without rank-0 lock, 1536/2048 px reader slots with rank-0 exclusive scheduling only for `max_dim > 256` pages). Plugin roster is now 8 validated opt-in built-in templates. M69–M70 upgraded Blood to v0.0.30 and replaced vendored `blood_html` + hand-rolled JS cache/entity decoders with first-party `pkg/html`/`pkg/cache`; server now **95/95**.
- **M76 interface review pass:** phone/desktop sweep fixed wrapped storage/help/backup command text, diagnostics report newlines and clipped report height; see [M76](../measurements/M76-interface-review-pass.md).
- **M75 newest-first chapters:** chapter lists default to newest-first ordering (including on work open and control reset) with the Oldest first manual toggle retained. See [M75](../measurements/M75-newest-first-chapters.md).
- **M74 chapter auto-read & page progress:** reaching the last page/spread/vertical bottom/appended-next-chapter auto-marks the chapter read immediately (local chapter list + persisted progress), server normalizes last-page reading progress to finished, reading chapters show an accent dot and `Page: N` subline (read chapters dim), and opening an unfinished chapter resumes the saved page while finished chapters reopen from page 1. See [M74](../measurements/M74-chapter-auto-read-page-progress.md).
- **M73 visual cleanup:** Work Detail author and series lines are clickable links (filtered Library views) across hero/fold/overview layouts; descriptions fill card width; genre/source-tag chips and reader nav buttons center text; settings switches hide their accessibility-label text to prevent toggle overlap; Library card titles reserve the actions button, clamp to two ellipsis lines and no longer overlap authors/meta. See [M73](../measurements/M73-visual-cleanup.md).
- **Post-Phase-4 UX review pass (M47):** refreshed the vendored Web host JS (`abi.js`/`render.js`/`window.js`) to the Blood v0.0.26 renderer ABI (64ths-point run sizes, strokes/scaleY, WebGPU shape pass) while keeping Redspine's external covers/API bridge and Serif/Sans faces — this fixes the ~4× Web canvas typography/clipping regression from the v0.0.26 upgrade; restored small text overhang tolerance; compact phone filter/chapter/Updates grids fixed clipped chip labels; added Spanish Home/Updates copy. Verified with Firefox real smoke screenshots, Phase 4 emulator 31/31 and full offline gate. See [M47](../measurements/M47-ux-review-pass.md).

## Ordering rule

**Do the app/reader experience first; leave the plugin/source ecosystem for last.** The three descriptors that existed at the 2026-12-29 baseline (`asura-scans`, `novgo-net`, `gutendex-books`; today 8 validated opt-in built-in templates exist, including tier-2 JS `hitomi-la` **v1.3.0**) plus CBZ/EPUB/PDF fixtures were enough to build and verify everything in Phases 1–4. Specific plugin ports are owned by the user after they are happy with the app; Phase 5 defines the source/plugin platform and handoff gates so plugin work is not blocked by — or blocking — app polish.

## Where Redspine is already ahead (do not regress)

- **Server-owned library of record + real multi-device sync:** HLC ops log, snapshots/compaction/epoch rotation, paired devices, offline outbox, conflict-safe annotations/state.
- **Unified books + manga + webtoons + light novels** in one catalog: editions/copies, physical ownership/lending, shelves/libraries, metadata claims/locks, Duplicate Center + merge, genre/tag admin, Calibre import, watched inbox, acquisition, reading stats/streaks.
- **Safer source model:** declared JSON/HTML descriptors plus confined tier-2 PsychoScript JS (`caps: []`, per-run budgets, scoped host allowlists), strict host allowlists, server-side SSRF checks, no arbitrary/APK plugin execution.
- **Responsive shell:** phone tabs, fold rail, desktop sidebar/table/inspector, command palette, 44pt targets.
- **Native EPUB/PDF reader:** themes, typography, TOC/search, synced highlights/notes/bookmarks, illustration zoom lightbox.
- **Manga vertical scroll engine:** async 4-worker queue, current-first rank/cancel, 8-ahead/4-behind prefetch, matching 13-page render band, AOSP `OverScroller` spline fling + historical touch velocity, paint-only uploads, tall-strip tiling, 160 MiB image budget, 1536 px decode (2048 px zoomed active page), 256 px Android source-browse covers without rank-0 lock, and the M68 8-worker server image proxy with pooled TLS keep-alive.
- **In-app Android APK update flow** and server-side Landlock/backup/export tooling.

## Priority overview

| Phase | Theme | Why now |
|---|---|---|
| **Phase 1** | Reader state, persistence, paged interaction, zoom/pan, comfort, resilience | Every-session friction; fixes broken resume/chapter semantics first, then makes manga/LN reading feel complete. |
| **Phase 2** | Offline chapters, client disk cache, offline catalog mirror | Largest real-world mobile gap after reader correctness; also unlocks reading on trains/planes/weak networks. |
| **Phase 3** | Library resources, chapter tooling, metadata, history/updates | Makes the library actually manageable at scale and exposes new chapters automatically. |
| **Phase 4** | Settings/search, platform polish, trackers, backup UI, privacy, accessibility/localization | Rounds out the app around the core reader/library before adding source breadth. |
| **Phase 5** | **Plugin/source ecosystem (LAST)** | Repository/index, source management, global search/migration, login/WebView decision, specific plugin ports. |

---

## Phase 1 — Reader state, continuity and core reading UX

### P1.1 Persistent per-chapter progress, resume and sync — `[DONE]`
**Problem:** Opening any chapter resets to page 0; progress is written once near open (often with `page_total=0`) and at explicit finish; closing writes nothing. Auto-appended chapters inflate the global page count, and session duration/history is not captured from reading.

**Requirements to complete**
- Store/restore chapter-local page index and scroll offset separately from the combined appended-page index; keep global render index only for drawing.
- On open, load saved progress for the specific chapter/asset/source chapter and restore the page/scroll position before first paint (show a brief restoring state or jump on layout without flash).
- Save page changes with a short debounce (target 1–2 s), and flush immediately on leaving the reader, app background/pause, chapter switch, and screen hide.
- Include accurate `page_index`, local `page_total`, `scroll_y` (real pixel/dp offset, not always 0), and progression in the progress body; never send `page_total=0` as a completed progress write.
- Mark a chapter `finished` only when its true last page is reached or the user explicitly marks it finished; do not mark unfinished chapters reading/complete from mere open.
- Record reading session duration where available for history/stats (start/resume/pause semantics; avoid double counting on rotation/reopen).
- Work offline through the existing outbox; replay/merge on reconnect; keep multi-device LWW/conflict behavior.
- Do not force portrait/paged/zoom state into progress unless intentionally stored as reader preference (P1.3).
- **Acceptance:** Model tests for restore, debounce payload, flush-on-close/background, local vs combined indices, chapter completion and offline replay. Device test: read to page 7 → background/force-stop/reopen resumes there; server reading JSON shows page 7 and correct total; two adjacent chapters keep independent progress; rotation mid-read preserves position.

### P1.2 Chapter append, boundaries and Next/Prev semantics — `[DONE]`
**Problem:** Next chapter is eagerly fetched/appended at chapter open; one page counter spans all appended pages; “Next” can mark every appended span finished and skip ahead; boundaries are just text headings and disappear in paged mode.

**Requirements to complete**
- Do not prefetch/append the next chapter at open. Start loading the next chapter only within the last ~5 pages (or near the end card), with a visible loading/error/retry state.
- Model appended spans as distinct chapters: current span index, local page/counter, chapter title/status and total are per span; only the current chapter receives progress.
- HUD Prev/Next navigates/loads chapters without marking anything finished; a separate explicit finish action exists where intended. Reaching the end of a chapter can mark it finished once, never unrelated spans.
- Render a real chapter boundary/end transition: chapter title/number, loading/error/retry, optional prev/next controls, clear “next chapter” continuation in vertical mode; paged mode shows a transition page rather than silently flowing into next chapter.
- Respect source/CBZ chapter availability; show a missing-chapter warning when local chapter numbering has gaps (depends on P3.4 data).
- Auto-append can remain seamless in vertical mode when it works, but never expands the visible page counter of the current chapter or hides chapter identity.
- **Acceptance:** Tests for append threshold, one-time completion, per-span counter, Next/Prev without completion, paged boundary. Device: read Ch.1 to end → boundary card with title and loading/error; scroll into Ch.2 → counter restarts; HUD Next does not mark Ch.1/Ch.2 finished; closing after Ch.1 shows only Ch.1 complete at 100%.

### P1.3 Persisted reader preferences + wire existing Options to shared reader — `[DONE]`
**Problem:** Manga mode/zoom and online LN theme/zoom are in-memory and reset; Options “Redspine Reader” prefs explicitly apply only to the native EPUB/PDF reader; no per-series overrides; online LN fonts/colors are hardcoded.

**Requirements to complete**
- Create a persisted shared-reader prefs model (app-level defaults + per-work/per-series override where useful), stored locally and included in sync/backup where appropriate. Keep native EPUB/PDF prefs compatible.
- Manga/chapter prefs: default reading mode (vertical/webtoon, paged RTL/LTR, spread), reading direction, double-tap zoom on/off, zoom target/limits, keep screen awake, theme/background, fullscreen/cutout preference, tap-zone scheme (after P1.6), auto-scroll off/interval, progress indicator visibility, fit/crop mode (P1.5/P1.6).
- Online LN text prefs: font family/size, line height, paragraph/letter spacing, margin/width, alignment (left/center/right/justify), theme/colors/custom background-ink, 1/2-column only where supported; apply the existing Options font/theme/spacing/custom values to shared online text chapters immediately and after restart.
- Theme set at least: Obsidian, OLED, Paper, Warm/Sepia, and preserve native readability; remove zoom-as-font-size for text (use real font size) while keeping manga zoom separate.
- In-reader changes apply live, persist immediately, and survive process death/restart; reset-to-default action per scope.
- Do not show irrelevant controls (e.g., manga fit mode in LN, LN font controls in manga).
- **Acceptance:** Model/prefs round-trip tests; option change → shared reader reflects without restart; per-work override does not leak to another series; kill/relaunch keeps values. Device check for both a CBZ chapter and an online LN source chapter.

### P1.4 Real paged manga modes + dual-page/foldable semantics — `[DONE]`
**Problem:** Current RTL/LTR/spread render a centered column with Prev/Next buttons; no swipe/fling/snap, no RTL order, no real page turns, spreads pair arbitrary pages.

**Requirements to complete**
- Build a true horizontal paged reader inside the shared scene: swipe/drag + fling with page snap, animated or instant page change (respect reduce motion), edge resistance, tap left/right zones (respect RTL/LTR mapping), Prev/Next buttons can remain accessible fallback but must not be the primary interaction.
- Correct RTL page order and direction; LTR reverse; mode changes preserve the current logical page.
- Keyboard/hardware keys: arrows, PageUp/PageDown, space optional; volume keys configurable later in P1.6 but hook input layer now.
- Spread mode: only pair pages when wide/landscape/foldable (or explicit Always); handle cover/odd count, RTL pairing order, wide-page split/rotate-to-fit if enabled, and page-height fit; on phone portrait default to single page unless user forces spread.
- Chapter boundary appears as a transition page in paged mode; next chapter loads at the boundary without mixing counters.
- Orientation/fold changes keep logical page; mode switch vertical↔paged preserves current span/local page (or documented closest scroll position).
- **Acceptance:** LTR/RTL swipe forward/back match direction; tap zones/keys work; accidental drag does not turn page; spreads only pair where useful; transition page loads next chapter; rotation/fold preserves page; model tests for order/pairing/step bounds.

### P1.5 Zoom, pan and image quality rework — `[DONE]`
**Problem:** Horizontal pan is capped to ±25% viewport; no vertical pan or one-finger pan while zoomed; paged mode ignores zoom; limits disagree across layers (50–300/100–250); zoomed pages stay at 1536px decode and get soft.

**Requirements to complete**
- Unified zoom model: min fit/50–100% behavior, max at least 300% (500% optional), zoom-step/button semantics, double-tap target preference; same state across native bridge, Java activity, Blood model and scene.
- One-finger pan while zoomed in both axes, reaching every image edge with overscroll clamp; pinch focal point anchored under fingers; zoom returns cleanly to fit without jumping.
- Double-tap at a point zooms around that point (not always center); second double-tap resets to fit; accidental scroll/tap gating preserved; add setting to disable double-tap zoom.
- Paged mode supports pinch/pan/double-tap with page-turn gesture disambiguation (pan at edge/navigate-to-pan policy); spread pages share or pan as a spread consistently.
- Quality while zooming: re-decode/tile at higher resolution when zoom exceeds what 1536px supports (cap by memory budget/tile strategy); prevent excessive memory; keep normal 100% path fast.
- Preserve current scroll/zoom anchors across rotate/fold/resize; clamp pan after bounds change; no blank spacer frames.
- **Acceptance:** Device test at 100/175/300% on all four corners reaches edges; text sharp enough at 250%+; pinch focal stable; paged pan works; rotation/fold preserves view; no black/blank regression from earlier fixes. Model/host unit checks for clamping/mapping and re-decode thresholds.

### P1.6 Reader chrome, navigation, comfort and page actions — `[PARTIAL]`
**Problem:** HUD is sparse; no tap-zone layouts, volume/key navigation, auto-scroll, page slider/jump, chapter list/drawer, chapter bookmark, long-press page actions, or comfort controls (keep awake, brightness/color filter/theme). Always-on progress bar is visually loud.

**Requirements to complete**
- In-reader top/bottom chrome: back, title/current chapter, chapter list/drawer or jump, page slider/drag + current/total, prev/next chapter, mode selector, settings sheet; compact overflows for phone; optional hide-able progress/counter pill.
- Tap zones with configurable layouts (default, left/right, edge, disable, invert horizontal/vertical) and one-time navigation hint overlay; tap-zone taps work with LN text (scroll/page) and manga.
- Hardware/keyboard: volume keys scroll/turn (invert option), arrow keys/PageUp/PageDown, Enter/Menu for chrome, optional chapter Next/Prev shortcuts; back closes overlays before leaving reader.
- Auto-scroll setting with interval/speed for vertical/webtoon and LN; pauses on touch/pinch/settings; respects screen-off/reduced motion.
- Long-press page actions: save image, share, copy/open source link, set as cover (where server supports); chapter bookmark toggle synced and shown in chapter list; top-bar share/open in browser for source work.
- Comfort/display: keep screen awake while reading, brightness dim overlay (not system permission), grayscale/invert/color-filter modes if feasible in renderer/filter path, theme/background choice, fullscreen/cutout modes, flash on page change optional.
- Page/chapter bookmark and actions have accessible labels and confirmation/notice feedback.
- **Acceptance:** Device tests for tap layouts/hints, volume/key navigation, auto-scroll pause, slider jump, long-press actions, bookmark persistence, keep-awake via power timeout, brightness/color filter screenshots, Back overlay order; model tests for navigation/settings state.

### P1.7 Page loading resilience and prefetch policy — `[DONE]`
**Problem:** Failed image uploads leave a blank placeholder forever while the key stays in `client_cover_tried`; no per-page spinner/error/retry; prefetch 8/4 runs on cellular without control; revisits depend on server/network.

**Requirements to complete**
- Per-page load state in reader model/scene: loading indicator/placeholder with page number, error state with Retry action, and successful state; clear `tried` keys on failure/retry and allow manual retry to re-enqueue immediately (with bounded automatic retry/backoff if desired).
- Track failures from native queue back into Blood (error result or status API) without discarding the slot; distinguish offline/server error from decode/image error where possible.
- Per-chapter initial load skeleton and error/retry; unload stale/cancelled page jobs cleanly.
- Prefetch policy setting: Wi-Fi-only ahead prefetch default-on (Mihon-like) or selectable; on metered/cellular limit ahead window (e.g. next 3–4) and expose status/notice when limited; current + next still load; manual Retry/force works.
- Maintain 8/4 prefetch and current-first priority on Wi-Fi/unmetered; don't regress scroll performance or memory cap.
- **Acceptance:** Mock network failure on page 5 shows Retry and recovers on tap; leaving/returning retries; offline mode gives clear error not silent blank; metered-network test loads only limited ahead; logs/no duplicate enqueues; tests for tried-key cleanup and error state transitions.

### P1.8 Reader accessibility, system text scale and fold/orientation anchors — `[PARTIAL]`
**Problem:** Fixed pt typography; progress/counter not labeled; cutout hard-coded; vertical scroll position not re-anchored on width/fold changes; TalkBack/hardware QA still open.

**Requirements to complete**
- Respect system font scale (at least app UI and reader text; clamp gracefully for huge scales); no clipped chrome buttons/labels at 200%.
- Semantic labels/roles for reader controls, progress bar/counter, page images, LN paragraphs; live announcements for page/chapter changes where appropriate; focus order sensible; 44pt touch targets.
- Cutout/edge modes (shortEdges/shift/ignore as feasible) with safe area for chrome; keep content clear of cutout.
- Preserve logical page and visual anchor across orientation/width/fold resize (not only zoom changes); no jump to empty spacer.
- Reduced-motion behavior verified for page transitions/springs/overlays; contrast check snapshot tokens.
- Device checklist (phone + fold/tablet emulator): TalkBack walk of reader/library/options, 200% font, rotate/fold mid-read, cutout, contrast.
- **Acceptance:** documented TalkBack checklist and screenshots; automated/model checks for anchor math and font-scale clamping where possible.

---

## Phase 2 — Offline & resilience

### P2.1 Offline chapter downloads v1 (manga CBZ/source + online LN) — `[DONE]`

**Implemented (M52):** background JobScheduler offline page transfer after process kill (real CBZ asset verified on emulator with pid-killed process, page byte sizes and relaunch manifest), plus persisted source `remote_series_id` and proxied source page downloads. Optional auto-download-ahead/remove-after-read preferences remain future polish.
**Problem:** Online source chapters and manga/source images require live server/network; no per-chapter download, queue, offline open, storage usage, or removal. Native EPUB/PDF offline is the only offline reading path.

**Requirements to complete**
- Storage format under app-private storage (or server blobs when appropriate) with a manifest per downloaded chapter: source/work/chapter ids, page list/order, dimensions/aspect, local file references or text paragraphs, version/date, size; atomic temp-file write + rename; partial files cleaned on cancel/failure.
- Download actions in Work Detail chapter rows and reader (current/next unread/selected where applicable): single chapter first, then multi-select/all unread; queue with pending/downloading/complete/error/paused states; progress; cancel, retry, pause/resume; bounded concurrency; duplicate/downloaded detection; Wi-Fi-only option; delete download(s); storage usage + clear-all with confirm.
- Offline reader path: opening a downloaded chapter bypasses server/network for pages/text; images loaded from local stores; progress sync still queues offline and uploads later; non-downloaded chapter gives clear offline error with Retry (and link to download when online).
- Downloaded badge/filter/indicator on chapter rows and library (and chapter list filter P3.4); auto-download-ahead setting (optional number) and remove-after-read option (off by default) may follow after manual download works.
- Android background/foreground execution/lifecycle-safe queue; prevent leaks; keep pending state across app kill/restart; optional notification/progress later (can coordinate with P3.8/P4.2).
- **Acceptance:** Device airplane-mode test: downloaded chapter opens/scrolls/reaches end; non-downloaded shows offline error; cancel mid-download leaves no partial; kill/relaunch preserves downloads/queue; storage readout matches files; deletion frees space; model/core tests for manifest/queue/offline path; server/client progress outbox sync after reconnect.

### P2.2 Client-side disk cache / TTL for viewed pages and API data — `[DONE]`
**Problem:** Native queue has only a small in-memory strip cache; revisiting pages after the 25-slot window re-downloads; server page images/cache TTL behavior isn't mirrored client-side; books/management fail offline.

**Requirements to complete**
- Bounded on-device LRU disk cache for reader page images (and optionally decoded source assets) keyed by URL/key + crop/dimensions, respecting server ETag/Cache-Control/max-age when present; default TTL setting/clear-cache action; size budget with eviction (prefer current/nearby pages, never evict active/in-flight).
- File format can reuse encoded response bytes (fast re-decode) or decoded-safe cache; avoid blocking UI; atomic writes; corruption detection/fallback to fetch.
- Source/API read cache where safe (catalog/work/chapter metadata snapshots) with clear invalidation after mutations/sync; avoid serving stale auth/secret data.
- Clear cache UI with size breakdown; preserve downloaded chapters separately; low-storage behavior.
- **Acceptance:** Read pages, leave window, return offline/reopen → cached pages load; cache size stays under cap and LRU evicts; corrupt entry refetches; clear cache frees files; tests for key/TTL/eviction; no extra scroll stutter.

### P2.3 Offline catalog mirror for Library/Work Detail — `[DONE]`
**Problem:** Management/library screens are online-only; without server/VPN, browsing own library fails even though reading progress/outbox handles offline.

**Requirements to complete**
- Server snapshot/cursor endpoint or stored local mirror (SQLite/file) containing read-only catalog: works, covers/thumbnails, libraries/shelves, media kind, progress/unread counts, chapters list for downloaded/opened works, source/work metadata needed for navigation.
- Sync on login/reconnect/app foreground and after mutations; conflict-safe refresh; bounded size; clear offline banner/staleness timestamp.
- Offline browsing: Home/Library/Work Detail/Reading tab read from mirror; new mutations/reads queued via outbox where valid (progress, marks, shelf changes with clear queued state); actions requiring network show explicit offline error instead of crashing/spinner.
- Downloaded chapters accessible from mirror without network; covers cached locally.
- **Acceptance:** Server stopped/airplane mode: open app, browse Library, open Work Detail, open downloaded chapter, see queued progress; reconnect syncs; stale mirror refresh; tests for mirror merge/clear.

### P2.4 Storage management & download/cache visibility — `[DONE]`
**Requirements to complete**
- Options/Storage screen showing server status, device download/cache usage by category, clear cache, delete downloads/range, free-space warning; platform storage folder info where relevant.
- Links to P2.1/P2.2 actions; confirm-danger for bulk delete; safe fallback when disk full.
- **Acceptance:** usage totals match real files; clearing cache doesn't delete downloaded chapters; disk-full simulation shows error not corruption.

---

## Phase 3 — Library, chapters, metadata, history and updates

### P3.1 Library filters, sorting, search and persisted views — `[DONE]`
**Problem:** Only 4 sorts (Recent/Title/Author/Rating) with one direction; filters lack unread/reading/finished/downloaded/started/has-chapters/source/language and field search; per-shelf sort/display not persisted; no density/layout tuning.

**Requirements to complete**
- Add filters with active-chip/summary counts and Clear all: unread, reading, finished, started, downloaded (after P2.1), bookmarked/has-chapters, files/local/source/physical, media kind, library/shelf, author/series/genre, rating threshold, language (when data exists), source (when multiple).
- Sort modes: Recent/Last read, Last updated, Date added, Title, Author, Rating, Unread count/total chapters, Chapter count, Latest chapter, Random; asc/desc toggle where meaningful; apply consistently on server/query where paging requires it or client at minimum with documented paging behavior.
- Search fields: keep plain search plus lightweight tokens/prefixed field search (e.g. `author:`, `series:`, `genre:`, `source:`, `lang:`, `unread:`, `downloaded:`); show active interpretation and clear; no heavy query language required in v1.
- Persist sort/filter/layout per library/shelf (with sensible global default); reset-to-default; filter state survives reload and device sync if feasible.
- Grid/List/Table coverage on phone/fold/desktop; density/columns/cover size controls on phones/tablets; no clipped 44pt controls; skeleton/empty/zero-result states.
- **Acceptance:** Model tests for every filter/sort/direction/query token and persistence; fixture library tests 0/1/combined filters; phone/fold/desktop screenshots; refresh/reconnect preserves filters; large catalog paging consistent.

### P3.2 Library tabs, pinned favorites and category behavior — `[DONE]`
**Problem:** Server libraries/shelves exist, but Library has no top category tab row, no per-shelf pin/default/reorder, no dedicated work favorite pin, and source pinning belongs with P5.

**Requirements to complete**
- Library top tabs/segmented row for user libraries/shelves (configurable/hideable), counts, selected state, quick create/manage; default library for new additions; reorder/pin tabs; persist selection.
- Favorite/pin work support (local/server field) shown on card and filterable/pinnable; source pinning deferred to P5.
- Per-tab persisted sort/filter/display (from P3.1), quick filter sheet entry, and long-press manage menu.
- Keep phone layout compact (scrollable tabs, 44pt); fold/desktop sidebar integration remains.
- **Acceptance:** Creating/pinning/reordering tabs persists after restart/sync; counts match server; default library honored on add-to-library/import; device layout checks.

### P3.3 Touch/Android bulk selection and actions — `[DONE]`
**Problem:** Selection/bulk bar only renders in desktop Web; mobile cannot batch organize works.

**Requirements to complete**
- Long-press on card/list enters selection with subtle haptic/scale; tap toggles; shift/range selection where pointer modifiers exist; Select all/invert/clear; Back exits selection; normal navigation disabled while selecting.
- Bulk actions: mark read/unread (chapter/work semantics defined), add/remove library/shelves, delete with confirmation, queue download for downloaded-capable kinds (P2.1), and placeholder for migrate (P5.3); selection count and unavailable actions clear.
- Undo notice where safe (shelf/add changes); consistent with desktop table; server requests batched/queued; optimistic state reconciles on response.
- **Acceptance:** Emulator phone/fold: long-press/range/select all/invert counts correct; bulk add to multiple shelves/libraries updates facets; delete only selected and confirm; Back exits selection; model tests for selection transitions/rollback.

### P3.4 Chapter workflow v2 — `[DONE]`
**Problem:** Work Detail chapter list only Newest/Oldest and per-row toggle; no filters, jump/search, batch/mark-previous, gap detection, scanlator/volume display, bookmarks, or dedicated Chapters tab; server `volume_number` exists but client drops it.

**Requirements to complete**
- Dedicated Chapters tab/section on Work Detail (or clearly separated chapter panel) keeping About/Reading/Copies/Metadata useful; chapter rows show number/label, title, date, read/reading state, downloaded state (P2.1), bookmark flag, volume/scanlator when available; retain manual add/edit/delete.
- Sort: source/default, chapter number asc/desc, upload/added date asc/desc, title; persisted per work. Filters: all/unread/read/reading, downloaded, bookmarked; search/jump-to-chapter for long lists.
- Selection/batch: mark read/unread, mark previous read/unread (reversible), reset progress, bookmark/unbookmark, download/delete (when P2.1); single-row toggle remains. Optimistic updates + rollback; unread pill/library counts/next-unread CTA reconcile.
- Parse/persist/display server `volume_number` (group headings/collapse optional) and scanlator/group field if descriptor/server supplies it; filter/exclude scanlators when present.
- Missing-chapter gap detection from numeric sequence; show “N chapters missing between X and Y” row/notice; duplicate chapter numbers flagged/tolerated; chapter source date if available.
- Chapter bookmarks store/sync via server/sync model; visible in filters and reader.
- **Acceptance:** Fixture chapters 1,2,5 shows gap; mark 3 read updates badges/next-unread/pill/stats; mark previous works; filter/search/jump work on a 1000-row chapter list with virtualization; download/bookmark columns only when data exists; Web/Android tests; no regression to reader handoff/progress.

### P3.5 Editable work metadata, personal status/rating/notes/tags — `[DONE]`
**Problem:** Reading state status/rating/notes and tags exist server-side but are read-only/admin-only; Work Detail cannot edit notes, personal five-state status, rating, tags, artist/source status; source LN works import thin metadata.

**Requirements to complete**
- Editable Work Detail fields: title/subtitle/authors/description (already), plus artist, publication status, language/original language, content rating, external links/alt titles where schema supports; source result import maps summary/status/artist/genres/cover into work fields; preserve metadata claims/locks and show locked/needs-review states.
- Personal reading state UI: status (plan-to-read / reading / on-hold / completed / dropped), score/rating 1–5 or 10 with clear scale, notes (plain/Markdown-safe display), separate from publication status; save/sync via existing reading_state/sync ops; multi-device conflict behavior preserved.
- Per-work tags: add/remove existing/new tags from Work Detail; display chips; tag filter in Library; admin taxonomy panel remains for merge/delete.
- Genre chips editable/pickable and searchable; show on detail/filter; source genres populate library filters.
- **Acceptance:** Edit/save/reopen persists; second device/sync receives fields; locked metadata fields unaffected; notes long text scrolls safely; tag filter returns work; source add imports fields; client tests for parsing/merge/edit payloads; server tests for metadata/reading state.

### P3.6 Reading History screen/API — `[DONE]`
**Problem:** Reading sessions exist for stats but there is no dated history screen or endpoint; only Home continue-reading.

**Requirements to complete**
- Server API/query for history entries from read sessions / chapter progress / evidence: work, chapter, timestamp, duration/coverage where available; pagination/cursor; clear/delete entry/all with auth.
- Shared History screen grouped by day/date, search by title, cover/format/kind badges, chapter progress, resume/continue next chapter action; empty state/clear-all confirm; integrate top-level More/Home discoverability (see P4.2); offline mirror read where possible/queued delete.
- Keep privacy/incognito semantics (P4.5) and avoid duplicate history rows from repeated progress writes.
- **Acceptance:** Read fixture work → one dated entry with correct chapter; resume opens right chapter; delete/clear reflect reload; API pagination/server tests; sync propagation to second device; offline queued progress shows on reconnect.

### P3.7 Updates feed (new chapters) — `[DONE]`
**Problem:** Only manual per-work Sync/Refresh; library cards show unread pill counting all unfinished chapters, not genuinely new chapters; no dated “what changed” feed.

**Requirements to complete**
- Track chapter first-seen/last-checked metadata per work; when refresh/sync finds new chapters, record update entries (work/chapter/date), deduplicated by source/chapter id/number.
- New-chapter badge/count distinct from unfinished/unread semantics where appropriate; card indicator and Updates badge.
- Shared Updates screen grouped by date, filters (unread/new, kind/library/source, downloaded), bulk actions (mark read, queue download when available), resume/open chapter; manual Refresh/Refresh all with progress/error summary; links to work.
- Keep source errors isolated per work (one failure doesn't blank feed); update Work Detail last-checked/error display.
- **Acceptance:** Fixture source adds chapter 12 → Refresh/Sync adds exactly one update row and badge; repeating sync does not duplicate; marking read clears/updates appropriately; offline/server error inline; client/server tests + phone/fold screenshots.

### P3.8 Scheduled refresh, notifications and upcoming (follow-up to P3.7) — `[DONE]`

**Implemented (M50):** global refresh settings + per-work/per-library overrides with effective interval resolution, smart skip/dedupe/backoff and last-checked/error logs; Android JobScheduler background refresh with Keystore token, network/quiet-hour constraints, private notifications and tap-through (`work/<id>`, `updates`, `history`, `storage`); upcoming estimates; Options UI wiring; verified by server 72/72, client model 143/143 and Phase 4 emulator QA 51/51.
**Problem:** New chapters/updates only appear if user remembers to refresh; no background schedule, smart skip, notifications, or release prediction.

**Requirements to complete**
- Per-work/per-library/enabled-source refresh schedule/interval (or global interval + per-work override), smart skip rules (finished/unstarted/with-unread/not-due), last-checked/error log; run via existing server jobs/Landlock worker framework and/or Android WorkManager depending on where source fetching lives; avoid duplicate concurrent refreshes; rate limiting/backoff.
- Android notification channels/permission prompt for new chapters/downloads/errors with user opt-in; deep link notification → work/chapter/Updates; respect quiet hours/battery and no notification spam.
- Optional upcoming calendar/next-update estimate from release cadence/source metadata if data available; clearly label estimated.
- Settings UI with interval, network constraints (Wi-Fi only), smart skip, notification toggles; disable switch.
- **Acceptance:** Server/Android scheduled job fixture adds/unchanged/error cases no duplicates; notification arrives with tap-through on emulator; disable/quiet/network constraints verified; tests for backoff/schedule/last-check.

---

## Phase 4 — App shell, settings, platform polish, tracking, backup, accessibility

### P4.1 Settings hub, search and persisted app preferences — `[DONE]`
**Problem:** Options has only 3 server-oriented sections + Android panel; many app preferences don't exist or are not discoverable/searchable; no reader settings section; Android reader prefs wording confusing.

**Requirements to complete**
- Reorganize shared Options/More into clear sections: Account/Server, Appearance, Reader (manga/LN defaults + per-series note), Library, Downloads/Offline (P2), Sources (P5), Updates/Notifications, Reading Sync/Backup, Storage, Accessibility, Advanced/Diagnostics, About/Updates.
- Settings search index over titles/descriptions; deep-section navigation; sticky headers/groups; live preview for reader settings where practical; revert/reset defaults.
- Persist new app prefs: reduce motion (already partly), haptics on/off, theme choice (keep Obsidian & Crimson as default; add at least Dark/AMOLED and Light/System if approved by design), system font scale toggle, pull-to-refresh setting, language/locale later in P4.6.
- Remove/rename misleading “Applied when the native reader opens” copy as shared reader prefs land; one source of truth.
- **Acceptance:** Search finds every major setting and jumps to it; changed prefs survive restart; reset works; accessibility labels; screenshots phone/fold/desktop.

### P4.2 Navigation, top-level Updates/History, refresh and motion polish — `[DONE]`

**Implemented (M51):** predictive Back enabled with shared-handler routing; launcher shortcuts added with Search/Downloads/Continue routing; existing phone IA, pull-to-refresh, haptics, reduced-motion and compact label grids verified.
**Problem:** Phone nav is Home/Library/Explore/More; Updates and History have no top-level entry; no pull-to-refresh; no haptics; tab reselect actions; desktop/fold IA strong but phone users must dig in More.

**Requirements to complete**
- Decide phone IA: expose Updates and/or History via Home sections/tabs/More with badges; ensure discoverable without overcrowding 4-tab nav; reselect active tab behavior (scroll top/search/resume next/download queue); deep link/navigation back stack sane.
- Pull-to-refresh on Library/Updates/History/Work Detail/Source lists where platform supports; keep explicit Refresh buttons fallback; loading indicators non-blocking.
- Haptics on long-press selection, page-turn/zoom limit optional setting, delete confirmation, download complete/error (respect system/haptic setting); animated tab icons/transitions with reduced-motion alternatives; predictive Back where supported (manifest currently disables; evaluate parity with custom Back handling).
- Skeleton/stale/error notice consistency; offline banner (P2.3) and retry actions.
- **Acceptance:** UX walkthrough phone/fold/desktop; reselect/back behavior correct; pull refresh cancels safely; haptics setting works; reduced-motion verification; no navigation flicker.

### P4.3 External tracker integration (start with one provider) — `[PARTIAL]`
**Problem:** No MAL/AniList/Kitsu/etc. integration; personal status/score lives only locally/server-side.

**Requirements to complete**
- Choose first provider (AniList or MyAnimeList) based on OAuth feasibility/security; server-side token storage encrypted/secret, Android auth/browser or WebView flow with deep-link callback; no client secret in APK.
- Per-work tracker search/match/select entry, status, chapters read, score, start/finish dates, private flag; unlink; conflict/mismatch warning; optional auto-sync after chapter completion/mark read; outbound queue/backoff; never break offline reading if tracker down.
- Library filter/show tracked, tracker status in Work Detail; eventual multi-tracker model additive (start schema generic).
- **Acceptance:** OAuth mock/live test; link/search/update/unlink; progress completion pushes once with retry; token expiry prompts reconnect; device/UI tests; server tests for API payload/queue.

### P4.4 In-app backup, export/import and diagnostics — `[DONE]`
**Problem:** Backup is CLI `scripts/backup.py`, export API exists but no shared UI action, Calibre/inbox imports are disconnected; users cannot back up/export from app.

**Requirements to complete**
- Options “Export catalog/progress” via `/api/v1/export?format=json|csv`: Android save/share chooser, Web download, clear filename/date, error handling; optionally selective sections (catalog, progress, reading state/annotations, sources/settings later).
- Backup status/instructions UI (server path/size/last backup if available) and safe restore flow if supported remotely or via CLI command guidance; never expose arbitrary filesystem paths unsafely. Optional Android local auto-backup later.
- Diagnostics/share report: app version/build, server version/URL status, recent errors, source/config summary (redact tokens); copy/share.
- **Acceptance:** Export file parses and matches fixture works/progress; Android share/save works; expired auth shows inline error; diagnostics redacts secrets; tests for serialization/round-trip and backup instructions.

### P4.5 Privacy, security and platform integrations — `[PARTIAL]`
**Problem:** No incognito, app lock/biometric, secure screen, notification privacy, deep links/share import, or widgets; server security is strong.

**Requirements to complete**
- Incognito reading: skip progress/history/outbox/stats for session; clearly indicated; closing/disable behavior defined; counts unchanged after incognito.
- Optional app lock/PIN/biometric with delay setting; secure-screen (FLAG_SECURE) toggle; hide notification content on lock screen; protect source login/token storage.
- Android deep links/intents: handle source/work/update URLs if applicable, share-target import for EPUB/PDF/CBZ/image, backup import; launcher shortcuts (Continue, Search, Downloads/Updates) if feasible; Web equivalents where sensible.
- Keep IRC TLS opt-in/off-by-default and Android distribution/signing/update behavior untouched unless separately requested.
- **Acceptance:** Incognito test leaves library/progress/history unchanged; lock/biometric emulator test; screenshots blocked with FLAG_SECURE; share-target stages import; deep links open right screen; security review notes.

### P4.6 Accessibility, localization and hardware QA — `[PARTIAL]` (expands existing 15 §4.4)
**Problem:** English-only hardcoded strings; TalkBack/hardware QA open; fixed typography; no reduce-motion/theme/locale breadth; need device soak.

**Requirements to complete**
- String localization infrastructure (resource IDs/key table, no concatenated fragments without placeholders), English extraction + at least one additional locale as proof; locale switch/inherit system; RTL layout/typography support and date/number formats; ensure no layout overflow on long translations.
- TalkBack/accessibility audit across reader, library, chapter list, dialogs, settings, progress bars, image descriptions, live announcements; focus management after navigation/dialog; contrast checks; system font scale up to 200%; switch controls labeled; reduced motion.
- Hardware QA: 30-minute scroll/zoom/download/sync soak; low-memory/trim; rotation/fold; airplane↔online transitions; process death restoration; screenshot matrix phone/fold/tablet/desktop.
- Update AGENTS/measurements with device evidence; keep emulator scripts reproducible.
- **Acceptance:** Screenshot matrix; TalkBack checklist signed off; locale test with overflow screenshots; memory/leak soak pass; crash-free; docs updated.

---

## Phase 5 — Plugin / source ecosystem (DELIBERATELY LAST)

**Rule:** Do not block Phases 1–4 on source breadth or plugin infrastructure. Keep exercising the app with the original three descriptors (`asura-scans`, `novgo-net`, `gutendex-books`; today 8 opt-in built-in templates exist, including tier-2 JS `hitomi-la` **v1.3.0**) and local CBZ/EPUB/PDF fixtures. The user will port specific plugins after the app experience is satisfactory; the platform below makes that work safe and scalable.

### P5.1 Declarative source index/repository + bulk install/update/health — `[TODO]`
**Requirements**
- Validated declarative source-index JSON: id, name, version, media_kind, language(s), nsfl/content warnings, allowed hosts, descriptor URL/embedded descriptor, hash/optional signature, changelog/min_app_version; served from configurable repository URLs or bundled index; no arbitrary JS/APK execution.
- Source catalog UI: install/uninstall/enable/disable, update single/update all with progress, version/update badge, repository add/remove/refresh, missing-on-restore handling, built-in templates.
- Source manager UX: pin/favorite, last-used sorting, language filter/groups, media-kind/content-warning filters, source search, per-source last checked/error/health + retry, diagnostics export.
- Server/plugin validation: host allowlist/SSRF checks, descriptor size/schema/hash limits, version compatibility, atomic install/rollback; client/server builtin template sync check.
- **Acceptance:** Fixture repository with two descriptors installs/updates/uninstalls; one invalid/malicious host rejected; update-all version badges; source list filtered by language; health error visible/retry recovers; tests/offline gate.

### P5.2 Rich source browsing, filters and source settings — `[TODO]`
**Requirements**
- SourceBrowse parity: Popular/Latest/Search, infinite-scroll pagination, grid/list modes, column/density preference, hide-in-library or clear in-library badge, sort/filter preservation, refresh/retry.
- Descriptor filter schema expansion: text, single-select, checkbox-group, excludable checkbox-group, tri-state/switch, multi-text/autocomplete where feasible; per-source filter defaults persisted; filter sheet Reset/Apply/count; URL placeholder expansion server-side.
- Per-source settings (language/display/filter prefs/custom headers? if safe), source-level incognito/hide, last-read chapter marker; login-required sources deferred to P5.4.
- SourceBrowse/detail error handling, timeout/cancel, offline/queue behavior.
- **Acceptance:** Fixture plugin with multiple filter types; filters round-trip URLs and persist; list mode/hide-in-library layout phone/fold; source error inline with Retry; server/client tests.

### P5.3 Global search and source migration assistant — `[TODO]`
**Requirements**
- Global search across enabled/pinned sources with bounded concurrency, timeout/cancel, results grouped by source, per-source error isolation, add-to-library/open preview, dedupe/merge with existing works; server fan-out with rate limiting/allowlists.
- Migration wizard: choose source/work (library count), target sources with data to migrate, chapter-count/date matching, deep/full search option, hide unmatched, Copy vs Migrate, progress/cancel/error reporting; migrate source link/chapter mappings/reading state/library membership safely with rollback/duplicate detection.
- Audit/log migration results; avoid duplicate works via existing duplicate center.
- **Acceptance:** Two fixture sources search with one timing out; global results add work; migration matches chapter counts, preserves progress/shelves, handles unmatched/failures; tests + device flow.

### P5.4 Authenticated sources: login/WebView/cookies/challenge support (security decision) — `[TODO]`
**Requirements**
- First write a threat model/decision record: server-side fetch vs Android WebView login, cookie/storage scoping, header handling, token secrecy, SSRF/redirect restrictions, no arbitrary page JS against internal network, challenge pages (Cloudflare) policy/support or explicit unsupported message.
- If approved: cookie jar/storage for source domain, interactive login WebView or system browser flow, injected source headers, session refresh/logout, diagnostics, Android/Web parity; never weaken server allowlist/SSRF protections; safe fallback when challenge appears.
- **Acceptance:** Mock login source with cookie-required pages works; clearing cookies logs out; forbidden host redirect blocked; security review notes and tests.

### P5.5 Specific plugin ports and plugin quality gate (user-owned) — `[PARTIAL]`
**Shipped so far:** 8 validated opt-in built-in templates (`asura-scans` **v1.4.0**, `flame-comics` **v1.0.0**, `gutendex-books` **v1.0.0**, `hentai2read` **v1.1.0**, `hitomi-la` **v1.3.0** tier-2 JS, `mangadex` **v1.1.0**, `mangakakalot` **v1.2.0**, `novgo-net` **v1.4.0**); remaining source ports and the repository/index quality gate stay open with P5.1.
**Requirements**
- Use `.agents/skills/port-source-plugin/SKILL.md`; prioritize sources after app UX approval; port one source at a time with fixture HTML/JSON snapshots and descriptor validation.
- Plugin quality gate: metadata fields (title/cover/author/artist/status/genres/description), popular/latest/search/pages/chapter list, pagination/filters, error handling/timeouts, host allowlist, NSFW/content warning metadata, version bump + tests, no broad host wildcard.
- Keep plugin repo/index metadata in sync; add UI capability badges (requires login/JS challenge = unsupported until P5.4).
- **Acceptance:** each ported plugin has offline fixture tests + live smoke (when safe), all fields populate library/Work Detail filters, pagination/filters pass, descriptors validated by server tests and client template sync check.

---

## Cross-cutting verification for every slice

1. **Blood-first:** pure Blood model/UI/parsers; host bridges only for OS APIs (storage, notifications, TTS, biometrics, intents, WebView if P5.4 approved). No `let mut`; floats `0.0`, never `0.0f`. Keep Blood pinned to **v0.0.30** (M63–M70); upgrade deliberately and sync `.blood-version`, `workspace.blood`, docs and tracked artifacts together.
2. **Client model tests:** `cd packages/client && $HOME/.blood/bin/blood test src/model_tests.blood src/model_jobs_tests.blood --engine native` (add new tests for every model/pref/search/progress slice; current **173/173** green).
3. **Android core tests:** `BLOOD_BIN=$HOME/.blood/bin/blood bash packages/android/run-tests.sh`.
4. **Server tests/gate:** affected server tests + `REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 REDSPINE_SKIP_ANDROID=1 bash scripts/verify-m2.sh` (current server **94/94**, full gate **PASS=26 FAIL=0**).
5. **Builds:** arm64 cdylib/APK build; Web wasm build; rebuild tracked `packages/web/web/surface.wasm` and the Android APK in the same change as their runtime sources.
6. **Device matrix:** phone (≈390×844), fold/tablet (≈712×840 or wider), desktop Web; rotate/fold, background/force-stop restore, airplane↔online, TalkBack, 200% font, reduced motion; 44pt targets; Back order; network failure/retry.
7. **Docs/evidence:** update `AGENTS.md` Current state, `docs/design/15-unified-roadmap.md`, this roadmap checkboxes when done, and add a measurement note for significant UX/perf changes. Keep [14-manga-and-light-novels.md](14-manga-and-light-novels.md) and [13-screen-catalog.md](13-screen-catalog.md) drift corrected as areas ship.

## Documentation drift — reconciled 2027-01-01

The drift items recorded during execution are now reconciled in the design docs (kept here as a historical note):

- `docs/design/14-manga-and-light-novels.md` and `docs/design/15-unified-roadmap.md` now agree: paged RTL/LTR/spread, seamless next-chapter scroll, offline chapter downloads (job 4206) and the EPUB/LN lightbox are `[DONE]` and M54-verified; Phase 2 is done and Phase 3 is mostly done with remaining plugin-platform gaps tracked in Phase 5.
- `docs/design/13-screen-catalog.md` now includes Duplicate Center/work merge, Genres & tags admin, Reading stats, watched inbox/export, SourceBrowse, the shared chapter reader and current Options sections; its deferral list keeps only genuine open items (scanner, full local bsqlite mirror, PDF polish, CBR/fixed-layout EPUB, optional auto-download preferences).
- Plugin roster is now 8 validated opt-in built-in templates: `asura-scans` **v1.4.0**, `flame-comics` **v1.0.0**, `gutendex-books` **v1.0.0**, `hentai2read` **v1.1.0**, `hitomi-la` **v1.3.0** (tier-2 PsychoScript JS, `descriptor_type: "js"` — implemented, not just "not declaratively portable"), `mangadex` **v1.1.0**, `mangakakalot` **v1.2.0** (mixed HTML+JSON, `*.2xstorage.com`, `manifest.referer`), `novgo-net` **v1.4.0** (`h3.tit a` titles, `div.con` covers, `ajax-chapter-option`, `{id_path}`/`{chapter_path}`).
- Remaining genuine gaps: camera ISBN scanner, full local bsqlite catalog mirror/offline management, PDF rotation/pinch zoom/highlights/notes, CBR and fixed-layout EPUB, optional auto-download-ahead/remove-after-read, manual TalkBack/hardware sign-off, live tracker OAuth/device QA, external share-provider grants, and Phase 5 repository/index, global search/migration and authenticated source login. LNReader opportunities still worth exceeding: explicit volume grouping (volume numbers are parsed/displayed, without a dedicated grouped volume UI) and persistent online LN highlights/notes.






