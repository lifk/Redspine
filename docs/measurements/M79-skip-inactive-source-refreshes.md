# M79 — Skip completed, on hold & dropped source works on refresh

**Date:** 2027-01-01  
**Scope:** Add a default-enabled option to exclude completed, on hold and dropped external-source works from scheduled and bulk source chapter refreshes.

## What changed

- **New option:** `refresh_skip_inactive` (default **true**) in Options → Updates & Notifications → Scheduled refresh: **“Skip completed, on hold & dropped”**, with help copy noting explicit **Sync chapters** still works.
- **Server persistence:** settings View/Update/effective getter and app_setting key `refresh_skip_inactive`; PUT /api/v1/options accepts the boolean and defaults to true when unset.
- **Refresh exclusion:** `refresh_all_source_links_with_smart` checks `refresh_link_status_excluded` (personal status IN `completed`, `on-hold`, `dropped`) before smart-skip/due checks whenever the option is enabled. This applies to background/scheduled refreshes and manual bulk `POST /api/v1/sources/refresh-chapters`; skipped links increment `skipped`.
- **Explicit per-work override:** Work Detail **Sync chapters** / per-work manual sync remains available even for inactive personal statuses.
- **Client feedback:** options state/parser/body carry the setting; bulk refresh notice appends `· N skipped` when links are excluded.
- **UX:** toggle sits in the Scheduled refresh card above Wi-Fi-only refresh.

## Verification

- `blood check`: OK; `python3 scripts/check_architecture.py`: OK; `blood lint`: exit 0.
- Client model tests: **181/181** (expanded options/skip-notice assertions); server **100/100** (new helper status tests for completed/on-hold/dropped/reading, options persistence, and bulk refresh skipped counters for all three statuses).
- Full offline + Android gate: **PASS=26 FAIL=0** in **113 s**.
- Live visual check of Options → Updates & Notifications confirmed the new toggle defaults to On.
- Artifacts: `surface.wasm` **4,941,644 bytes**, APK **0.2.236 / versionCode 1236** SHA-256 `7759f8a0460ac3c2233e771e704a004afab690065cfc4a3c47c428fd44e95626`.
