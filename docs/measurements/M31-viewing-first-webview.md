# M31 — Viewing-first WebView with Manage/Edit toggles

**Date:** 2026-12-24  
**Scope:** stop presenting the browser UI as an "admin" console, rename it to **WebView**, and make browsing/viewing the default with administrative and editing actions behind explicit toggles.  
**Status:** verified: Web VM tests **48/48**, server tests **22/22**, real-browser smoke `WEB REAL SMOKE OK`, full gate **23/23**.

## Naming and route

- Public docs, release notes, launcher messages and the server fallback page now call the browser UI **WebView** instead of "Web admin".
- Added canonical `/view` and `/view/` hosting (plus `/view/{file}` assets) on the server; the existing `/admin` and `/admin/` routes remain as compatibility aliases for existing scripts and bookmarks.
- README, preview/release scripts and browser smoke now use `/view/`.

## Viewing by default

- New accounts/sessions start in **viewing mode**. The sidebar and mobile nav show only **Home** and **Library**; libraries/shelves remain browseable and filters/search/sort/view toggle are all available.
- Home in viewing mode shows stats, Continue reading and Recently added; Quick actions are hidden. An empty library offers **Manage library** instead of Add/Upload controls.
- Library hides **Add a book**, the add panel, library/shelf creation rows and Delete library/shelf actions until Manage mode is on.
- Work detail shows cover/title metadata, At-a-glance, editions/copies read-only, reading progress and annotations. **Edit book** only appears in Manage mode; while closed there are no copy-edit, add-copy, metadata-enrich, cover-edit or delete controls.
- Options shows a read-only server version, IRC connection summary, and metadata-provider statuses. **Edit settings** reveals IRC fields/toggling, provider toggles, API-key fields, Save options and the add-book action.
- Imports, Activity, Devices and Options are hidden from navigation until **Manage** is enabled; disabling Manage while on an admin screen returns to Home.

## Toggles

- **Manage / Done** — sidebar account card on desktop, top bar on mobile. Reveals admin nav, quick actions, Add a book, library/shelf creation/delete and the Edit book/Edit settings entry points.
- **Edit book / Done editing** — work-detail top bar while in Manage mode. Reveals copy editing, add physical copy, physical read status actions, Edit book details, Import & update metadata, Cover image and Delete book.
- **Edit settings / Close settings** — Options Book requests panel. Reveals configuration controls.
- Turning Manage off or navigating away resets contextual editors and unsaved copy/delete selection state so edit UI never appears while not in Manage mode.
- Mobile keeps Refresh reachable on Home and moves Sign out to the Options Account panel; desktop keeps Sign out in the sidebar.

## Verification

- `blood check` root, `packages/web`, `packages/server`: OK.
- Web VM tests: **48/48** (new manage-mode/view-editor reset tests).
- Server tests: **22/22** (includes `/view` alias, asset alias and CSP/cache headers).
- Real-browser smoke: `WEB REAL SMOKE OK` via `/view`; verifies viewing-mode defaults, Manage/Edit book/Edit settings toggles, admin flows, refreshed public-fixture screenshots including `real-options-view.png`.
- Full gate `bash scripts/verify-m2.sh`: **PASS=23 FAIL=0**.
