# M55 — Work Detail cleanup + gated External tracking settings

**Date:** 2026-12-30  
**Scope:** item-page cleanup, three-dot actions sheets, and explicit external-tracking opt-in.

## Changes

- **Clean Work Detail page:** removed the inline `Your reading & tags` personal panel and `External tracking · AniList` panel from the Work Detail body. The page now keeps the hero, tabs, chapters, copies and metadata without the long personal/tracking forms.
- **Actions in the three-dot sheet:** `Book actions` now includes `Reading status & tags` and (only when external tracking is enabled) `External tracking`. Both open scrollable overlay sheets with their existing panel content and a Done button, close on Back, and keep Work Detail clean behind them.
- **New External tracking Settings section:** the Options tracking section now exposes a persisted **Show external tracking on book pages** toggle (stored in shared reader prefs as `external_tracking=1|0`). External tracking is off by default and absent from Work Detail and its actions sheet until enabled. Connect AniList / status / sync / auto-sync controls remain in the same section.
- **Preserve existing connections:** opening the book actions sheet lazily checks tracker status once when the preference has never been set; if a previously connected AniList account is found (`connected: true`), tracking is auto-enabled and persisted, while a server that merely has OAuth configured (`configured: true, connected: false`) stays hidden. Explicitly disabling persists `external_tracking=0` and is not overridden by later status refreshes.
- **Lazy requests:** opening Work Detail no longer requests tracker data unless tracking is enabled; opening either sheet requests personal/tracker data lazily if not loaded.

## Verification

- `blood check`: OK.
- Client model tests: **147/147** (added opt-in gate/sheet behavior and legacy connected-account migration coverage).
- Android core tests: **56/56**.
- Offline gate `REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 REDSPINE_SKIP_ANDROID=1 bash scripts/verify-m2.sh`: **PASS=20 FAIL=0** (root check, server **72/72**, sync-store **11/11**, egress **4/4**, metadata **8/8**, client **147/147**, live contract **78/78**, sync **86/86**, ingest **120/120**, acquire **33/33**, TLS **21/21**, backup **26 checks**, Calibre **3 works**, web real smoke OK).
- Phase 4 emulator QA: **136/136** checks on the final **0.2.158** build (`packages/android/scripts/phase4_runtime_test.py`), including:
  - Work Detail page hides inline reading/tracking panels.
  - Unconfigured three-dot sheet shows `Reading status & tags` and omits `External tracking`.
  - Personal reading sheet exposes status, tags and notes and closes back to clean Work Detail.
  - External tracking is off by default in Settings, the new toggle enables it, and the menu then exposes `External tracking`.
  - Tracker sheet supports search, Link, Completed status, Save tracker entry, sheet close and auto-progress on chapter finish.
  - Screenshots: `02-deep-link-work.png`, `02b-work-actions.png`, `02c-work-personal-sheet.png`, `04-work-actions.png`, `04b-tracker-sheet.png`.
- Final APK: **version 0.2.158 / versionCode 1158**, SHA-256 `11724fcb87aa2adfeafe642e2bc028fc4094a6701a30fc4b879e2e5b1cb855d6` at `packages/android/artifacts/redspine-android-debug.apk` (artifacts not committed).
- Evidence refreshed in `packages/android/evidence/phase4/phase4-runtime.txt` and `shots/`; `soak.txt` preserves the M54 integrated 30-minute soak (167 cycles / 1808 s).

## Notes

- New settings/sheet labels use English strings (matching the adjacent Options/actions UI); full app-wide secondary translations remain deferred as previously agreed.
- Live AniList OAuth/device QA, manual TalkBack sign-off, external share-provider grants and device-credential fallback interaction remain pending.
