# M54 — Phase 1–4 testing/polish: offline reader, CBZ approval, single-task launch and integrated soak

**Date:** 2026-12-30  
**Scope:** testing and polish pass over the built Phase 1–4 flows (translations/font scaling intentionally deferred).

## Fixes found by testing

- **CBZ approval now creates a readable manga chapter:** `ensure_cbz_chapter_after_approve` in `packages/server/src/uploads.blood` (used by manual approve and auto-approve) sets `media_kind=manga` and creates `Ch. 1` linked to the uploaded CBZ asset with the proposal's page count. Before this, an approved CBZ had a work/asset but no chapter, so it could not open in the shared chapter reader. Added server API test assertions in `api_tests.blood` (server tests 72/72) and emulator QA fixture check.
- **Offline `file://` pages are image chapters, not text chapters:** `Model.reader_is_text_chapter_local` in `model.blood` treated local `file://` CBZ pages as LN text pages, which blocked mode cycling (Vertical/RTL/LTR/Spread) for offline chapters. Fixed and added model regression coverage; emulator QA now cycles all modes on an offline CBZ chapter.
- **Offline local page images load:** `sync_client_covers` in `abi.blood` no longer runs `file://` reader URLs through `join_server_url`; the async image queue receives the local URL directly. Exposed `shared_reader_page_loading` / `shared_reader_page_errors` and QA verifies both local pages load with zero errors instead of showing “Loading Page 1…” forever.
- **Reader HUD polish:** HUD top/bottom bars use opaque near-black instead of 88% alpha so underlying paged nav buttons no longer bleed through/ghost under the overlay.
- **Single-task activity / deep-link stack fix:** `RedspineActivity` is now `android:launchMode="singleTask"` so repeated deep links, shortcuts, share targets and notifications deliver via `onNewIntent` to one task instead of stacking duplicate activity instances. This also explains the earlier soak's rising PSS: the old harness used plain `am start` against a standard-launch activity, accumulating instances. QA checks the manifest launch mode.
- **Valid soak harness:** `phase4_soak_test.py` now wraps the full Phase 4 QA fixture with an integrated soak window (`PHASE4_SOAK_MINUTES`) so the soak runs against a live server, paired and unlocked app, and active background JobScheduler environment. Navigation waits for expected screen transitions with a single activity PID, wakes/keeps the screen on, rotates and changes fold/tablet widths, and writes `evidence/phase4/soak.txt`.

## Expanded Phase 4 emulator QA

`phase4_runtime_test.py` now covers **112 checks** before the integrated soak check (**113 with soak**), including:
- CBZ approval → manga chapter creation → background-downloaded local CBZ → offline shared reader open with 2 local pages and zero load errors.
- Reader HUD via page tap, Chapters/Settings/Page actions sheets, zoom in/reset, mode cycle Vertical → RTL paged → LTR paged → 2-page spread.
- RTL keyboard left/right turns and tap zones; LTR right key and swipe turns; short-drag guard; portrait single-page spread vs landscape 2-page spread with page preservation; rotation restore.
- Reader Back to Work Detail.
- All previous matrix, accessibility, localization/overflow, tracker, notification, background download and privacy checks.

## Verification

- `blood check`: OK.
- Client model tests: **145/145**; Android core **56/56**; server **72/72**.
- Offline gate: **PASS=20 FAIL=0** (web real smoke OK; server 72/72, web model 145/145, live ingest 120/120).
- Phase 4 emulator QA: **112/112** checks on final 0.2.157 build (combined run with integrated soak check: **113/113**).
- Integrated 30-minute soak: **167 cycles / 1808s**, stable PID 30500, crash-free logcat, PSS 100.7 MB startup -> **121.7 MB peak** / 121.5 MB final (plateau ~117-122 MB after warm-up), every navigation cycle reached its expected screen with singular activity reuse.
- Offline gate: **PASS=20 FAIL=0** (web real smoke OK, server 72/72, web model 145/145, ingest 120/120).
- Final APK build: **version 0.2.157 / versionCode 1157**, SHA-256 `97ae1fc5e8fc5d82ea34555e7189634c59ea964765e76669403651d7d4f65c9a` at `packages/android/artifacts/redspine-android-debug.apk` (artifacts not committed; delivered build replaces pre-QA backup; pre-existing backup kept at `/tmp/opencode/artifacts-pre-qa`).
- Evidence: `packages/android/evidence/phase4/phase4-runtime.txt` (final 0.2.157 build, 112/112 checks), `phase4-runtime-soak.txt` (combined integrated-soak run, 113/113 checks), `soak.txt` (167 cycles), and `shots/` including `10-reader-*.png`.

## Remaining (deferred/manual)

- Translations beyond current English/Spanish/Arabic panels and app-wide widget font scaling are explicitly deferred.
- Full manual TalkBack focus-order checklist/sign-off.
- Live AniList OAuth/device QA, external DocumentsProvider share grant, device-credential fallback interaction, and optional auto-download-ahead/remove-after-read preferences.
