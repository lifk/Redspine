# M28 — Settings server version + Android app UX review (immersive reader)

**Date:** 2026-12-24  
**Scope:** Web Options server version display; Android Reader UX review pass inspired by LNReader, ReadEra and Mihon/Tachiyomi; immersive text-first reading.

## 1. Settings: server version

- Server `SettingsView` (`GET/PUT /api/v1/options`) now includes `server_version` from `SERVICE_VERSION` (`0.2.0`).
- Web **Options** view adds a top **Server version** panel with a `v0.2.0` badge and the note to compare it with the latest Redspine release to see if the server is behind.
- Android **Settings** tab shows the live `GET /api/v1/healthz` version, the app version (`0.2.0`), device name, server URL, sync status, reading counts, refresh and unpair actions.
- Tests: server API test asserts `server_version == "0.2.0"`; Web VM options test asserts `opt_server_version == "0.2.0"`; live Options checks and Web real-browser smoke assert the visible **Server version** text.

## 2. Android review pass

**Inspiration:** LNReader (library + bottom tabs, clean reader previews, tap-to-toggle reader controls), ReadEra (library/continue reading/progress, themes, contents/search/bookmarks), Mihon/Tachiyomi (cover-forward library grid, bottom navigation, compact chrome).

### App shell and library

- Bottom navigation with **Library / Reading / Settings** on paired screens; pairing is a focused onboarding screen with brand hero, server URL/pair code/device fields, short help card and app version footer.
- Library: compact brand header + sync dot, search (`title, author, or series`), chip controls (`Filters`, `All books`/`Files only`, `Sort: Recent/Title A-Z/Author A-Z`), count/refresh row, and a 3-column cover-forward grid. Whole cards are tap targets; real cover thumbnails are shown with uniform card metadata (`EPUB`/`PDF`/`Print`/`Catalog`, `Finished`/`Unread`), plus typographic gradient fallback covers.
- Filters open in a bounded, scrollable sheet with 2-column chips for libraries, shelves, genres, series, authors and minimum rating, with Clear all.
- **Reading** tab: overview stat cards (Reading / Finished / Unread), a Continue/Start reading hero with cover, author, progress bar, annotation count and primary open button, then the remaining readable books with progress bars and whole-row tap targets. Empty and error states have wrapped copy and Refresh/Try again actions. The overview refreshes after returning from the reader.
- **Settings**: Server version card, app version, device, reading counts, Refresh server/Unpair, theme/page flow/font/line/margins/paragraph controls, reset defaults, and About card.
- Catalog sort, client-side reading overview parsing and navigation are covered by new native core tests.

### Immersive reader

- **Default reading view shows only text** (EPUB) or only the PDF page: no header, progress bar, tools or nav buttons.
- **Infinite vertical scrolling is the default** (`ReaderPrefs.continuous` default `true`); Pages mode remains available in the reader display panel / Settings.
- **Tap the text/page to open options** and tap the text/page again to hide all chrome (`ToggleReaderChrome`):
  - top bar: Library, title/author, Marks and Aa;
  - progress line/bar (continuous mode shows `% read`; Pages/PDF shows `Page X of Y`);
  - reader tool row: Contents / Search / Highlight / Bookmark / Refresh (theme-aware chips);
  - Aa display panel: Dark/Sepia/Light theme, font size, line spacing, margins, paragraph gap, Scroll/Pages, Reset;
  - Contents, Search, bookmarks/highlights panels and highlight note/selection controls use theme-aware panels, fields and text (dark/sepia/light).
- Full-screen theme surface starts below a dark status-bar strip so white system status icons stay readable on Sepia/Light themes; the reader body has no card border in any theme.
- PDF reader hides EPUB-only Marks/Aa controls, opens with chrome hidden, centers the page, and tapping the page toggles the PDF tools/progress/zoom/pan/Prev/Next chrome.
- Highlight/selection mode keeps chrome open and forces single-page selection; highlight markers rely on color styles rather than `[H]`/`[SEL]` debug prefixes.

## 3. Verification

- Android pure core: **40/40** tests (`./run-tests.sh`), including reading overview parsing/navigation, catalog sort, health version and Reading/Settings draw coverage.
- Android UX emulator runtime: **24/24** checks via `packages/android/scripts/ux_runtime_test.py` on API 35 (`1080x2400`): pairing, auto-pair, library, sort cycle, filter sheet, Reading tab, EPUB immersive default/tap toggle/Sepia theme/search/contents, return to library, refreshed Reading progress, Settings server version, PDF immersive/tap toggle/next page, no crash. Evidence: `packages/android/evidence/ux/` and `packages/android/evidence/ux/shots/01..17`.
- Web model tests: **46/46**.
- Server API tests: **22/22**; full verification gate `bash scripts/verify-m2.sh`: **PASS=24 FAIL=0** (server live contract 78, sync 84, ingest 90, acquire 31 incl. `server_version`, backup 22, Calibre, Grimmory 27, metadata 11, Web real-browser smoke OK, Android tests/APK build).
- Web real-browser smoke checks `Server version` on Options and captures refreshed `packages/web/evidence/real-options.png`.

## 4. Remaining gaps

- Soft keyboard/IME on the Android host and physical-device validation remain open platform gaps.
- Continuous-scroll progress is anchored to the reader's current page state; live scroll-offset progress tracking needs host scroll events.
- Older base, EPUB, PDF and TLS emulator scripts still use pre-M28 tap coordinates; the M28 UX script covers the new shell/reader paths.