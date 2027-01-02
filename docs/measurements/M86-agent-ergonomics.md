# M86 — Agent ergonomics: UI context, function splits, visibility and lint

**Date:** 2027-01-02  
**Scope:** Apply the follow-up maintainability improvements identified after M85: hard size/function guards, shared UI context, giant-function splits, visibility tightening, lint burn-down and a checked module index.

## Changes

- **Architecture guard:** `scripts/check_architecture.py` now enforces **≤1,000 lines per non-vendor package source file** (tests included) and **≤850 lines per function**. Current maximums: file **989 lines** (`model_responses.blood`), function **842 lines** (`ui_on.blood:on`).
- **Shared UI context:** added `UiCtx { st: UiStyles, vw, app_shell, is_phone, is_desktop, is_fold_rail, compact, narrow, mobile }`; migrated all 12 top-level screen renderers, 9 source/options/work panels and the personal/tracker sheets from 5–20 style-ID/layout arguments to a single `ctx: UiCtx`.
- **Giant functions split:**
  - `android/core/app.blood:update` **965 → 742 lines**; additional update arms extracted into `app_update_actions.blood` (614 lines).
  - `ui_work_detail_screen` **981 → 823 lines**; hero extracted to `ui_work_hero.blood` and cover edit/delete panel to `ui_work_cover_panel.blood`.
  - remaining largest functions are now under the 850-line guard (`on` 842, work detail 823, reader 780, core update 742).
- **Visibility & module docs:** tightened **1,220** internal `pub` declarations to module-private across packages; every non-vendor source/test file now has a module doc comment.
- **Generated module index:** added `scripts/gen_module_index.py` and generated `docs/agents/module-index.md` (file, lines, namespace, summary); `--check` runs in the gate's `root_check`.
- **Lint burn-down:** project lint warnings dropped **193 → 102** (all non-vendor output **205 → 114**):
  - eliminated `unused_needs` (52), `unmarked_copy` (24), `large_copy_struct` (7), `shadowed_param` (4), `silent_try_discard` (2), `unused_local` (19) and `remove_front_in_loop` (3→1)
  - removed `unused_local` from `blood-lint.json` (**7 → 6** allow entries)
  - remaining project advice: `swappable_str_params` 63, `bool_param_flag` 21, `manual_for_else` 16, `remove_front_in_loop` 1, `eager_front_compact` 1.

## Verification

- `blood check`: OK; `python3 scripts/check_architecture.py`: OK (`size_budget=1000 fn_budget=850`); `python3 scripts/gen_module_index.py --check`: OK.
- Client model tests: **184/184**; server tests: **100/100**; Android core tests pass.
- Full offline + Android gate `REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 bash scripts/verify-m2.sh`: **PASS=26 FAIL=0** in **115 s**, including real Web smoke and `check_agent_docs.py` (`artifacts=2`).
- Artifacts: `surface.wasm` **5,014,244 bytes**; APK **0.2.255 / versionCode 1255** SHA-256 `7fb196ca1b3392444e2f6342622c4d57937f7220d3bf82e7160ffe163f65865f`.
