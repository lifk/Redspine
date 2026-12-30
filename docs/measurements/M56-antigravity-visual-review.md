# M56 — Antigravity visual review (phone, unfolded, desktop) and responsive/UI polish

**Date:** 2026-12-30  
**Reviewer:** Gemini Helium via Antigravity visual-review skill (conversation `4d59a18b-dfc7-4d53-a06d-23d9b4a83eb5`).  
**Capture set:** 43 real screenshots of the shared Blood client served by the real server at three widths: phone **390×844**, phone unfolded **712×900**, desktop **1440×900**. Views covered: Home, Library, Explore, Work Detail, Book actions sheet, Reader, Updates, History, Reading stats, Imports, Activity, Devices, Options, External tracking settings, plus an Android reader-HUD reference. Captures live at `/tmp/opencode/redspine-review/` (`phone-*`, `fold-*`, `desktop-*`).

## Review rounds

1. **Initial verdict: NEEDS WORK.** P0 issues:
   - Selected Library card cover disappeared (duplicate external image slots / badge layering).
   - Unfolded Work Detail right pane crushed past legibility (clipped Digital copy, Chapters, toolbar actions).
   - Missing primary Read/Continue CTA on Work Detail and missing Book actions parity on fold/desktop.
   - P1 follow-ups: fold rail double-active/Stats truncation, dashboard fake 0 History tile, danger button styling, format/plural/copy drift, Web reader HUD occlusion, desktop width stretching, filter-row bloat, settings/Activity polish.
2. **After fix round 1: NEEDS WORK (much improved; all P0 resolved).** Regressions/follow-ups found:
   - `Local` badge collided with the `Manga` format label after moving badges into card footers.
   - History 1-based page display conflicted with Home/Work Detail page text.
   - `Manage copies` competed with the new `Continue reading` CTA; `···` lacked a bordered surface.
   - Deferred Web reader/desktop-width/filter/Activity items remained.
3. **After fix round 2: PASS for this fix pass** — no new P0 or blocking P1 issues. Remaining items confirmed acceptable follow-up backlog: Web reader HUD DOM-overlay occlusion + fit-height/cropping, desktop max-width/refresh-control consolidation, Library filter compaction/card baseline polish, Activity/duplicate-center consolidation, Options icon/toggle polish, home search duplication, minor copy jargon.

## Fixes shipped

- **Web external image rendering:** host.js now renders one DOM <img> per external image instance (slot+occurrence), fixing disappearing covers when a cover slot is reused (selected Library card + Inspector). Added search placeholders for Options, History, Chapters and AniList.
- **Library cards:** Local + unread badges moved from cover overlay into the card footer metadata row (format left, badges right), visible consistently on real-cover and fallback cards across phone/fold/desktop; non-book format badges show Manga/Light Novel/Webtoon; catalog-only works show No file; unread and origin badges no longer collide with format labels.
- **Work Detail:** split layout disabled below 900px so unfolded 712px uses the compact single-column layout (all controls legible); Book actions three-dot trigger added to fold/desktop topbar (bordered icon button) with sheet parity; primary Continue reading/Read CTA added to fold/desktop topbar and phone sticky bar (Web chapter fallback; Android native Read preserved); Manage copies demoted to secondary; page displays unified to 1-based across Home, Work Detail, History and Reader.
- **Fold rail:** single active route (Updates/History no longer also highlight More), visible Stats label with accessible name Reading stats.
- **Dashboard:** removed hardcoded 0 History overview tile (balanced 2x2 grid).
- **Danger actions:** danger-ghost buttons (Delete book, Clear history/Remove, Cancel job, Revoke device) now use red-tinted text/outline surfaces.
- **Copy/locale/data polish:** Book/Manga/Light Novel badges; CBZ uppercase; Imports header/help include CBZ; unified View action; Android platform capitalized; Novels -> Light Novels (EN/ES/AR); singular/plural for day/session/unit/annotation; monthly/daily stats no longer show meaningless 0 units; daily units hidden when 0; Options privacy lock icon + refreshed subtitle/tracking copy; search placeholders; Auto-sync hidden until connected; Enable primary / Connect AniList secondary; Updates & Notifications badge Enabled; NBSP in KB/MB sizes; Explore media tiles fill tile width (no pillarbox); Inspector says Read manga for manga; updated web smoke KB assertion to accept NBSP.
- **Capture fixture only:** renamed seeded shelf to Weekend stack and added all works to Luis Library for coherent screenshots.

## Verification

- `blood check`: OK.
- Client model tests: **147/147**.
- Android core tests: **56/56**.
- Server tests: **72/72**; sync-store **11/11**; egress **4/4**; metadata **8/8**.
- Offline gate: **PASS=20 FAIL=0** (web real smoke OK; live contract 78, sync 86, ingest 120, acquire 33, TLS 21, backup 26 checks).
- Phase 4 emulator QA: **136/136** checks on final **0.2.159** build; crash-free logcat.
- Final APK: **version 0.2.159 / versionCode 1159**, SHA-256 `46366c03b44e35ac1b29f4f127776cad669deb32ffcb568d381ac39d4979c4bc` at `packages/android/artifacts/redspine-android-debug.apk` (artifacts not committed).

## Remaining follow-up (confirmed non-blocking by reviewer)

- Web reader HUD DOM-overlay occlusion and fit-height/vertical gap polish; Android HUD baseline/scrubber-thumb/icon polish.
- Desktop max-width constraints and one-refresh-per-view consolidation for Updates/History/Stats/Activity/Devices/External tracking.
- Library filter-row compaction and card baseline polish; Activity consolidation (Duplicate Center/Genres & tags); Options icon/toggle polish.
- Minor copy cleanup (`units`, per-work refresh jargon, repeated UTC timestamps, duplicate Jump ⌘K).
