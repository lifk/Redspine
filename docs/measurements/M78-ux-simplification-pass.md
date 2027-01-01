# M78 — UX simplification pass

**Date:** 2027-01-01  
**Scope:** Simplify navigation, Options chrome, secondary actions, technical disclosures, and long screens while keeping every existing option and capability reachable.

## What changed

- **Options chrome cleanup:** Options subsections now use the top-bar back arrow + section title instead of a duplicated "Options" header/subtitle and in-body "← Options" button; redundant section overlines were removed. `open_options_section` now navigates to Options from Explore, Imports/acquisition, More, and other screens.
- **Glanceable Options hub:** shortened all section descriptions (English/Spanish/Arabic) and added live summary badges for all 10 sections (reader theme/mode, downloads/cache, privacy/lock, active sources/updates, IRC state, refresh schedule, tracker state, server/app version, backup status, language/font scale).
- **Fixed font-scale readout:** Accessibility & language now shows `100%` (was `10%` for the default `1000` milli value).
- **Desktop Work Detail cleanup:** removed duplicate Edit/Refresh chrome from desktop/fold topbars; the existing Book actions sheet still exposes Edit book / Done editing, Refresh, favorite, personal/tracker, request, and delete. Edit/Done remains visible while editing.
- **Library tools tabs:** renamed Activity to Library tools and split its stacked panels into Jobs | Duplicates | Genres & tags tabs; nav, More sheet, command palette, smoke flow, and i18n labels updated.
- **Progressive disclosure:** External tracking setup env vars moved behind Connection help; Downloads & storage server/storage diagnostics moved behind Technical details; Backup CLI commands moved behind Advanced: CLI tools; Metadata & requests edit label is now always Edit settings / Close settings.
- **More sheet account cleanup:** removed duplicate account card + Sign out row; replaced with one compact `Signed in as …` link opening Options Account, where Sign out remains available (also still in the desktop sidebar).
- **Explore scaling:** enabled source list shows 3 rows by default with `All sources (N)` / Show fewer; tapping a source row opens Popular while Latest remains one tap away. Authors/genres now show all (Show all authors & genres) instead of stopping silently at 8.
- **Reader & updates polish:** split Reader & library into Reading appearance and Text layout cards; renamed Dark → Obsidian (compact 5-segment style so Obsidian fits on phone) and Default manga mode → Default chapter reading mode; split Updates into Scheduled refresh and Notifications & upcoming cards with a human interval hint (e.g. `Current: every 6 h`).
- **Visual hierarchy:** quick-add source Install buttons use secondary styling instead of a wall of accent buttons; storage server line is concise when expanded.

## Verification

- `blood check`: OK; `python3 scripts/check_architecture.py`: OK; `blood lint`: exit 0.
- Client model tests: **181/181** (new UX state/summary test); server **100/100**.
- Full offline + Android gate: **PASS=26 FAIL=0** in **111 s** (including updated Web real smoke flow).
- Live visual review on seeded server at phone 390×844 and desktop 1280×900: Options hub/sections, More sheet, Library tools tabs, Explore source/index expansion, Work Detail topbar, technical-detail expanders and theme labels verified.
- Artifacts: `surface.wasm` **4,944,028 bytes**, APK **0.2.235 / versionCode 1235** SHA-256 `37c6ae9318e1b01063e1df605756ef40521630beba69370baff1b563701f579c`.
