# M47 — Post-Phase-4 UX review pass

**Date:** 2026-12-29  
**Scope:** visual/UX review of the shared Web and Android shells after Phases 1–4 landed, using the Firefox real-server smoke screenshots (1440/1280 desktop + 390×844 phone) and the Phase 4 Android emulator QA screenshots.

## Findings fixed

1. **Critical — Web canvas typography scaled ~4× and clipped every label.** The vendored `packages/web/web/{abi,render,window}.js` were still pre-v0.0.26 while `surface.wasm` was built with Blood v0.0.26 (run `sizeMilli` is now 64ths of a point; v0.0.26 also adds strokes/scaleY and WebGPU shape passes). Refreshed `abi.js`, `render.js`, `window.js` from the v0.0.26 `ui.web` package while preserving Redspine's local `window.js` APIs (`apiPoll`, `uploadProgress`, `uploadCancelled`, `covers`, `apiDeliver`, external `imageInstances`), the Serif/Sans face stacks in `render.js`, and the permissive small-overhang text painting behavior so browser glyph rounding no longer shaves the last letter of labels. Kept the local `editor.js` selection-preserving fix (the smoke copy-field edit test regresses with the upstream change alone).
2. **Phone filter sheet clipped Status/More-sorts chips to 2 letters.** Compact catalog filters now render Status and More sorts as 2-column full-width chip grids (desktop retains the single row); the sheet scrolls with 38 pt chips.
3. **Work Detail Chapters header collapsed to "Chap ters" on phone.** Phone layout now keeps Heading+count+Sync on the title row and moves sort/filter/select/Download unread into a 2-column control grid; chapter multi-select actions use a 2-column grid too. Desktop keeps the single-row header.
4. **Updates feed squeezed Spanish labels** ("Actualiza...", "Marcar todo l...", "Nov.../Man.../Web..."). Narrow Updates now puts Refresh sources/Reload in a 2-column row, filters in a 2-column grid with Mark all read full width, Media kind in 3 columns and Sources in 2 columns; desktop keeps 5/3-column grids.
5. **Spanish locale covered only navigation/Options/History/Updates.** Added Spanish for Home (headings, quick chips, summary, shelves, empty states) and Updates (help, filter/kind/source labels, loading/marking states). Remaining shared strings are still English (proof-level localization, not full translation).

## Verification

| Check | Result |
|---|---|
| `blood check` | **ok** |
| Client model tests | **139/139** |
| Android core tests | **56/56** |
| Offline gate (`REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 REDSPINE_SKIP_ANDROID=1`) | **PASS=20 FAIL=0** (web real smoke OK) |
| Web real smoke (Firefox, desktop + 390×844 phone screenshots) | **OK** — typography, sidebar labels, filter sheet grids and mobile library verified visually |
| Android Phase 4 emulator QA (`packages/android/scripts/phase4_runtime_test.py`) | **31/31** — refreshed evidence under `packages/android/evidence/phase4` |
| Android arm64 cdylib + APK build | **OK** (pre-existing dirty `packages/android/artifacts` restored afterward) |

## Remaining UX gaps (deliberately not closed here)

- App-wide system font scaling: Android reports 200% `system_font_scale_milli` and the lock dialog/reader text scale, but shared widgets still use fixed point sizes; the host lacks a supported `set_ui_scale` path.
- Full Spanish extraction beyond the currently keyed navigation/Options/History/Updates/Home surfaces; longer translations need overflow checks on every screen.
- RTL layout mirroring, TalkBack tree sign-off (NativeActivity host still has no accessibility tree), real external share-provider URI grants, launcher shortcuts and predictive Back.
