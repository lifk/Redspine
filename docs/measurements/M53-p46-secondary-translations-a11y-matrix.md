# M53 — P4.6 secondary translations, Android virtual accessibility tree and hardware matrix

**Date:** 2026-12-30  
**Scope:** close the remaining non-blocked P4.6 accessibility/localization/hardware-QA gaps; keep manual TalkBack audit, full 30-minute soak and external credential/provider QA explicit.

## Changes

- **Secondary translations (EN/ES/AR):** added stable keys and wired `i18n.tr` into shared UI panels:
  - Downloads & storage: overline/heading/help, empty state, clear cache/delete all/range controls, range confirmation copy and incognito row in both Options storage variants.
  - Filters: filter sheet title/close, library/shelf/genre/tag/author/series/copies labels, files-only/physical-only chips, Status and More-sorts chips, sort labels/direction, active-filter banner tokens + clear-filters buttons, Reset/Add library/Add shelf, empty-state clear button, and localized catalog sort labels.
  - Work Detail: mobile/desktop top bar back/More, loading/synopsis/loading details, Read/Continue book, Request ebook, Refresh, Edit/Done editing, Manage copies, Reading details, personal reading/tags panel and tracker panel controls.
  - Added Spanish/Arabic/English proof assertions in `model_tests.blood`.
- **Android virtual accessibility tree:** implemented the previously stubbed host bridge. Shared UI semantic nodes are serialized by `blood_ui_a11y_update` in `native_activity.c` and passed to `RedspineActivity.rpApplyA11yNodes`; `RpA11yNodeProvider` (`AccessibilityNodeProvider`) exposes each node with role/class, label/value/hint, checked/selected/enabled, screen bounds, click and accessibility-focus actions. `rpNativeA11yAction` dispatches `BLOOD_ANDROID_EV_A11Y_ACTION` (press/focus) through the shared UI route. `dispatchGenericMotionEvent` handles touch-exploration hover enter/move/exit, and live announcements call `announceForAccessibility`. The activity now shares the virtual tree with `uiautomator dump` instead of an empty accessibility surface.
- **Hardware/viewport matrix automation:** added `shared_viewport_w`, `shared_viewport_h` and `shared_layout_mode` (`phone` <640dp, `fold` <980dp, `desktop` >=980dp) to shared status. `phase4_runtime_test.py` now verifies:
  - virtual accessibility labels/buttons on Home plus 44pt minimum hit-target bounds (measured 121px min side at density 420 vs 114px threshold, ~46dp);
  - Spanish Work Detail and Arabic storage/filter-sheet/Work Detail translated labels, with Arabic filter labels staying inside 1080px bounds and new screenshots `06f-spanish-work-detail.png`, `06g-arabic-rtl-filters.png`, `06h-arabic-rtl-work-detail.png`;
  - portrait phone 411x914 -> landscape rotation 914x411 (screen preserved, widget tree present) -> portrait restore -> fold-width 686x914 -> tablet-width 1067x914 desktop sidebar -> `wm size reset` 411x914, with screenshots `09-landscape-library.png`, `09b-fold-library.png`, `09c-tablet-library.png`;
  - process-death `force-stop` + relaunch restores the paired library; crash log empty.
- **Reproducible soak harness:** added `packages/android/scripts/phase4_soak_test.py` (navigation deep links, rotation, fold/tablet width changes, memory PSS sampling, crash check, display restore). Smoke run `--minutes 0.25 --interval 0.4` passed **9 cycles / 16s**, peak PSS **153.9MB**; full 30-minute run is intentionally left as a manual/host step.
- **Verification:**
  - `blood check` OK; client model **145/145**; Android core **56/56**; server **72/72**; offline gate **PASS=20 FAIL=0** (web real smoke OK, web wasm rebuilt).
  - Phase 4 emulator QA **85/85** checks (up from 67/67), APK/CDylib rebuilt; pre-existing dirty `packages/android/artifacts/*` restored.
  - Visual review of new screenshots confirmed RTL wrapping/no clipping and landscape/fold/tablet layouts.

## Remaining / manual blockers

- Full **TalkBack checklist sign-off** (reader/library/options focus order, live announcements, switch labels, contrast) still needs a manual screen-reader pass; the virtual tree and action/focus/hover bridge are now implemented and visible to Android accessibility/uiautomator.
- **30-minute hardware soak** needs a longer host/device run with `phase4_soak_test.py --minutes 30` (smoke harness passes).
- Live AniList OAuth/device QA credentials, external DocumentsProvider share URI grant, device-credential fallback interaction, IRC public-network TLS, remaining untranslated secondary copy (Work Detail copy/edition cards, library/shelf manage actions, some Options helper text) and app-wide font scaling on every widget remain tracked in design 17.
