# M76 — Interface review pass

**Date:** 2027-01-01  
**Scope:** Visual and copy review across phone (390 px) and desktop (1280 px) shared client screens using a seeded real server.

## Screens reviewed

Home, Library, Explore, Work Detail (local + external source work), Updates, History, Reading stats, Imports, Activity, Devices, More sheet, Options hub and every Options submenu (Reader & library, Downloads & storage, Privacy & security, Sources & Plugins, Metadata & Requests, Updates & Notifications, External server/account, Backup/export/diagnostics, External tracking, Accessibility & language), plus desktop Home/Library/Explore/Updates/Options.

## Fixes

- **Options → Downloads & storage:** server status, storage folder and storage summary lines used single-line text and were ellipsized on phone. They now wrap fully with `ui_para_fill` (server/version/DB sizes, storage path and download/cache totals are no longer hidden).
- **Options → Reader & library / Accessibility & language:** long help/theme notes now wrap instead of truncating at the right edge.
- **Options → Backup, export & diagnostics:** backup/verify/restore commands now wrap to their full length instead of being cut off in fixed-height single-line boxes.
- **Diagnostics report:** fixed the model report emitting literal `\n` sequences (double-escaped newline bug) and replaced the clipped 160 px report box with an auto-height wrapped paragraph so all report lines are visible.

## Verification

- `blood check --all-errors`: OK.
- `python3 scripts/check_architecture.py`: OK; `blood lint`: exit 0.
- Client model tests: **179/179** (added diagnostics newline assertion); server **100/100**; full offline + Android gate **PASS=26 FAIL=0** in **104 s**.
- Re-captured fixed phone screens after rebuild: storage info, reader help, backup commands and expanded diagnostics report all render completely.
- Artifacts: `surface.wasm` **4,867,854 bytes**, APK **0.2.233 / versionCode 1233** SHA-256 `7b40c0afc12b87d500a386fc8f1f1ad1cd873a1b04045801e2ab805c13fab2a8`.
