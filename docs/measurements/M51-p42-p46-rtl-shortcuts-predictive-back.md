# M51 — RTL mirroring, translated overflow coverage, launcher shortcuts and predictive Back

**Date:** 2026-12-30  
**Scope:** advance the non-blocked Phase 4 partials: P4.2 predictive Back, P4.5 launcher shortcuts, and P4.6 RTL layout/translated overflow coverage.

## Changes

- **RTL layout mirroring:** added `effective_rtl(Model)` and applied `.RightToLeft`/`.LeftToRight` direction on the shared app root and reader root, so rows, grids, navigation, cards, text alignment and overlay sheets mirror through the Blood UI direction system; added an Arabic locale option (`ar`) with Arabic translations for navigation, Home, Library, Work Detail tabs/Chapters, Options hub/descriptions, Updates, History, settings and common labels; prefs round-trip `app_locale=ar`; `shared_rtl_layout` exposed in Android QA status.
- **Translated overflow coverage:** expanded Spanish/Arabic keys for Library search/filters/sort/physical/select/add, Work Detail tabs/chapters/sync, Options search/hub descriptions and common actions; added Arabic/Spanish emulator screenshots showing long labels wrapping cleanly (Home, Library, Updates, Storage section, Options hub).
- **Launcher shortcuts:** packaged four static shortcuts (`continue_reading` → `redspine://continue`, `search_library` → `redspine://search`, `downloads_storage` → `redspine://downloads`, `chapter_updates` → `redspine://updates`) with vector icons and strings; manifest exports the new VIEW hosts; shared ABI routes `continue`, `search` and `downloads` to `Model.shortcut_continue`, `shortcut_search` and `shortcut_downloads` (Search opens Library and clears transient add/filter/selection panels; Downloads opens Options → Downloads & storage; Continue resumes the reading-overview candidate, with deferred continuation when overview must load first).
- **Predictive Back:** manifest sets `android:enableOnBackInvokedCallback="true"`; `RedspineActivity` registers an API 33+ `OnBackInvokedCallback` routed through the existing `rpNativeBackPressed()` shared Back handler (falling back to finish on root), while older APIs keep `onBackPressed()`; verified on the Android 15 emulator by Back closing Options → hub instead of exiting.
- **Tests/QA:** client model tests **144/144** (Arabic/RTL locale, translations, prefs round-trip, Search/Downloads/Continue shortcut routing); server **72/72**; Android core **56/56**; offline gate **PASS=20 FAIL=0** (web real smoke OK); Phase 4 emulator QA **57/57** (packaged manifest/shortcut XML checks, shortcut deep links, Arabic RTL status + mirrored screenshots, predictive Back navigation). APK/cdylib rebuilt and artifacts restored to the pre-existing dirty state.

## Remaining

- P4.6 remains partially open for manual accessibility/hardware sign-off: full TalkBack checklist, 30-minute soak/rotation/fold/process-death matrix, and remaining untranslated secondary copy (storage helper text, filters, some Work Detail copy). P4.5 remains partially open for external DocumentsProvider share grants and device-credential fallback QA; P4.3 remains partial for live AniList credentials; P2.1 true background page transfer and P1.8 full TalkBack remain open as tracked in design 17.
